"""V6 song budgets. Calibrate only on official chart events, never on previous model runs."""

from collections import Counter
from itertools import groupby
import json
import math
from pathlib import Path
import zlib

import numpy as np
from . import segments, songform, gesture_metrics as gm


def enabled(job):
    return job.get('arrangementVersion') in (6, 7, 8, 9, 10)


def settings(style=60, stamina=50, autonomy='balanced'):
    for key, value in [('谱风', style), ('体力', stamina)]:
        if type(value) is not int or not 0 <= value <= 100:
            raise ValueError(key + '需要 0–100 的整数')
    if autonomy not in ('low', 'balanced', 'high'):
        raise ValueError('改写幅度可选低、平衡或不限')
    lead = math.floor(
        float(np.interp(style, [0, 40, 60, 80, 95, 100], [0, 8, 20, 50, 90, 100])) + 0.5
    )
    return dict(style=style, mixed=style, lead=lead, stamina=stamina, autonomy=autonomy)


def skill():
    text = (Path(__file__).resolve().parents[1] / 'skills/maimai-rhythm-design/SKILL.md').read_text(
        'utf8'
    )
    return text.split('---', 2)[-1].split('见[资料与证据边界]')[0].strip()


def rolling(taps, begin, end):
    ticks = np.arange(begin, end - 4 + 0.00002, 1.0)
    taps = np.sort(taps)
    return (
        np.searchsorted(taps, ticks + 4 - 0.00002) - np.searchsorted(taps, ticks - 0.00002)
    ).tolist()


def rates(roll, low, high):
    busy = [x >= high for x in roll]
    peak = max((len(list(g)) + 3 for k, g in groupby(busy) if k), default=0)
    return (100 * sum(busy) / len(roll), 100 * sum(x <= low for x in roll) / len(roll), peak)


def calibrate(root, level, bpm, stamina):
    """Each peer has equal weight regardless of duration. No raw studies leave this function."""
    with segments.database(root) as db:
        charts = [
            json.loads(r[0]) for r in db.execute("SELECT meta FROM docs WHERE difficulty='master'")
        ]
        same = [d for d in charts if str(d['level']) == str(level)]
        near = [d for d in same if d.get('bpm') and abs(float(d['bpm']) / bpm - 1) <= 0.150001]
        use = near if len(near) >= 12 else same
        rolls = []
        for d in use:
            row = db.execute('SELECT data FROM timeline WHERE cid=?', (d['id'],)).fetchone()
            if not row:
                continue
            ev = json.loads(zlib.decompress(row[0]))['events']
            if not ev:
                continue
            v = rolling(
                [x['t'] for x in ev if x['k'] == 'tap'],
                min(x['t'] for x in ev),
                max(x.get('end', x['t']) for x in ev),
            )
            if v:
                rolls.append(v)
    if not rolls:
        # An unknown level must never silently opt out of the stamina checks.
        raise ValueError('当前曲库没有这个等级的体力样本，请检查 level')
    width = max(map(max, rolls)) + 1
    cdf = np.mean([np.cumsum(np.bincount(v, minlength=width)) / len(v) for v in rolls], axis=0)
    low, middle, high, burst = [int(np.searchsorted(cdf, p)) for p in (0.25, 0.50, 0.75, 0.90)]
    ratios = np.array([rates(v, low, high) for v in rolls])

    def limits(percentile):
        hi, _, length = np.percentile(ratios, percentile, axis=0)
        light = np.percentile(ratios[:, 1], 100 - percentile)
        return dict(
            highMax=round(float(hi), 2),
            lightMin=round(float(light), 2),
            continuousMax=math.ceil(float(length)),
        )

    pct = float(np.interp(stamina, [0, 50, 100], [50, 90, 100]))
    return dict(
        level=str(level),
        bpm=bpm,
        n=len(rolls),
        near=use is near,
        low=low,
        median=middle,
        high=high,
        burst=burst,
        aim=limits(max(25, pct - 15)),
        limits=limits(pct),
    )


def tiles(seg):
    """Anchor full windows to real section starts, attaching a one-bar tail to its neighbour."""
    starts = list(range(seg['fromBar'], seg['toBar'] + 1, 4))
    if len(starts) > 1 and starts[-1] == seg['toBar']:
        starts.pop()
    return [[a, b - 1] for a, b in zip(starts, starts[1:] + [seg['toBar'] + 1])]


def init(folder, job):
    plan = job['plan']
    controls = job['controls']
    groups = [tiles(seg) for seg in plan['segments']]
    count = sum(map(len, groups))
    job['budget'] = dict(
        controls=controls,
        windows=groups,
        count=count,
        mixedMin=math.ceil(controls['mixed'] * count / 100),
        leadMin=math.ceil(controls['lead'] * count / 100),
        pressure=calibrate(
            folder.parent / 'knowledge', plan['level'], plan['bpm'], controls['stamina']
        ),
    )


def allocate(job, answer):
    b = job['budget']
    assigned = []
    for i, (entry, windows) in enumerate(zip(answer['sections'], b['windows'])):
        m, l = entry.get('mixed'), entry.get('lead')
        if type(m) is not int or type(l) is not int or not 0 <= l <= m <= len(windows):
            raise ValueError(f'第 {i+1} 段要提供整数 0 ≤ lead ≤ mixed ≤ {len(windows)}')
        if not str(entry.get('effort') or '').strip():
            raise ValueError('每段须预先安排出力、减负及交接')
        assigned.append(dict(mixed=m, lead=l, effort=entry['effort'], windows=windows))
    for key in ('mixed', 'lead'):
        total = sum(x[key] for x in assigned)
        if total < b[key + 'Min']:
            raise ValueError(
                f"{key} 分配了 {total} 窗，全曲至少需要 {b[key+'Min']} 窗。可按音乐在段间调剂"
            )
    if b['controls']['style'] == 0 and any(a['mixed'] for a in assigned):
        raise ValueError('纯键模式不分配滑轨')
    return assigned


def style_windows(events, seg, blocks):
    """Coverage uses the same relation logic as the V5 audit. Time stays in actual beats."""
    traces = gm.features(events)
    results = []
    for a, b in blocks:
        left = seg['start'] + (a - seg['fromBar']) * seg['barSeconds']
        right = left + (b - a + 1) * seg['barSeconds']
        selected = [dict(s, beat=0) for s in traces if left - gm.EPS <= s['t'] < right - gm.EPS]
        w = gm.coverage([dict(beat=0)], selected)[0]
        w.pop('bar')
        results.append(dict(bars=[a, b], **w))
    return results


def check_style(events, seg, assignment, controls):
    blocks = style_windows(events, seg, assignment['windows'])
    m = sum(w['mixed'] for w in blocks)
    l = sum(w['lead'] for w in blocks)
    failures = []
    if m < assignment['mixed'] or l < assignment['lead']:
        failures.append(
            f"综合窗 {m}/{assignment['mixed']}，星星主导窗 {l}/{assignment['lead']}，按实测补足动作关系"
        )
    if controls['style'] == 0 and any('move' in e for e in events):
        failures.append('纯键设置不允许滑轨')
    return dict(mixed=m, lead=l, windows=blocks, failures=failures)


def pressure(events, limit, whole=False):
    if not events:
        return dict(failures=[], windows=0)
    taps = [e['t'] for e in events if e['k'] == 'tap']
    a = min(x['t'] for x in events)
    b = max(x.get('end', x['t']) for x in events)
    w = rolling(taps, a, b)
    if not w:
        return dict(failures=[], windows=0)
    heavy, light, longest = rates(w, limit['low'], limit['high'])
    spans = []
    cursor = 0
    for hot, group in groupby(w, key=lambda n: n >= limit['high']):
        size = len(list(group))
        if hot:
            spans.append([round(a + cursor, 3), round(a + cursor + size + 3, 3)])
        cursor += size
    bounds = limit['limits']
    failures = []
    if longest > bounds['continuousMax']:
        failures.append(f"连续高压 {longest}s 超过 {bounds['continuousMax']}s，优先在峰间安排恢复")
    if whole and len(w) >= 16:
        if heavy > bounds['highMax'] + 0.005:
            failures.append(f"高压窗 {heavy:.1f}% 超过 {bounds['highMax']}%")
        if light < bounds['lightMin'] - 0.005:
            failures.append(f"低击打窗 {light:.1f}% 少于 {bounds['lightMin']}%")
    return dict(
        high=round(heavy, 2),
        light=round(light, 2),
        longest=longest,
        windows=len(w),
        peaks=sorted(spans, key=lambda r: r[0] - r[1])[:6],
        maxTap4=max(w),
        failures=failures,
    )


def hand_load(solution, offset):
    """Keep sustained contact distinct from a continuous stream of independent taps."""
    result = {}
    for hand in 'LR':
        notes = [n for n in solution['notes'] if any(x['hand'] == hand for x in n['strokes'])]
        taps = np.sort([n['time'] for n in notes if n['kind'] == 'tap'])
        if not len(taps):
            continue
        row = dict(taps=len(taps))
        for width in (4, 16):
            counts = np.searchsorted(taps, taps + width - 0.00002) - np.arange(len(taps))
            i = int(np.argmax(counts))
            row[f'peak{width}'] = dict(
                second=round(float(taps[i]) + offset, 4), taps=int(counts[i])
            )
        frames = solution['tracks'][hand]
        row['contactSeconds'] = round(
            sum(b[0] - a[0] for a, b in zip(frames, frames[1:]) if a[3]), 2
        )
        row['peakSpeed'] = round(
            max(
                (
                    math.dist(a[1:3], b[1:3]) / (b[0] - a[0]) / solution['buttonRadius']
                    for a, b in zip(frames, frames[1:])
                    if b[0] > a[0] + 1e-8
                ),
                default=0,
            ),
            2,
        )
        result[hand] = row
    return result
