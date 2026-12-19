"""Login-backed local Codex adapter. Each model call has its own ephemeral read-only thread."""

import json
import os
from pathlib import Path
import queue
import re
import shutil
import subprocess
import tempfile
import threading
import time
from . import turns

ENDPOINT = 'codex://local'
DEFAULT_MODEL = 'gpt-6.3-astra'
NO_WINDOW = getattr(subprocess, 'CREATE_NO_WINDOW', 0)
DISABLED = (
    'shell_tool',
    'unified_exec',
    'apps',
    'computer_use',
    'browser_use',
    'plugins',
    'hooks',
    'memories',
    'multi_agent',
    'in_app_browser',
    'image_generation',
    'unbounded_connection_retries',
)


def executable():
    name = 'codex.exe' if os.name == 'nt' else 'codex'
    found = shutil.which(name)
    if found:
        return str(Path(found).resolve())
    if os.name == 'nt' and os.environ.get('LOCALAPPDATA'):
        root = Path(os.environ['LOCALAPPDATA']) / 'OpenAI' / 'Codex' / 'bin'
        choices = [f for f in root.glob('*/codex.exe') if f.is_file()]
        if choices:
            return str(max(choices, key=lambda f: f.stat().st_mtime_ns))
    raise ValueError('找不到本机 Codex CLI。请安装 Codex 并让当前用户可运行 codex。')


def environment():
    # CLI handles its own login. In particular, never pass the API provider's credentials.
    return {
        k: v
        for k, v in os.environ.items()
        if not k.upper().startswith(('OPENAI_', 'CODEX_API', 'NDUA_', 'ANTHROPIC_', 'TENSORIS_'))
        and k.upper() not in ('CODEX_THREAD_ID', 'CODEX_TURN_ID')
    }


def connection(model):
    if not isinstance(model, str) or not re.fullmatch(r'[A-Za-z0-9][A-Za-z0-9_.-]{0,99}', model):
        raise ValueError('无效的 Codex 模型号')
    return ENDPOINT, model, None, True


def _read(stream, messages):
    try:
        for line in stream:
            try:
                messages.put(json.loads(line))
            except (ValueError, UnicodeError):
                break
    finally:
        messages.put(None)


def _failure(reason):
    detail = str(reason).lower()
    if 'audio' in detail:
        return 'Codex 无法接收该音频输入，请改为较短音频或特征模式。'
    if any(t in detail for t in ('rate limit', 'usage limit', 'quota', '429', 'usage_limit')):
        return 'Codex 额度或速率受限，请稍后重试。'
    if any(t in detail for t in ('unauthorized', 'not logged', 'authentication', '401', 'sign in')):
        return 'Codex 登录已失效，请在本机重新登录。'
    if 'model' in detail and ('unsupported' in detail or 'not available' in detail):
        return '当前 Codex 账户不可用此模型，请刷新模型列表。'
    if any(t in detail for t in ('network', 'connect', 'stream disconnected')):
        return 'Codex 连接中断，请检查本机网络和代理。'
    return 'Codex 调用失败，请检查 CLI 版本、登录状态和模型权限。'


class Server:
    def __init__(self, timeout):
        self.deadline = time.monotonic() + timeout
        self.messages = queue.Queue()
        self.number = 0
        self.proc = None
        self.tmp = None
        self.usage = {}
        self.types = []
        self.thread_id = None

    def __enter__(self):
        try:
            self.tmp = tempfile.TemporaryDirectory(prefix='ndua-')
            self.cwd = self.tmp.name
            exe = executable()
            env = environment()
            turns.report('检查本机 Codex 登录状态')
            status = turns.run(
                [exe, 'login', 'status'],
                env=env,
                cwd=self.cwd,
                capture_output=True,
                timeout=15,
                creationflags=NO_WINDOW,
            )
            if status.returncode or b'chatgpt' not in (status.stdout + status.stderr).lower():
                raise ValueError('本机 Codex 未通过 ChatGPT 登录，请运行 codex login 后再检测。')
            cmd = [
                exe,
                'app-server',
                '--stdio',
                '-c',
                'web_search="disabled"',
                '-c',
                'project_doc_max_bytes=0',
            ]
            for feature in DISABLED:
                cmd.extend(['--disable', feature])
            self.proc = subprocess.Popen(
                cmd,
                cwd=self.cwd,
                env=env,
                stdin=subprocess.PIPE,
                stdout=subprocess.PIPE,
                stderr=subprocess.DEVNULL,
                creationflags=NO_WINDOW,
            )
            self.reader = threading.Thread(
                target=_read, args=(self.proc.stdout, self.messages), daemon=True
            )
            self.reader.start()
            turns.track(self.proc)
            self.call(
                'initialize', {'clientInfo': {'name': 'ndua', 'title': 'AstraNotes', 'version': '0.2.0'}}
            )
            self.send({'method': 'initialized'})
            return self
        except BaseException:
            self.close()
            raise

    def __exit__(self, *args):
        self.close()

    def close(self):
        if self.proc:
            turns.track(None)
            try:
                self.proc.stdin.close()
            except OSError:
                pass
            try:
                self.proc.wait(timeout=2)
            except subprocess.TimeoutExpired:
                self.proc.kill()
                self.proc.wait(timeout=5)
            self.reader.join(timeout=1)
            self.proc.stdout.close()
        if self.tmp:
            self.tmp.cleanup()

    def send(self, data):
        try:
            self.proc.stdin.write(
                (json.dumps(data, ensure_ascii=False, separators=(',', ':')) + '\n').encode()
            )
            self.proc.stdin.flush()
        except OSError as e:
            raise ValueError('Codex 子进程已退出') from e

    def receive(self):
        turns.check()
        remaining = self.deadline - time.monotonic()
        if remaining <= 0:
            raise ValueError('Codex 等待超时，已停止此次临时会话')
        try:
            msg = self.messages.get(timeout=remaining)
        except queue.Empty:
            raise ValueError('Codex 等待超时，已停止此次临时会话') from None
        turns.check()
        if not isinstance(msg, dict):
            raise ValueError('Codex 未返回完整的 JSON-RPC 响应')
        if 'id' in msg and 'method' in msg:
            raise ValueError('Codex 请求额外权限或工具，已终止本次请求')
        method = msg.get('method', '')
        p = msg.get('params') or {}
        if method == 'model/rerouted':
            raise ValueError('Codex 发生模型重路由，未采纳结果')
        if method == 'error' and p.get('willRetry'):
            turns.report('Codex 连接中断，正在重试')
        if method == 'error' and not p.get('willRetry'):
            raise ValueError(_failure(p.get('error')))
        if method in ('item/started', 'item/completed'):
            kind = p.get('item', {}).get('type')
            if kind not in ('userMessage', 'agentMessage', 'reasoning'):
                label = kind if isinstance(kind, str) and re.fullmatch(r'[A-Za-z0-9_]{1,64}', kind) else 'unknown'
                raise ValueError(f'检测到非对话操作（{label}），已停止 Codex 调用')
            if method == 'item/started' and kind == 'reasoning':
                turns.report('Codex 正在分析请求')
            if method == 'item/started' and kind == 'agentMessage':
                turns.report('Codex 正在生成回复')
            if method == 'item/completed':
                self.types.append(kind)
        if method == 'item/agentMessage/delta' and turns.current.get():
            turns.current.get().chars += len(p.get('delta') or '')
        if method == 'thread/tokenUsage/updated':
            usage = p.get('tokenUsage', {}).get('total', {})
            self.usage = {k: v for k, v in usage.items() if isinstance(v, int)}
        return msg

    def call(self, method, params):
        self.number += 1
        self.send({'id': self.number, 'method': method, 'params': params})
        while True:
            msg = self.receive()
            if msg.get('id') != self.number:
                continue
            if 'error' in msg:
                raise ValueError(_failure(msg['error']))
            return msg['result']

    def models(self):
        result = []
        cursor = None
        for _ in range(6):
            page = self.call('model/list', {'includeHidden': True, 'cursor': cursor})
            for row in page['data']:
                model = row.get('model')
                if not model or (row.get('hidden') and model != DEFAULT_MODEL):
                    continue
                result.append(
                    dict(
                        id=model,
                        label=row.get('displayName') or model,
                        vision='image' in row.get('inputModalities', []),
                        audio='audio' in row.get('inputModalities', []),
                    )
                )
            cursor = page.get('nextCursor')
            if not cursor:
                break
        return result

    def complete(self, role, message, model, images, receipt, audio=None, effort=None, service_tier=None):
        listed = next((x for x in self.models() if x['id'] == model), None)
        if not listed:
            raise ValueError('Codex 模型列表中没有所选模型，请重新选择。')
        if images and not listed['vision']:
            raise ValueError('这个 Codex 模型不支持图片输入')
        thread = self.call(
            'thread/start',
            dict(
                model=model,
                modelProvider='openai',
                ephemeral=True,
                cwd=self.cwd,
                approvalPolicy='never',
                sandbox='read-only',
                baseInstructions=role,
                **({'serviceTier':service_tier} if service_tier else {}),
                **({'config': {'model_reasoning_effort': effort}} if effort else {}),
            ),
        )
        if (
            thread.get('model') != model
            or thread.get('modelProvider') != 'openai'
            or thread.get('sandbox', {}).get('type') != 'readOnly'
        ):
            raise ValueError('Codex 模型或只读配置与请求不符，已停止')
        self.thread_id = thread['thread']['id']
        receipt.update(
            reported=thread['model'],
            provider='Codex App Server',
            ephemeral=True,
            effort=thread.get('reasoningEffort'),
            external_tools=0,
        )
        if service_tier:
            receipt.update(requestedTier=service_tier, serviceTier=thread.get('serviceTier'))
            if thread.get('serviceTier') != service_tier:
                raise ValueError(f"Codex 服务档不匹配，未发送素材，实际 {thread.get('serviceTier')}")
        if effort and thread.get('reasoningEffort') != effort:
            raise ValueError('Codex reasoningEffort 与任务指定值不一致，未发送素材')
        content = [{'type': 'text', 'text': message}]
        for image in images:
            if not image.startswith('data:image/png;base64,'):
                raise ValueError('Codex 仅接收本机渲染的 PNG 数据')
            content.append({'type': 'image', 'url': image})
        if audio:
            if not listed.get('audio') or not audio.startswith('data:audio/wav;base64,'):
                raise ValueError('Codex 所选模型不支持 WAV 输入')
            content.append({'type': 'audio', 'url': audio})
        turns.report('已连接 Codex，发送本轮上下文')
        turn = self.call('turn/start', {'threadId': self.thread_id, 'input': content, 'model': model,
                                       **({'serviceTier':service_tier} if service_tier else {}),
                                       **({'effort': effort} if effort else {})})
        turn_id = turn['turn']['id']
        answer = ''
        while True:
            msg = self.receive()
            p = msg.get('params') or {}
            if p.get('threadId') != self.thread_id:
                continue
            if msg.get('method') == 'item/completed' and p.get('turnId') == turn_id:
                item = p['item']
                if item['type'] == 'agentMessage' and item.get('phase') == 'commentary':
                    summary = str(item.get('text') or '').strip()
                    if summary and '<think' not in summary.lower() and not summary.startswith(('{', '```')):
                        turns.report('Codex · ' + summary[:240])
                if item['type'] == 'agentMessage' and item.get('phase') != 'commentary':
                    answer = item.get('text', '')
            if msg.get('method') == 'turn/completed' and p['turn']['id'] == turn_id:
                completed = p['turn']
                receipt.update(
                    finish=completed['status'],
                    usage=self.usage,
                    replies=self.types.count('agentMessage'),
                )
                if completed['status'] != 'completed':
                    raise ValueError(_failure(completed.get('error')))
                if not answer:
                    raise ValueError('Codex 没有返回最终答复')
                return answer


def available_models():
    with Server(45) as server:
        return server.models()


def complete(role, message, model, images=(), receipt=None, timeout=360, audio=None, effort=None, service_tier=None):
    connection(model)
    target = receipt if receipt is not None else {}
    target.update(requested=model, transport='codex-stdio')
    with Server(timeout) as server:
        return server.complete(role, message, model, images, target, audio,
                               **({'service_tier':service_tier} if service_tier else {}),
                               **({'effort': effort} if effort else {}))
