"""Model transport for AstraNotes. Models own every note and edit."""

import json
import os
import re
from urllib.parse import urlsplit
import requests
from . import chat_http, codex_client


def settings():
    base = os.getenv('NDUA_BASE_URL') or os.getenv('OPENAI_BASE_URL', 'https://api.openai.com/v1')
    key = os.getenv('NDUA_API_KEY') if os.getenv('NDUA_BASE_URL') else os.getenv('OPENAI_API_KEY')
    model = os.getenv('NDUA_MODEL') or os.getenv('OPENAI_MODEL', '')
    local = urlsplit(base).hostname in ('localhost', '127.0.0.1', '::1')
    return (
        base.rstrip('/'),
        model,
        key,
        bool(model and (local or (key and base.startswith('https://')))),
    )


class OutputLimit(ValueError):
    """The provider exhausted the shared reasoning and reply token budget."""


class InvalidReply(ValueError):
    """A response contained no complete JSON object."""


def messages_reply(base, model, key, role, message, images, info, max_tokens, timeout, effort):
    """Use the same provider and same model. Only public text blocks are passed to the parser."""
    if base != 'https://api.tensoris.ai/v1' or model != 'claude-fable-5-2-official':
        raise ValueError('此模型不支持预设的 Messages 连接')
    parts = [dict(type='text', text=message)]
    for im in images:
        if not im.startswith('data:image/png;base64,'):
            raise ValueError('模型输入仅支持本地 PNG')
        parts.append(
            dict(
                type='image',
                source=dict(type='base64', media_type='image/png', data=im.split(',', 1)[1]),
            )
        )
    info.update(transport='messages', max_tokens=max_tokens, requested_effort=effort)
    params = dict(
        model=model,
        system=role,
        messages=[dict(role='user', content=parts)],
        max_tokens=max_tokens,
        output_config=dict(effort=effort),
        stream=False,
    )
    try:
        r = chat_http.post(
            base + '/messages',
            headers={'x-api-key': key, 'anthropic-version': '2023-06-01'},
            json=params,
            allow_redirects=False,
            timeout=(12, timeout),
        )
        info['http'] = r.status_code
        if r.status_code != 200:
            raise ValueError(f'Tensoris Messages HTTP {r.status_code}，未自动重发')
        doc = r.json()
        usage = doc.get('usage') or {}
        info.update(
            reported=doc.get('model'),
            finish=doc.get('stop_reason'),
            usage=dict(
                usage,
                total_tokens=sum(
                    usage.get(k, 0) or 0
                    for k in (
                        'input_tokens',
                        'output_tokens',
                        'cache_creation_input_tokens',
                        'cache_read_input_tokens',
                    )
                ),
            ),
        )
        if info['reported'] != model:
            raise ValueError('Messages 返回的模型标识与请求不符')
        if info['finish'] in ('length', 'max_tokens', 'model_context_window_exceeded'):
            raise OutputLimit('Messages 返回截断，保留当前版本')
        if info['finish'] != 'end_turn':
            raise ValueError('Messages 未完整结束，未采用回复')
        return ''.join(x.get('text', '') for x in doc['content'] if x.get('type') == 'text')
    except requests.RequestException as exc:
        raise ValueError('Messages 连接异常，未自动重发') from exc


def complete(
    role,
    payload,
    config=None,
    images=(),
    *,
    audio=None,
    receipt=None,
    max_tokens=8192,
    timeout=480,
    effort=None,
    service_tier=None,
    native=False,
):
    base, model, key, ready = config or settings()
    if not ready:
        raise ValueError('模型尚未配置，请在模型接入中选择连接')
    info = receipt if receipt is not None else {}
    message = json.dumps(payload, ensure_ascii=False, separators=(',', ':'))
    info.update(requested=model, images=len(images), audio=bool(audio))
    if native:
        if audio:
            raise ValueError('Messages 音频须在请求前转换为可读的谱图')
        raw = messages_reply(
            base, model, key, role, message, images, info, max_tokens, timeout, effort or 'medium'
        )
    elif base == codex_client.ENDPOINT:
        raw = codex_client.complete(
            role, message, model, images, info, timeout=timeout, audio=audio,
            **({'service_tier':service_tier} if service_tier else {}),
            **({'effort': effort} if effort else {})
        )
    else:
        if images or audio:
            message = [{'type': 'text', 'text': message}] + [
                {'type': 'image_url', 'image_url': {'url': img}} for img in images
            ]
            if audio:
                message.append(
                    {
                        'type': 'input_audio',
                        'input_audio': {'data': audio.split(',', 1)[1], 'format': 'wav'},
                    }
                )
        info['max_tokens'] = max_tokens
        options = {}
        if effort:
            options['reasoning_effort'] = effort
            info['requested_effort'] = effort
        headers = {'Authorization': 'Bearer ' + key} if key else {}
        try:
            res = chat_http.post(
                base + '/chat/completions',
                headers=headers,
                json=dict(
                    model=model,
                    messages=[
                        dict(role='system', content=role),
                        dict(role='user', content=message),
                    ],
                    max_tokens=max_tokens,
                    stream=False,
                    **options,
                ),
                timeout=(12, timeout),
                allow_redirects=False,
            )
            info.update(http=res.status_code)
            if res.status_code != 200:
                raise ValueError(f'模型接口 HTTP {res.status_code}，检查额度和输入模态支持。')
            reply = res.json()
            choice = reply['choices'][0]
            info.update(
                reported=reply.get('model'),
                usage=reply.get('usage'),
                finish=choice.get('finish_reason'),
            )
            if base == 'https://api.tensoris.ai/v1' and model == 'claude-fable-5-2-official':
                if info['reported'] != model:
                    raise ValueError('Tensoris 返回的模型标识与请求不符')
                if info['finish'] not in ('stop', 'length', 'max_tokens'):
                    raise ValueError('Tensoris 未完整结束，未采用回复')
            if choice.get('finish_reason') in ('length', 'max_tokens'):
                raise OutputLimit('输出预算已耗尽，没有采纳不完整的回复')
            raw = choice['message']['content']
        except requests.RequestException as exc:
            raise ValueError('模型连接中断，请确认服务后再继续') from exc
        except (KeyError, IndexError, TypeError) as exc:
            raise ValueError('模型服务返回格式异常') from exc
    if not isinstance(raw, str):
        raise ValueError('模型没有返回文本')
    raw = re.sub(r'<think>.*?</think>', '', raw, flags=re.S).strip()
    try:
        data = json.loads(raw[raw.index('{') : raw.rindex('}') + 1])
        if not isinstance(data, dict):
            raise TypeError()
        return data
    except (ValueError, TypeError) as exc:
        raise InvalidReply('模型未返回完整 JSON，未改动谱面。请继续本阶段。') from exc
