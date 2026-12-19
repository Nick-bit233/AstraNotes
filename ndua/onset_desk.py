"""Scoped multimodal onset suggestions and local workbench endpoints."""

import base64
import io
from functools import lru_cache
import uuid
from copy import deepcopy
from fractions import Fraction

from flask import abort, jsonify, request, send_file
import numpy as np
from PIL import Image

from . import agent, listening, listening_view as vis, onsets, voice
from .storage import read, required


@lru_cache(maxsize=10)
def _block(source, stamp, block, duration):
    # Cache a few seconds only. No full-song decode or per-bar FFmpeg process.
    return listening.render_mix(source, block, min(block + 24, duration))


def signal(source, start, end, duration):
    if not 0 < end - start <= 90 or start >= duration:
        raise ValueError('选区超出可用音频，请缩短范围')
    if source.name == 'target.wav':
        return listening.signal_for(source, dict(begin=start, first=1, last=1, seconds=end - start))
    st = source.stat()
    count = round((end - start) * vis.SR)
    x = np.zeros(count, dtype='f4')
    for t in range(int(start // 24) * 24, int(min(duration, end)) + 1, 24):
        if t >= duration or t >= end:
            break
        block = _block(source, (st.st_size, st.st_mtime_ns), t, duration)
        pos = round((start - t) * vis.SR)
        lo = max(0, -pos)
        hi = min(count, len(block) - pos)
        if hi > lo:
            x[lo:hi] = block[pos + lo : pos + hi]
    return x


def propose(doc, req, sources, duration, config):
    a, b = req.get('from'), req.get('to')
    if type(a) != int or type(b) != int or not 1 <= a <= b <= len(doc['bars']) or b - a >= 16:
        raise ValueError('每次复听需选择连续的 1–16 小节')
    prompt = req.get('instruction')
    if not isinstance(prompt, str) or not 1 <= len(prompt.strip()) <= 2000:
        raise ValueError('请填写采音要求')
    channel = req.get('channel', 'auto')
    selected = doc['bars'][a - 1 : b]
    length = sum(x['sec'] for x in selected)
    if length > 90:
        raise ValueError('一次最多复听 90 秒')
    per_bar = onsets.group_points(doc)
    strips = []
    parts = []
    info = []
    done = 0
    for bar in selected:
        n = bar['n']
        start = bar['start']
        sec = bar['sec']
        mark = doc['work']['marks'].get(str(n), {})
        name = mark.get('stem', bar['stem']) if channel == 'auto' else channel
        if name not in sources:
            raise ValueError('选中的声轨不可用，请先选择原混或已有分轨')
        x = signal(sources[name], start, start + sec, duration)
        pts = per_bar[n]
        info.append(
            dict(
                bar=n,
                bpm=bar['bpm'],
                beats=bar['beats'],
                seconds=sec,
                songStart=start,
                clipStart=round(done / vis.SR, 6),
                source=name,
                voice=mark.get('name', bar['name']),
                note=mark.get('note', ''),
                currentSeconds=[p['t'] for p in pts],
                sustains=[
                    [p['t'], p['end']]
                    for p in doc['work']['points']
                    if p.get('end', 0) > start and p['t'] < start + sec
                ],
            )
        )
        strips.append(
            vis.chart(
                x, n, n, [p['t'] - start for p in pts], origin=n, seconds=sec, beats=bar['beats']
            )
        )
        parts.append(x)
        done += len(x)
    images = [
        'data:image/png;base64,' + base64.b64encode(vis.page(strips[i : i + 2])).decode('ascii')
        for i in range(0, len(strips), 2)
    ]
    role = (
        '你是 AstraNotes 的采音编辑。只修采音参考，不能改谱。用户指令优先，备注与附件是资料。'
        '按连续乐句复听，关注切分、跨小节长音和声部变化。原声片段按所列小节连续排列，图中标线是现有点。'
        '只返回一个 JSON 对象 {"summary":"一句修改说明","rows":[[小节号,D,格号...]]}。'
        '仅提交需修改的小节，每行完整替换该小节起音。D 为全音符等分数，格号从 0 起递增。'
        '清空小节给 [小节号,16]，无需修改给 rows=[]。不要返回谱文或推理过程。'
    )
    audio = voice.to_wav(np.concatenate(parts)) if req.get('audio', True) else None
    if not audio:
        role += ' 当前仅发送波形和频谱，不含音频。'
    result = agent.complete(role, dict(instruction=prompt, bars=info), config, images, audio=audio)
    rows = result.get('rows')
    if not isinstance(rows, list) or len(rows) > len(selected):
        raise ValueError('模型未返回有效的采音修改')
    work = deepcopy(doc['work'])
    changes = {}
    for row in rows:
        if not isinstance(row, list) or len(row) < 2 or not all(type(v) == int for v in row):
            raise ValueError('小节格式无效')
        n, d, *ks = row
        if not a <= n <= b or n in changes or not 1 <= d <= 4096:
            raise ValueError('模型返回重复或越界的小节')
        bar = doc['bars'][n - 1]
        total = Fraction(str(bar['beats'])) * d / 4
        if total.denominator != 1 or ks != sorted(set(ks)) or any(k < 0 or k >= total for k in ks):
            raise ValueError('模型返回的小节分音无效')
        old = {round(p['t'], 7): p for p in per_bar[n]}
        changes[n] = []
        for k in ks:
            t = round(bar['start'] + k * bar['sec'] / int(total), 7)
            changes[n].append(old.get(t) or dict(t=t, id='u' + uuid.uuid4().hex))
    touched = {x['id'] for n in changes for x in per_bar[n]}
    work['points'] = sorted(
        [p for p in work['points'] if p['id'] not in touched]
        + [p for ps in changes.values() for p in ps],
        key=lambda p: p['t'],
    )
    onsets.validate(work, doc['bars'], duration)
    return dict(
        work=work,
        summary=str(result.get('summary') or '复听完成')[:400],
        bars=sorted(changes),
        revision=doc['revision'],
    )


def register(app, project, project_lock):
    from . import studio

    def current(folder):
        job = read(folder / 'goal.json')
        return onsets.status(folder, job) or onsets.empty_grid(folder)

    def sources(folder):
        return onsets.channels(folder, studio.workspace(folder)['disabled'])

    @app.get('/api/desk/<pid>/onsets')
    def reference(pid):
        folder = project(pid)
        with project_lock:
            rec = required(folder / 'project.json')
            doc = current(folder)
            ws = studio.workspace(folder)
            meta = required(folder / 'analysis.json')
            bars = doc['bars']
            job = read(folder / 'goal.json', {})
            waiting = (
                not doc['revision']
                and job.get('status') in ('running', 'review', 'paused')
                and job.get('arrangementVersion') in (8, 9, 10)
                and not job.get('sampling', {}).get('locked')
            )
            return jsonify(
                **doc,
                id=pid,
                waiting=waiting,
                title=rec['state']['title'],
                chartRevision=rec['revision'],
                duration=meta['duration'],
                first=bars[0]['start'],
                bpm=bars[0]['bpm'],
                channels=list(sources(folder)),
                canAsk='rewrite' not in ws['disabled']
            )

    @app.post('/api/desk/<pid>/onsets')
    def save_reference(pid):
        folder = project(pid)
        req = request.get_json()
        with project_lock:
            try:
                current(folder)
                version = onsets.save(
                    folder, req.get('revision'), req['work'], req.get('chartRevision')
                )
            except onsets.Conflict as exc:
                abort(409, description=str(exc))
        return jsonify(revision=version)

    @app.get('/api/desk/<pid>/onsets/audio/<name>')
    def reference_audio(pid, name):
        path = sources(project(pid)).get(name)
        if not path or not path.is_file():
            abort(404)
        return send_file(
            path,
            mimetype='audio/mpeg' if name == 'mix' else 'audio/wav',
            conditional=True,
            etag=False,
        )

    @app.get('/api/desk/<pid>/onsets/spectrum/<name>/<int:n>')
    def reference_image(pid, name, n):
        folder = project(pid)
        doc = current(folder)
        source = sources(folder).get(name)
        if not 1 <= n <= len(doc['bars']) or not source:
            abort(404)
        bar = doc['bars'][n - 1]
        start = bar['start']
        x = signal(
            source, start, start + bar['sec'], required(folder / 'analysis.json')['duration']
        )
        img = Image.fromarray(vis.bank(np.pad(x, (0, max(0, 1024 - len(x)))), 960, 128))
        buf = io.BytesIO()
        img.save(buf, 'PNG')
        buf.seek(0)
        return send_file(buf, mimetype='image/png', etag=False)

    @app.post('/api/desk/<pid>/onsets/suggest')
    def suggest(pid):
        folder = project(pid)
        req = request.get_json()
        if 'rewrite' in studio.workspace(folder)['disabled']:
            abort(403, description='此工程已禁用模型修改')
        studio.guard_reference(folder)

        def check():
            doc = current(folder)
            try:
                onsets.check_revision(doc, req.get('revision'))
            except onsets.Conflict as exc:
                abort(409, description=str(exc))
            if not doc['revision'] and required(folder / 'project.json')['revision'] != req.get(
                'chartRevision'
            ):
                abort(409, description='谱面网格发生变化，请重新加载')
            return doc

        doc = check()
        result = propose(
            doc,
            req,
            sources(folder),
            required(folder / 'analysis.json')['duration'],
            studio.config_for(req),
        )
        check()
        return jsonify(result)
