"""Time grids and phrase relationships derived from the recording, never a reference chart."""

import math
import re
from bisect import bisect_right
from collections import Counter

import numpy as np

from . import media, repertoire


def validate(answer, duration):
    """Integrate the meter and tempo of each section; avoid independently rounded offsets."""
    initial = float(answer['bpm'])
    first = float(answer['first'])
    level = str(answer['level'])
    if (
        not 20 <= initial <= 1000
        or not 0 <= first < duration
        or not level.strip()
        or any(c in level for c in '\r\n&')
        or not answer.get('segments')
    ):
        raise ValueError('请检查首拍、拍速、等级和乐段')
    elapsed = first
    cursor = 1
    parts = []
    for n, s in enumerate(answer['segments'], 1):
        bpm = float(s.get('bpm', initial))
        meter = str(s.get('meter', '4/4'))
        match = re.fullmatch(r'([1-9][0-9]?)/(1|2|4|8|16|32)', meter)
        if not match or not 20 <= bpm <= 1000:
            raise ValueError(f'第 {n} 段拍号或四分音符 BPM 无效')
        beats = int(match[1]) * 4 / int(match[2])
        unit = beats * 60 / bpm
        a, b = s['fromBar'], s['toBar']
        if type(a) is not int or type(b) is not int or a != cursor or b < a:
            raise ValueError(f'请用连续的整小节，第 {n} 段应从 {cursor} 开始')
        count = b - a + 1
        end = elapsed + count * unit
        if elapsed >= duration or end > duration + unit + 0.001:
            raise ValueError(f'第 {n} 段超出录音，计算结束 {end:.3f} 秒')
        if not all(isinstance(s.get(k), str) and s[k].strip() for k in ('name', 'intent')):
            raise ValueError('请按音乐功能命名并说明实际听到的依据')
        parts.append(
            dict(
                name=s['name'],
                intent=s['intent'],
                bpm=bpm,
                meter=meter,
                barSeconds=unit,
                beats=beats,
                fromBar=a,
                toBar=b,
                barCount=count,
                start=round(elapsed, 6),
                end=round(end, 6),
            )
        )
        cursor = b + 1
        elapsed = end
    links = answer.get('returns', [])
    if not isinstance(links, list):
        raise ValueError('returns 需要是乐句关系数组')
    for link in links:
        a, b, size = (link[k] for k in ('firstBar', 'againBar', 'bars'))
        if (
            not all(type(x) is int and x >= 1 for x in (a, b, size))
            or a + size > b
            or b + size > cursor
            or not str(link.get('cue', '')).strip()
        ):
            raise ValueError('复现关系需要两处不重叠的曲内小节范围以及音乐依据')
    return dict(
        summary=answer['summary'],
        level=level,
        bpm=initial,
        first=first,
        segments=parts,
        returns=links,
    )


def grid(plan):
    return [
        (k, s['start'] + (k - s['fromBar']) * s['barSeconds'], s['barSeconds'])
        for s in plan['segments']
        for k in range(s['fromBar'], s['toBar'] + 1)
    ]


def recordings(folder, rows):
    """One row per real measure. Sixteen positions are bins, never a quantisation rule."""
    if not (folder / 'features.npz').is_file() or not (folder / 'bands.npz').is_file():
        return [], [], []
    with np.load(folder / 'features.npz') as f, np.load(folder / 'bands.npz') as b:
        onset, env, levels = f['onset'], f['env'], b['levels']
    result = []
    pitch = []
    bands = []
    for number, t, unit in rows:
        peaks = []
        for k in range(16):
            p = round((t + unit * k / 16) * media.FPS)
            gap = max(1, min(8, round(unit * media.FPS / 32)))
            peaks.append(round(100 * float(onset[max(0, p - gap) : p + gap + 1].max(initial=0))))
        body = env[round(t * media.FPS) : round((t + unit) * media.FPS)]
        steps = []
        for k in range(8):
            part = levels[int((t + unit * k / 8) * 100) : int((t + unit * (k + 1) / 8) * 100)]
            steps.append(part.mean(axis=0) if len(part) else np.zeros(15))
        steps = np.asarray(steps)
        bands.append(steps[:, :3].flatten())
        pitch.append(steps[:, 3:].flatten())
        result.append(
            dict(
                bar=number,
                start=round(t, 5),
                seconds=round(unit, 6),
                onsets=peaks,
                energy=round(float(body.mean()) * 100) if len(body) else 0,
                bands=steps[:, :3].mean(axis=0).round().astype(int).tolist(),
                accents=sum(x >= 55 for x in peaks),
            )
        )
    return result, pitch, bands


def returns(rows, pitch, bands):
    """Find candidate phrase pairs on multiple scales. Never infer identical lyrics."""
    n = len(rows)
    choices = []
    for length in (8, 4):
        if n < 2 * length:
            continue
        # Sample very long grids at a coarser stride.
        stride = max(1, math.ceil(n / 360))
        starts = range(0, n - length + 1, stride)

        def corr(series):
            x = np.array([np.asarray(series[i : i + length]).flatten() for i in starts])
            x = x - x.mean(axis=1, keepdims=True)
            x /= np.maximum(np.linalg.norm(x, axis=1)[:, None], 1e-9)
            return x @ x.T

        pulse = corr([r['onsets'] for r in rows])
        chroma = corr(pitch)
        score = 0.38 * pulse + 0.53 * chroma + 0.09 * corr(bands)
        for a, b in zip(*np.where(np.triu(score >= 0.54, 1))):
            i, j = starts[a], starts[b]
            if j - i < length or min(pulse[a, b], chroma[a, b]) < 0.30:
                continue
            if min(sum(r['energy'] for r in rows[k : k + length]) for k in (i, j)) < length * 6:
                continue
            bias = (0.045 if not i % 4 and not j % 4 else 0) + (0.06 if length == 8 else 0)
            choices.append((float(score[a, b]) + bias, i, j, length))
    out = []
    for _, i, j, length in sorted(choices, reverse=True):
        if any(
            x['firstBar'] - 1 <= i
            and i + length <= x['firstBar'] - 1 + x['bars']
            and x['againBar'] - x['firstBar'] == j - i
            for x in out
        ):
            continue
        if any(abs(x['firstBar'] - i - 1) < 4 and abs(x['againBar'] - j - 1) < 4 for x in out):
            continue
        out.append(
            dict(firstBar=i + 1, againBar=j + 1, bars=length, cue='起音与色度近似，复听确认')
        )
        if len(out) >= 8:
            break
    return out


def analyze(folder, plan):
    rows, pitch, bands = recordings(folder, grid(plan))
    pairs = list(plan.get('returns', []))
    for link in returns(rows, pitch, bands):
        if not any(
            (p['firstBar'], p['againBar']) == (link['firstBar'], link['againBar']) for p in pairs
        ):
            pairs.append(link)
    return dict(bars=rows, returns=pairs, changes=changes(rows))


def changes(rows):
    """Pre-writing listening suggestions, without classifying the musical form."""
    hints = []
    for i in range(1, len(rows)):
        a, b = rows[i - 1 : i + 1]
        energy = b['energy'] - a['energy']
        delta = b['accents'] - a['accents']
        if abs(energy) >= 14 or abs(delta) >= 5:
            hints.append(
                dict(bar=b['bar'], second=b['start'], energyChange=energy, accentChange=delta)
            )
    if rows:
        i = len(rows) - 1
        while i >= 0 and rows[i]['accents'] <= 3:
            i -= 1
        if len(rows) - i > 2:
            hints.append(
                dict(bars=[i + 2, len(rows)], listen='核对最后一次实音、衰减与释放，勿按素材补点')
            )
    return hints


def layout(plan, recording, answer):
    """Freeze the musical decisions for every passage before querying a chart."""
    result = answer.get('sections')
    if (
        answer.get('action') != 'layout'
        or not isinstance(result, list)
        or len(result) != len(plan['segments'])
    ):
        raise ValueError('请先给出全曲 layout，每个大段都要有乐句安排')
    sections = []
    for i, (seg, entry) in enumerate(zip(plan['segments'], result), 1):
        cursor = seg['fromBar']
        zones = []
        for z in entry['phrases']:
            a, b = z['fromBar'], z['toBar']
            if (
                type(a) is not int
                or type(b) is not int
                or a != cursor
                or not a <= b <= seg['toBar']
            ):
                raise ValueError(f'第 {i} 段乐句范围应连续，下一句从 {cursor} 小节开始')
            if not all(
                isinstance(z.get(k), str) and z[k].strip() for k in ('cue', 'character', 'approach')
            ):
                raise ValueError('每句需要听到的线索、自由描述的特性和具体写法')
            zones.append({k: z[k] for k in ('fromBar', 'toBar', 'cue', 'character', 'approach')})
            cursor = b + 1
        if cursor != seg['toBar'] + 1:
            raise ValueError(f'第 {i} 段的计划未覆盖到第 {seg["toBar"]} 小节')
        queries = entry.get('searches', [{}])
        if not isinstance(queries, list) or not 1 <= len(queries) <= 3:
            raise ValueError('每段请给一至三组检索条件')
        sections.append(dict(phrases=zones, searches=[repertoire.validate(q) for q in queries]))
    replies = answer.get('relationships', {})
    links = []
    for n, link in enumerate(recording['returns'], 1):
        key = f'L{n}'
        if (
            not isinstance(replies, dict)
            or not isinstance(replies.get(key), str)
            or not replies[key].strip()
        ):
            raise ValueError(f'复听 {key} 的两处乐句，说明如何呼应、发展，或为何无需关联')
        links.append(dict(link, id=key, decision=replies[key]))
    return dict(sections=sections, links=links, summary=answer['summary'])


def initial(folder, analysis, duration):
    bpm = float(analysis.get('bpm') or 0)
    start = float(analysis.get('first') or 0)
    if not 20 <= bpm <= 1000 or not 0 <= start < duration:
        return []
    step = 240 / bpm
    rows = [(i + 1, start + i * step, step) for i in range(int((duration - start) / step))]
    return returns(*recordings(folder, rows))


def counts(events, rows):
    """Times are absolute song seconds. Include held and travelling actions crossing bar lines."""
    if not rows:
        return []
    starts = [r['start'] for r in rows]
    buckets = [[] for _ in rows]
    for event in events:
        pos = bisect_right(starts, event['t'] + 0.00002) - 1
        if pos >= 0 and event['t'] < starts[pos] + rows[pos]['seconds'] - 0.00002:
            buckets[pos].append(event)
    out = []
    for r, group in zip(rows, buckets):
        t = r['start']
        heads = [x for x in group if x.get('head', True)]
        beat = Counter(round((e['t'] - t) / r['seconds'], 5) for e in heads)
        support = [r['onsets'][min(15, max(0, round(x * 16)))] for x in beat]
        out.append(
            dict(
                bar=r['bar'],
                attacks=len(beat),
                doubles=sum(v > 1 for v in beat.values()),
                slides=sum('move' in x for x in group),
                holds=sum(x['k'] in ('hold', 'touch_hold') for x in group),
                touches=sum(x['k'].startswith('touch') for x in group),
                carry=sum(x['t'] < t - 0.00002 and x.get('end', 0) > t + 0.00002 for x in events),
                pulse=sorted(beat),
                weak=sum(x < 36 for x in support),
                active=sum(x >= 55 for x in support),
            )
        )
    return out


def questions(rows, observed, pairs):
    """Triage listening locations. These observations never force filling a rest."""
    if not rows:
        return []
    out = []

    def ask(kind, a, b, reason):
        out.append(dict(kind=kind, bars=[a, b], reason=reason))

    base = rows[0]['bar']
    for i, (r, x) in enumerate(zip(rows, observed)):
        k = x['bar']
        if x['attacks'] and (
            r['energy'] <= 2
            or (r['accents'] <= 1 and x['weak'] >= 2 and x['weak'] * 2 >= x['attacks'])
        ):
            begin = i
            while begin > 0 and i - begin < 3 and rows[begin - 1]['accents'] <= 3:
                begin -= 1
            a = rows[begin]['bar']
            if out and out[-1]['kind'] == 'decay' and out[-1]['bars'][1] >= a - 1:
                out[-1]['bars'][1] = k
            else:
                ask('decay', a, k, '录音起音稀少但仍在落键，逐个核对声部，可留白或只延续前音')
        if r['accents'] >= 6 and x['attacks'] <= 1 and x['active'] == 0:
            ask('missed', k, k, '强起音集中却没有对应落键，检查拖音、留白或遗漏的主旋律')
        if i:
            prev = observed[i - 1]
            if (
                abs(x['attacks'] - prev['attacks']) >= 5
                and abs(r['accents'] - rows[i - 1]['accents']) <= 2
                and abs(r['energy'] - rows[i - 1]['energy']) <= 15
            ):
                ask('development', k - 1, k, '录音脉冲接近，谱面密度突变，复听渐进是否断开')
    for link in pairs:
        a, b, size = link['firstBar'], link['againBar'], link['bars']
        if a < base or b + size > base + len(rows):
            continue

        def evidence(start):
            return [
                [x[k] for k in ('attacks', 'doubles', 'slides', 'holds', 'touches')]
                for x in observed[start - base : start - base + size]
            ]

        out.append(
            dict(
                kind='return',
                bars=[b, b + size - 1],
                earlier=[a, a + size - 1],
                reason='可能重复的唱段，核查共用的采音动机、动作回归及变化依据',
                previous=evidence(a),
                actual=evidence(b),
            )
        )
    return out
