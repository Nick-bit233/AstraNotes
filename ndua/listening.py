"""Targeted listening for automatic drafts. No inferred note candidates."""

import base64
import wave
import math

import numpy as np
from scipy.signal import resample_poly
from . import media, voice, sampling
from .storage import write, required

SR = 16000
ROLE = '你是舞萌采音员。直接依据附件确定音乐时刻，禁止调用任何工具、运行代码、查找或回忆谱面。只返回一个 JSON，summary 是其中一个字段。'
PLAN = """听全曲原混，按乐句选适合跟随的配器或音色。只在切换时记一行，开头从第1小节起。返回 action=targets,summary,targets。每项 {bar, name, source}，bar 是开始小节，name 写具体音色，source 是要提取的分轨 vocals/drums/bass/guitar/piano/other。需要从同一轨进一步分离音色时，加 focus={example, low, high, character}，example 为它最清晰的小节号，low/high 是主要听辨频段的 Hz 下上限，character 用 tonal、attack 或 both。当前只选材，不给点位。"""
BASE = '跟随标明的音色，标出适合玩家跟唱或跟奏的完整节奏。延音只取起音。'
MARK = '交 action=mark, rows, summary。每小节一行 [全曲小节号,D,格号...]，D 是全音符等分数，格号从0递增，空小节只写前两项。'
REVIEW = '回听当前标记。返回 action=finish, summary, rows。只列要替换的整小节，正确则 rows=[]。'
VIEWS = ('audio', 'wave', 'spec')


def timeline(segs):
    return voice.timeline(segs)


def render_mix(path, a, b):
    raw = media.ff(
        '-threads',
        1,
        '-ss',
        max(0, a),
        '-t',
        b - max(0, a),
        '-i',
        path,
        '-vn',
        '-ac',
        1,
        '-ar',
        SR,
        '-f',
        'f32le',
        'pipe:1',
    )
    y = np.frombuffer(raw, '<f4').copy()
    return np.pad(y, (max(0, round(-a * SR)), max(0, round((b - max(0, a)) * SR) - len(y))))[
        : round((b - a) * SR)
    ]


def plan_packet(src, segs, duration):
    raw = render_mix(src / 'track.mp3', 0, duration)
    speed = max(100, math.ceil(duration / 148 * 100))
    if speed > 100:
        raw = resample_poly(raw, 100, speed)
    t = timeline(segs)
    tempo = [
        {k: r[k] for k in ('bar', 'bpm', 'beats', 'start')}
        for i, r in enumerate(t)
        if not i or any(r[k] != t[i - 1][k] for k in ('bpm', 'beats'))
    ]
    return dict(task=PLAN, grid=tempo, barCount=len(t), playbackSpeed=speed / 100), voice.to_wav(
        raw
    )


def targets(segs, reply):
    t = timeline(segs)
    items = reply.get('targets')
    if reply.get('action') != 'targets' or not items or not isinstance(items, list):
        raise ValueError('需要 targets 数组')
    out = []
    for obj in items:
        bar = obj['bar']
        name = obj['name']
        src = obj['source']
        if (
            type(bar) != int
            or not 1 <= bar <= len(t)
            or (bar != 1 if not out else bar <= out[-1]['bar'])
        ):
            raise ValueError('小节号从1开始并在全曲内递增')
        if (
            src not in ('vocals', 'bass', 'drums', 'other', 'guitar', 'piano')
            or not isinstance(name, str)
            or not name.strip()
        ):
            raise ValueError('需指定音色和可用源轨')
        focus = obj.get('focus')
        if focus:
            if (
                not isinstance(focus, dict)
                or focus['character'] not in ('tonal', 'attack', 'both')
                or type(focus['example']) != int
                or not 1 <= focus['example'] <= len(t)
            ):
                raise ValueError('请检查 focus 的音色示例小节与 character')
            lo, hi = float(focus['low']), float(focus['high'])
            if not (0 <= lo < hi <= 24000 and lo < 7900):
                raise ValueError('频段应为有效的数值 Hz')
            focus = dict(example=focus['example'], low=lo, high=hi, character=focus['character'])
        out.append(
            dict(
                bar=bar,
                beat=1,
                start=t[bar - 1]['start'],
                source=src,
                stem=src if src not in ('guitar', 'piano') else 'other',
                name=name,
                focus=focus or None,
                reason=name,
                exception='',
            )
        )
    for i, row in enumerate(out):
        row['last'] = out[i + 1]['bar'] - 1 if i + 1 < len(out) else len(t)
        row['end'] = t[row['last'] - 1]['start'] + t[row['last'] - 1]['seconds']
    return out


def audition(src, dest, plan, meta):
    from .timbre import read_audio, normal

    mixed = render_mix(src / 'track.mp3', 0, meta['samples'] / SR)
    samples = []
    spans = []
    # Interleave source, blind candidates. Never mark peaks, never feed previous drafts.
    clock = 0

    def add(x):
        nonlocal clock
        start = clock
        samples.extend([normal(x), np.zeros(round(0.085 * SR), 'f4')])
        clock += len(x) + len(samples[-1])
        return round(start / SR, 5)

    limit = round((144 / (len(plan) * 4) - 0.09) * SR)
    if limit < SR // 3:
        raise ValueError('音色种类过多，请按完整乐句合并后再试听')
    for i, (s, r) in enumerate(zip(plan, meta['tracks'], strict=True)):
        a, b = r['startSample'], r['endSample']
        width = min(b - a, limit, round(1.85 * SR))
        shift = (b - a - width) // 2
        prompt = dict(
            bar=s['bar'], name=s['name'], mixture=add(mixed[a + shift : a + shift + width])
        )
        order = list(range(len(r['choices'])))
        off = i % len(order)
        order = order[off:] + order[:off]
        prompt['choices'] = [
            add(read_audio(dest / r['choices'][j]['path'])[shift : shift + width]) for j in order
        ]
        spans.append((prompt, order))
    task = '盲听每组原混与分离候选，选择目标音色起音和连续旋律最清楚的一轨，留意串音和掉音。mixture 和 choices 是附件起秒。交 action=pick, picks（按组顺序，从1开始的候选序号数组）, summary。'
    body = dict(task=task, clips=[r[0] for r in spans])
    order = [r[1] for r in spans]
    return body, voice.to_wav(np.concatenate(samples)), order


def choose(answer, order):
    if answer.get('action') != 'pick' or len(answer['picks']) != len(order):
        raise ValueError(f'请按顺序选 {len(order)} 组')
    if not all(type(k) == int and 1 <= k <= len(r) for k, r in zip(answer['picks'], order)):
        raise ValueError('序号从1开始，不超过每组候选数')
    return [r[k - 1] for k, r in zip(answer['picks'], order)]


def save_routes(dest, plan, meta, choices):
    from . import timbre

    tracks = []
    for s, r, i in zip(plan, meta['tracks'], choices, strict=True):
        tracks.append(dict(s, variant=i, method=r['choices'][i]['method']))
    for name, idx in [('four', [0] * len(choices)), ('target', choices)]:
        timbre.write_audio(dest / (name + '.wav'), timbre.assemble(dest, meta, plan, idx))
    write(dest / 'routes.json', tracks)
    return tracks


def packets(spans, segs):
    # Pack whole target phrases. Only limit media size, not music or switch frequency.
    t = timeline(segs)
    borders = {s['bar'] - 1 for s in spans} | {len(t)}
    prev = {0: (0, 0)}
    for n in range(1, len(t) + 1):
        for a in range(n - 1, max(-1, n - 45), -1):
            if (t[a]['bpm'], t[a]['beats']) != (t[n - 1]['bpm'], t[n - 1]['beats']):
                break
            if t[n - 1]['start'] + t[n - 1]['seconds'] - t[a]['start'] > 68:
                break
            if a not in prev:
                continue
            cost = prev[a][0] + 1 + (0 if n in borders else 0.5) + 0.3 * ((n - a - 36) / 36) ** 2
            if n not in prev or cost < prev[n][0]:
                prev[n] = (cost, a)
    if len(t) not in prev:
        raise ValueError('小节长度超过音频窗口')
    out = []
    n = len(t)
    while n:
        a = prev[n][1]
        out.append(
            dict(
                first=a + 1,
                last=n,
                begin=t[a]['start'],
                seconds=t[a]['seconds'],
                beats=t[a]['beats'],
                bpm=t[a]['bpm'],
            )
        )
        n = a
    return out[::-1]


def positions(packet, rows):
    return [
        (n - packet['first']) * packet['seconds'] + k * 240 / (packet['bpm'] * d)
        for n, d, *ks in rows
        for k in ks
    ]


def parse(packet, answer, previous=None, duration=None):
    expected = 'mark' if previous is None else 'finish'
    if answer.get('action') != expected or not isinstance(answer.get('rows'), list):
        raise ValueError('请交 ' + expected + ' 和 rows')
    a, b = packet['first'], packet['last']
    rows = {r[0]: r for r in previous or []}
    touched = set()
    for r in answer['rows']:
        if not isinstance(r, list) or len(r) < 2 or any(type(k) != int for k in r):
            raise ValueError('每行需要 [小节号,D,格号...] 整数数组')
        n, d, *ticks = r
        if not a <= n <= b or n in touched:
            raise ValueError(f'小节{n}重复或越界')
        total = d * packet['beats'] / 4
        if (
            not 1 <= d <= 4096
            or abs(total - round(total)) > 1e-6
            or ticks != sorted(set(ticks))
            or any(k < 0 or k >= total for k in ticks)
        ):
            raise ValueError(f'第{n}小节格号或分音错误，长度为 beats*D/4 格')
        touched.add(n)
        rows[n] = r
    if len(rows) != b - a + 1:
        raise ValueError(f'须含第{a}至{b}小节共{b-a+1}行')
    result = [rows[i] for i in range(a, b + 1)]
    if duration and any(packet['begin'] + t >= duration for t in positions(packet, result)):
        raise ValueError('末次起音超出录音')
    return result


def signal_for(path, packet):
    n = round(SR * (packet['last'] - packet['first'] + 1) * packet['seconds'])
    a = round(SR * packet['begin'])
    out = np.zeros(n, dtype='f4')
    with wave.open(str(path)) as f:
        if f.getframerate() != SR or f.getnchannels() != 1:
            raise ValueError('需要单声道监听素材')
        if a < f.getnframes():
            f.setpos(max(0, a))
            y = np.frombuffer(f.readframes(n - max(-a, 0)), '<i2') / 32768.0
            out[max(-a, 0) : max(-a, 0) + len(y)] = y
    return out


def overlay(x, points):
    y = x * 0.78
    t = np.arange(600) / SR
    tick = 0.4 * np.sin(2 * np.pi * 1360 * t) * np.minimum(1, t / 0.0007) * np.exp(-t / 0.008)
    for t in points:
        i = round(t * SR)
        if 0 <= i < len(x):
            y[i : i + len(tick)] += tick[: min(len(tick), len(x) - i)]
    return y


def packet_media(path, packet, spans, view='spec', previous=None):
    from . import listening_view as vis

    a, b = packet['first'], packet['last']
    x = signal_for(path, packet)
    pts = positions(packet, previous or [])
    graphics = []
    if view not in VIEWS:
        raise ValueError('未知视图')
    if view != 'audio':
        charts = [
            vis.chart(
                x,
                i,
                min(b, i + 3),
                pts,
                spectral=view == 'spec',
                origin=a,
                seconds=packet['seconds'],
                beats=packet['beats'],
            )
            for i in range(a, b + 1, 4)
        ]
        graphics = [vis.page(charts[i : i + 2]) for i in range(0, len(charts), 2)]
    msg = BASE + ' ' + MARK + ' 附件是只读素材，直接提交标注，不调用工具。'
    if previous is not None:
        msg = BASE + ' ' + REVIEW + ' 每行 [全曲小节号,D,格号...]，格号从0开始。'
    if graphics:
        msg += ' 图中编号为16分格，青线为自己的标记。'
        if view == 'spec':
            msg += ' 波形下为时频图。'
    info = dict(
        task=msg,
        firstBar=a,
        lastBar=b,
        bpm=packet['bpm'],
        beats=packet['beats'],
        audioZeroBar=a,
        secondsPerBar=packet['seconds'],
        voices=[
            [max(a, s['bar']), min(b, s['last']), s['name']]
            for s in spans
            if s['bar'] <= b and s['last'] >= a
        ],
    )
    if previous is not None:
        info.update(current=previous)
    wav = voice.to_wav(overlay(x, pts) if previous is not None else x)
    images = ['data:image/png;base64,' + base64.b64encode(g).decode() for g in graphics]
    return info, wav, images


# Only new audio-enabled, reference-based sessions opt in. Old checkpoint semantics stay intact.
STAGES = ('sound_plan', 'sound_pick', 'sound_mark', 'sound_check')
DEFAULT_VIEW = 'spec'
DEFAULT_TRACK = 'target'
DEFAULT_REVIEW = False


def presets():
    return dict(
        auto=(DEFAULT_TRACK, DEFAULT_VIEW),
        wave=('target', 'wave'),
        spec=('target', 'spec'),
        fourwave=('four', 'wave'),
        four=('four', 'spec'),
        plain=('target', 'audio'),
    )


def active(job):
    return job.get('listeningVersion') == 9 and job.get('singleVoice') and job.get('audio')


def session_dir(folder, job):
    return folder / 'sessions' / job['id'] / 'listening'


def setup(folder, job):
    segs = job['plan']['segments']
    job.update(
        listenPackets=packets(job['voicePlan'], segs),
        listenIndex=0,
        listenRows=[],
        stage='sound_mark',
        index=0,
    )
    job['sampling']['voices'] = job['voicePlan']
    job['sampling']['method'] = dict(
        version=9, view=job['listenView'], track=job['listenTrack'], review=job['listenReview']
    )


def ask(folder, job, config):
    from . import conductor as c, timbre

    segs = job['plan']['segments']
    meta = required(folder / 'analysis.json')
    stage = job['stage']
    dest = session_dir(folder, job)
    dest.mkdir(parents=True, exist_ok=True)
    imgs = []
    if stage == 'sound_plan':
        data, wav = plan_packet(folder, segs, meta['duration'])
        if not job['stems']:
            data['task'] += ' 当前未启用分轨，按原混决定主导音色，无需 focus。'
    elif stage == 'sound_pick':
        plan = job['voicePlan']
        status = (
            timbre.options(folder, dest, plan, timeline(segs))
            if not (dest / 'separation.json').exists()
            else required(dest / 'separation.json')
        )
        data, wav, order = audition(folder, dest, plan, status)
        job['candidateOrder'] = order
        job['separationInfo'] = dict(six=bool(status['six']), fallback=status['fallback'])
    else:
        n = job['listenIndex']
        part = job['listenPackets'][n]
        old = job['listenDraft']['rows'] if stage == 'sound_check' else None
        source = dest / (job['listenTrack'] + '.wav')
        view = job['listenView'] if job.get('images') else 'audio'
        if old is not None and view == 'wave':
            view = 'spec'
        data, wav, imgs = packet_media(source, part, job['voicePlan'], view, old)
        # Keep a synchronized time-frequency view on disk, even when the first pass shows only amplitude.
        if job.get('images'):
            views = (
                imgs
                if view == 'spec'
                else packet_media(source, part, job['voicePlan'], 'spec', old)[2]
            )
            for page, uri in enumerate(views):
                (dest / f'{n+1:02}-{stage}-{page+1}.png').write_bytes(
                    base64.b64decode(uri.split(',', 1)[1])
                )
    if job.get('diagnostic'):
        data['correction'] = job['diagnostic']
    prompt = data.pop('task')
    return c.call_model(folder, job, config, prompt + '[[end]]', data, imgs, wav)


def allocation(job, capacity):
    # Reassign downstream style windows to already audible material. Never manufacture a sampling point.
    picked = [[min(req, cap) for req, cap in zip(q['assigned'], q['maximum'])] for q in capacity]
    for k, label in [(1, 'lead'), (0, 'mixed')]:
        need = job['budget'][label + 'Min'] - sum(x[k] for x in picked)
        while need > 0:
            ids = [i for i, x in enumerate(picked) if x[k] < capacity[i]['maximum'][k]]
            if not ids:
                raise ValueError('已采音乐句可用窗口不足，无法满足当前谱风预算，请调整谱风或选轨')
            i = max(
                ids,
                key=lambda z: (
                    picked[z][0] > picked[z][1] if k else True,
                    capacity[z]['maximum'][k] - picked[z][k],
                ),
            )
            picked[i][k] += 1
            picked[i][0] = max(picked[i][0], picked[i][1])
            need -= 1
    return picked


def lock(folder, job):
    from . import budget, v7

    state = job['sampling']
    segs = job['plan']['segments']
    rows = [r for p in job['listenRows'] for r in p['rows']]
    assert [r[0] for r in rows] == list(range(1, segs[-1]['toBar'] + 1))
    sections = []
    for seg in segs:
        a, b = seg['fromBar'], seg['toBar']
        parts = [r for r in job['listenRows'] if r['rows'][0][0] <= b and r['rows'][-1][0] >= a]
        names = voice.portions(job, seg)
        section = sampling.decode(
            dict(seg, hasPeak=False),
            dict(
                bars=[r[1:] for r in rows[a - 1 : b]],
                peaks=[],
                summary=' / '.join(p['summary'] for p in parts),
                rhythm=' → '.join(r['name'] for r in names),
            ),
        )
        section.update(turn=parts[-1]['turn'], turns=[p['turn'] for p in parts], voiceSpans=names)
        sections.append(section)
    state.update(sections=sections, packets=job['listenRows'])
    audit = sampling.audit_plan(job)
    if not audit['points']:
        raise ValueError('全曲没有采音点，请核对录音')
    state.update(audit)
    if sampling.flexible(job):
        state['policy'] = 'allowedOnsets'
    events = [dict(k='tap', t=t) for s in sections for t in s['points']]
    state.update(tapProjection=budget.pressure(events, job['budget']['pressure'], True))
    if not job.get('timingOnly'):
        choices = allocation(job, state['capacity'])
        allocations = budget.allocate(
            job,
            dict(
                sections=[
                    dict(mixed=a, lead=b, effort=s['effort']) for (a, b), s in zip(choices, segs)
                ]
            ),
        )
        for s, al in zip(segs, allocations):
            s['allocation'] = al
        state['allocation'] = choices
    state.update(
        locked=True, turn=len(job['actions']), summary='已锁定可用起音，写谱时按乐句取舍。' if sampling.flexible(job) else '已根据音色和乐句锁定全曲采音。', keep={}
    )
    root = folder / 'sessions' / job['id']
    root.mkdir(parents=True, exist_ok=True)
    write(root / 'sampling.json', state)
    job['index'] = 0
    if job.get('timingOnly'):
        job.update(stage='sample_done', status='complete')
    else:
        v7.stage_section(job, 0)
        if job['mode'] == 'review':
            job.update(status='review', checkpoint='sample_review')
    from . import onsets
    onsets.captured(folder,job)


def decide(folder, job, answer):
    from . import timbre

    stage = job['stage']
    segs = job['plan']['segments']
    dest = session_dir(folder, job)
    if stage == 'sound_plan':
        job['voicePlan'] = targets(segs, answer)
        if job['stems'] and job['listenTrack'] == 'four':
            # The four-bus control does not need a six-way split or candidate audition.
            for item in job['voicePlan']:
                item.update(method='HDemucs / ' + item['stem'])
            timbre.write_audio(dest / 'four.wav', timbre.original(folder,job['voicePlan']))
            setup(folder, job)
        elif job['stems']:
            job.update(stage='sound_pick')
        else:
            end = required(folder / 'analysis.json')['duration']
            timbre.write_audio(dest / 'mix.wav', render_mix(folder / 'track.mp3', 0, end))
            for item in job['voicePlan']:
                item.update(stem='mix', method='原混')
            job['listenTrack'] = 'mix'
            setup(folder, job)
        return
    if stage == 'sound_pick':
        chosen = choose(answer, job['candidateOrder'])
        info = required(dest / 'separation.json')
        job['voicePlan'] = save_routes(dest, job['voicePlan'], info, chosen)
        setup(folder, job)
        return
    n = job['listenIndex']
    part = job['listenPackets'][n]
    previous = job.get('listenDraft')
    rows = parse(
        part,
        answer,
        previous['rows'] if previous else None,
        required(folder / 'analysis.json')['duration'],
    )
    rec = dict(
        rows=rows, summary=str(answer.get('summary') or '整句采音'), turn=len(job['actions'])
    )
    if stage == 'sound_mark' and job['listenReview']:
        job.update(listenDraft=rec, stage='sound_check')
        return
    if previous:
        rec['initial'] = previous
    job['listenRows'].append(rec)
    if n + 1 < len(job['listenPackets']):
        b = job['listenPackets'][n + 1]['first']
        i = next(i for i, s in enumerate(segs) if s['fromBar'] <= b <= s['toBar'])
        job.update(listenIndex=n + 1, index=i, stage='sound_mark')
    else:
        try:
            lock(folder, job)
        except Exception:
            job['listenRows'].pop()
            raise
    job.pop('listenDraft', None)
