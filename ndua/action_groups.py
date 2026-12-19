"""V6 binds contiguous source actions to local target phrases, not author explanations."""

import math
from collections import Counter

from . import fidelity, gesture_metrics as gm

RATIO = {'low': 0.80, 'balanced': 0.67, 'high': 0.55}
SCOPE = {'low': 0.75, 'balanced': 0.40, 'high': 0.25}


def normalize(events, start, width, origin=0):
    """One local source or target measure has four normalised comparison beats."""
    return [dict(e, beat=round((e['t'] - start) * 4 / width, 5) + origin) for e in events]


def cut(events, a, b):
    return [
        dict(e, beat=round(e['beat'] - a * 4, 5))
        for e in events
        if a * 4 - gm.EPS <= e['beat'] < b * 4 - gm.EPS
    ]


def longest(times):
    prev = -100
    n = best = 0
    for t in sorted(set(times)):
        n = n + 1 if t - prev <= 1.25 + gm.EPS else 1
        best = max(n, best)
        prev = t
    return best


def describe(events):
    """Count distinct attacks separately from simultaneous trajectories."""
    tr = gm.features(events)
    outer = Counter(
        round(e['beat'], 4) for e in events if e.get('head', True) and fidelity.outer(e)
    )
    pairs = [t for t, n in outer.items() if n >= 2]
    starts = [round(s['beat'], 4) for s in tr]
    coupled = sum(int(s['moving'] or s['wait'] or s['lock'] or s['launch']) for s in tr)
    obj = dict(
        tracks=len(tr),
        starts=len(set(starts)),
        pairs=len(pairs),
        holds=sum(e['k'] == 'hold' for e in events),
        touches=sum(e['k'].startswith('touch') for e in events),
        chain=sum(s['chain'] for s in tr),
        fork=sum(s['fork'] for s in tr),
        wifi=sum(s['wifi'] for s in tr),
        parallel=sum(s['pair'] for s in tr),
        stagger=sum(s['stagger'] for s in tr),
        coupled=coupled,
        fast=sum(s['fast'] for s in tr),
        instant=sum(
            s['start'] - s['t'] <= 0.24 + gm.EPS and s['end'] - s['start'] <= 0.15 + gm.EPS
            for s in tr
        ),
        hits=len({round(e['beat'], 4) for e in events if e.get('head', True)}),
        pairRun=longest(pairs),
        slideRun=longest(starts),
    )
    return {k: int(v) for k, v in obj.items() if v}


def counts_by_bar(events, size):
    return [describe(cut(events, i, i + 1)) for i in range(size)]


def categories(v, size):
    n = v.get('tracks', 0)
    return [
        k
        for k, present in (
            ('sparse', 0 < n <= max(1, size // 2)),
            ('fast', v.get('fast', 0) >= 2),
            ('instant', v.get('instant', 0) >= 1),
            ('dense', n >= size * 2 and v.get('starts', 0) >= size),
            ('complex', any(v.get(k) for k in ('chain', 'fork', 'wifi', 'stagger'))),
            ('doubles', v.get('pairs', 0) >= size * 2),
            ('keys', not n),
        )
        if present
    ]


def span(events):
    if not events:
        return 0.0
    return round((max(x['beat'] for x in events) - min(x['beat'] for x in events)) / 4, 3)


def durations(events):
    """Measure the carrier itself, so filler at both ends cannot fake two bars."""
    outer = Counter(
        round(e['beat'], 4) for e in events if e.get('head', True) and fidelity.outer(e)
    )
    return dict(
        starts=sorted({round(e['beat'], 4) for e in events if 'move' in e}),
        pairs=sorted(k for k, n in outer.items() if n >= 2),
    )


def carrier_spans(events):
    spans = {}
    for name, times in durations(events).items():
        if len(times) >= 4 and times[-1] - times[0] >= 4:
            spans[name] = dict(
                span=round((times[-1] - times[0]) / 4, 3),
                bars=len({math.floor(t / 4 + 0.00001) for t in times}),
            )
    return spans


def source_detail(row):
    ev = row['events']
    size = row['bars']
    spans = []
    # Offer verified subranges rather than counting a single bar somewhere in a whole song.
    for length in dict.fromkeys([2, 4, size]):
        if length > size or length < 2:
            continue
        for k in range(size - length + 1):
            group = cut(ev, k, k + length)
            bars = counts_by_bar(group, length)
            if not all(b.get('hits', 0) > 0 for b in bars) or span(group) < length - 0.9:
                continue
            v = describe(group)
            types = categories(v, length)
            carriers = carrier_spans(group)
            if 'dense' in types and 'starts' not in carriers:
                types.remove('dense')
            if 'doubles' in types and 'pairs' not in carriers:
                types.remove('doubles')
            spans.append(dict(source=[k + 1, k + length], types=types, counts=v))
    return spans


def minima(source, autonomy):
    """The greatest permitted freedom applies to expression, never erasing a pattern."""
    factor = RATIO[autonomy]
    required = {}
    for k, n in source.items():
        if k in ('pairRun', 'slideRun') and n < 3:
            continue
        if k in ('holds', 'touches') and n < 2 and autonomy != 'low':
            continue
        if k in ('fast', 'instant') and autonomy != 'low':
            continue
        if k == 'hits' and autonomy != 'low':
            # A decorative hold or single star cannot excuse erasing the keyboard pattern.
            if n <= 2:
                continue
            required[k] = math.ceil(n * 0.5)
            continue
        if k == 'coupled' and n < 2 and autonomy != 'low':
            continue
        required[k] = max(math.floor(n * 0.5) + 1, math.floor(factor * n + 0.5))
    return required


def group_plan(job, i, uses, pool):
    section = job['plan']['segments'][i]
    settings = job['controls']
    mode = settings['autonomy']
    assigned = section['allocation']
    records = []
    seen = set()
    actual = set()
    for use in uses:
        key = use['pick']
        row = pool[key]
        source = use.get('source')
        info = next((s for s in row['groups'] if s['source'] == source), None)
        if not info:
            raise ValueError(f'{key} 必须选一个有连续动作的 groups.source 区间')
        length = source[1] - source[0] + 1
        ev = cut(row['events'], source[0] - 1, source[1])
        labels = info['types']
        actual.update(labels)
        minTotal = minima(info['counts'], mode)
        for label in ('fast', 'instant'):
            if label in labels and label == assigned.get('focus'):
                n = info['counts'][label]
                minTotal[label] = max(minTotal.get(label, 0), n // 2 + 1)
        bars = counts_by_bar(ev, length)
        barMin = []
        for bar in bars:
            req = {
                k: n
                for k, n in minima(bar, mode).items()
                if k
                in ('tracks', 'starts', 'pairs', 'chain', 'fork', 'wifi', 'parallel', 'stagger')
                or (k in ('holds', 'touches', 'hits') and bar[k] >= 2)
            }
            # Cross-bar coupling is measured on the full group.
            barMin.append(req)
        for start, end in use['ranges']:
            if end - start + 1 != length:
                raise ValueError(f'{key} 的每个目标范围必须为 {length} 小节，可给多组重复范围')
            covered = set(range(start, end + 1))
            if covered & seen:
                raise ValueError('同一小节不能抵扣两组动作，请将不同动作组顺次编排')
            seen.update(covered)
            records.append(
                dict(
                    id=f'S{i+1}G{len(records)+1}',
                    pick=key,
                    source=source,
                    target=[start, end],
                    focus=assigned.get('focus') if assigned.get('focus') in labels else None,
                    sourceCounts=info['counts'],
                    minTotal=minTotal,
                    perBar=barMin,
                    sourceBars=bars,
                    carriers=carrier_spans(ev),
                    minSpan=round(max(length - 0.9, min(length - 0.5, span(ev) * 0.8)), 3),
                    intent=use['borrow'],
                    events=ev,
                )
            )
    needed = math.ceil(section['barCount'] * SCOPE[mode])
    if len(seen) < needed:
        raise ValueError(f'当前借鉴覆盖 {len(seen)} 小节，需要至少 {needed} 小节，可重复或组合')
    focus = assigned.get('focus')
    if focus and focus not in actual:
        raise ValueError(f'本段须实际借入 {focus} 动作，不能用同一谱例的别处替代')
    if settings['style'] == 0 and any(g['sourceCounts'].get('tracks') for g in records):
        raise ValueError('纯键倾向须选择不带滑轨的动作区间')
    if assigned['mixed'] and not any(g['sourceCounts'].get('tracks') for g in records):
        raise ValueError('已规划综合窗，所选动作组需要滑轨')
    return records


def visible(group):
    return {k: v for k, v in group.items() if k != 'events'}


def carrier_limits(group):
    return {key: dict(minActiveBars=max(2, math.ceil(v['bars'] * .67 - 1e-6)),
                      minFirstToLastBars=round(max(1, v['span'] * .67), 6))
            for key, v in group['carriers'].items()}


def verify(group, events, mode):
    a, b = group['target']
    length = b - a + 1
    current = describe(events)
    bars = counts_by_bar(events, length)
    issues = []

    selective = group.get('allowReduction', False)

    def limit(k, minimum, got, reference):
        if selective and k in ('pairs', 'pairRun', 'holds', 'touches'):
            fraction = min(1, got.get('hits', 0) / max(1, reference.get('hits', 0)))
            return max(1, math.ceil(minimum * fraction - 1e-6))
        return minimum

    def check(label, got, needs, reference):
        for k, minimum in needs.items():
            minimum = limit(k, minimum, got, reference)
            if got.get(k, 0) < minimum:
                issues.append(f"{label} {k}={got.get(k,0)}，至少 {minimum}")

    check(f'{a}–{b}', current, group['minTotal'], group.get('sourceCounts', {}))
    if (
        group.get('focus') == 'sparse'
        and current.get('tracks', 0) > group['sourceCounts']['tracks'] + 1
    ):
        issues.append('低密度组的滑轨数最多比源组多一条，勿用堆星抵扣其他窗口')
    for n, bar in enumerate(bars):
        check(str(a + n), bar, group['perBar'][n], group['sourceBars'][n] if selective else {})
        if not bar.get('hits') and not group.get('allowRests'):
            issues.append(f'第 {a+n} 小节动作中断')
    width = span(events)
    for local in group.get('sustained', []):
        k, first, last, required = local
        actual_span = describe(cut(events, first, last))
        observed = actual_span.get(k, 0)
        if selective and k=='pairs':
            original = dict(hits=sum(x.get('hits',0) for x in group['sourceBars'][first:last]))
            required = limit(k, required, actual_span, original)
        if observed < required:
            issues.append(f'{a+first}–{a+last-1} 连续 {k}={observed}，需保留至少 {required}')
    realised = durations(events)
    for name, expected in carrier_limits(group).items():
        times = realised[name]
        active = len({math.floor(t / 4 + 0.00001) for t in times})
        distance = (times[-1] - times[0]) / 4 if times else 0
        if active < expected['minActiveBars'] or distance + .0001 < expected['minFirstToLastBars']:
            issues.append(f"{name} 动作组被压缩，实际涉及 {active} 小节，至少 {expected['minActiveBars']}，"
                          f"首次到末次相距 {distance:.3f} 小节，至少 {expected['minFirstToLastBars']}")
    if width + 1e-4 < group['minSpan']:
        issues.append(f"表达跨度 {width} 小节，至少 {group['minSpan']}，不能集中在一端")
    alignment = None
    if mode == 'low':
        # A single rotation/reflection is shared by the whole group.
        ordered = float(max(fidelity.sequence_scores(group['events'], events, allow_reduction=selective)))
        alignment = round(100 * ordered, 2)
        if ordered < 0.75 - 1e-5:
            issues.append(f'低改写幅度要求有序配合度 ≥75%，实际 {alignment}%')
    return dict(
        id=group['id'],
        target=[a, b],
        expected=group['sourceCounts'],
        actual=current,
        perBar=bars,
        span=width,
        minimumSpan=group['minSpan'],
        failures=issues,
        order=alignment,
        carrierTimes=realised,
    )
