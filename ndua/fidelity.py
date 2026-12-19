"""Reference-relative gates. Only physical observations and timing enter the verdict."""

from collections import Counter
from itertools import groupby
import math
import re

import numpy as np

from . import sequence

EPS = 0.00002
STRICT = 0.75
ADAPT = 0.60
PRESERVE = 0.70


def ratio(a, b):
    return a / b if b else 0.0


def overlap(a, b):
    """Intersection of normalised histograms. An absent distribution is not a match."""
    x, y = sum(a.values()), sum(b.values())
    if not x or not y:
        return float(x == y)
    return sum(min(a[k] / x, b[k] / y) for k in a.keys() & b.keys())


def gap(a, b):
    n = abs(a - b)
    return min(n, 8 - n)


def outer(e):
    return e['p'] in tuple('12345678')


def profile(events):
    """Count independent traces (including branches) separately from simultaneous inputs."""
    kinds = Counter(e['k'] for e in events)
    roles = Counter()
    positions = Counter()
    adjacent = Counter()
    routes = Counter()
    shapes = Counter()
    durations = Counter()
    singles = []
    starts = [e for e in events if e.get('head', True)]
    previous = None
    pairs = split = mirror = switches = moves = same_pad = 0
    for _, group in groupby(starts, key=lambda e: round(e['beat'], 4)):
        chord = list(group)
        pads = sorted(int(e['p']) for e in chord if outer(e))
        singles.append(pads[0] if len(chord) == len(pads) == 1 else None)
        if len(chord) == len(pads) == 2:
            a, b = pads
            pairs += 1
            is_split = (a <= 4) != (b <= 4)
            split += is_split
            mirror += a + b == 9
            positions[('pair', gap(a, b), is_split)] += 1
            roles['双押'] += 1
            roles['同侧双押'] += not is_split
        if previous and pads:
            # Distance to the nearest previous outer strike, plus side transition.
            for p in pads:
                closest = min(gap(p, q) for q in previous)
                adjacent[closest] += 1
                same_pad += closest == 0
                moves += 1
            if len(pads) == len(previous) == 1:
                switches += (pads[0] <= 4) != (previous[0] <= 4)
        previous = pads

    slides = [e for e in events if 'move' in e]
    holds = [e for e in events if e['k'] in ('hold', 'touch_hold')]
    trace, cross = len(slides), 0
    for e in slides:
        a, b = int(e['p']), int(e['tail'])
        cross += (a <= 4) != (b <= 4)
        routes[gap(a, b)] += 1
        shape = tuple(
            re.sub('[0-9]', '', s).translate(str.maketrans({'<': '>', 'q': 'p', 'z': 's'}))
            for s in e['path']
        )
        shapes[shape] += 1
        durations[round((e['end'] - e['move']) * e['bpm'] / 60 * 4)] += 1
        roles['非直线轨迹'] += any(s != '-' for s in shape)
        roles['多段跨区'] += len(shape) > 1 and any(
            (a <= 4) != (int(s[-1]) <= 4) for s in e['path'] if s[-1:].isdigit()
        )
        roles['滑行轨迹'] += 1
        roles['连接轨迹'] += len(e['path']) > 1
        roles['分支轨迹'] += bool(e.get('shared'))
        roles['滑行中伴奏'] += any(e['move'] + EPS < x['t'] < e['end'] - EPS for x in starts)
        roles['等待期插键'] += any(e['t'] + EPS < x['t'] < e['move'] - EPS for x in starts)
        roles['滑尾接续'] += any(
            x['t'] > e['t'] + EPS
            and x['p'] == e['tail']
            and abs(x['move'] - e['end']) <= 0.045 + EPS
            for x in slides
        )
    roles['异侧滑尾'] = cross
    roles['长按'] = len(holds)
    roles['长按锁手'] = sum(
        len({x['t'] for x in starts if h['t'] + EPS < x['t'] < h['end'] - EPS and x['p'] != h['p']})
        >= 2
        for h in holds
    )
    roles['触摸'] = kinds['touch'] + kinds['touch_hold']
    roles['起音时刻'] = len({round(x['beat'], 4) for x in starts})
    # Look for repeated mirror answers after one or several successive single strikes.
    mirrored_runs = 0
    if len(singles) >= 12:
        for width in range(1, 5):
            for offset in range(2 * width):
                matches = [
                    bool(singles[i] and singles[i + width] and singles[i] + singles[i + width] == 9)
                    for i in range(offset, len(singles) - width)
                    if (i - offset) % (2 * width) < width
                ]
                if len(matches) >= 6 and sum(matches) / len(matches) >= 0.8:
                    mirrored_runs = max(mirrored_runs, sum(matches))
    return dict(
        kinds=kinds,
        roles=+roles,
        positions=positions,
        steps=adjacent,
        routes=routes,
        shapes=shapes,
        durations=durations,
        mirroredRuns=mirrored_runs,
        pairs=pairs,
        split=split,
        mirror=mirror,
        cross=cross,
        traces=trace,
        switches=switches,
        moves=moves,
        repeats=same_pad,
    )


def spatial(p):
    return dict(
        pairs=p['pairs'],
        split=p['split'],
        mirror=p['mirror'],
        traces=p['traces'],
        across=p['cross'],
        sideChanges=p['switches'],
        mirroredAnswers=p['mirroredRuns'],
    )


def habits(p, hands=()):
    """Look for sustained fixed-side patterns. Short intentional gestures alone are insufficient."""
    flags = []
    count = p['pairs']
    if count >= 5 and p['mirror'] / count >= 0.75:
        flags.append('中线镜像双押')
    if p['mirroredRuns'] and not p['cross'] and count - p['split'] < 2:
        flags.append('中线镜像轮答')
    if count >= 6 and p['split'] / count >= 0.90 and p['cross'] < 2:
        flags.append('双押长期左右分区')
    if p['traces'] >= 5 and ratio(p['cross'], p['traces']) <= 0.10 and count - p['split'] < 2:
        flags.append('滑行长期各守半区')
    if (
        p['moves'] >= 14
        and p['switches'] / p['moves'] >= 0.82
        and count - p['split'] < 2
        and not p['cross']
        and not p['roles']['长按锁手']
    ):
        flags.append('单点机械交替')
    if (
        len(hands) >= 24
        and ratio(sum(hands), len(hands)) <= 0.04
        and (
            count - p['split'] <= 1
            and not p['cross']
            and (count >= 5 or p['traces'] >= 4 or p['switches'] >= 10 or len(hands) >= 32)
        )
    ):
        flags.append('模拟手序固定分区')
    return flags


def sequence_scores(left, right, *, allow_reduction=False):
    """One common rotation/reflection for the whole passage. Preserve chronological order."""
    if not left or not right:
        return np.full(len(sequence.TRANSFORMS), float(not left and not right))
    a, b = sequence.descriptor(left), sequence.descriptor(right)
    shape = sequence.matrix([x[1] for x in a], [x[1] for x in b])
    rhythm = sequence.matrix([x[2] for x in a], [x[2] for x in b])
    dest = [sequence.location(x[3], 1, 0) for x in b]
    locations = np.stack(
        [
            sequence.matrix([sequence.location(x[3], d, k) for x in a], dest)
            for d, k in sequence.TRANSFORMS
        ]
    )
    scores = sequence.align(0.4 * shape + 0.35 * locations + 0.25 * rhythm)
    if allow_reduction and len(b) < len(a):
        # The original divisor is (source + actual) / 2. Compare retained
        # gestures against the best ordered subsequence of the same length.
        scores = np.minimum(1, scores * ((len(a) + len(b)) / (2 * len(b))))
    return scores


def subset(events, a, b):
    return [e for e in events if a * 4 - EPS <= e['beat'] < b * 4 - EPS]


def spans(bars):
    if bars <= 4:
        return [(0, bars)]
    return [(i, i + 4) for i in sorted(set(range(0, bars - 3, 2)) | {bars - 4})]


def rates(source, target, ordered):
    kind = overlap(source['kinds'], target['kinds'])
    parts = [
        (proximity(source[k], target[k]), max(sum(source[k].values()), sum(target[k].values())))
        for k in ('positions', 'steps', 'routes')
        if source[k] or target[k]
    ]
    location = sum(v * n for v, n in parts) / sum(n for _, n in parts) if parts else 1.0
    return dict(
        alignment=0.5 * ordered + 0.25 * kind + 0.25 * location,
        order=ordered,
        types=kind,
        positions=location,
    )


def proximity(a, b):
    """Credit close pad distances while retaining exact distribution as the first choice."""
    exact = overlap(a, b)
    if not a or not b or exact >= 1:
        return exact
    x, y = sum(a.values()), sum(b.values())
    remain = {k: max(0, a[k] / x - b[k] / y) for k in a}
    needs = {k: max(0, b[k] / y - a[k] / x) for k in b}
    for k in sorted(remain):
        for j in sorted(needs):
            near = abs(k - j) == 1 if isinstance(k, int) else abs(k[1] - j[1]) <= 1
            if near:
                n = min(remain[k], needs[j])
                remain[k] -= n
                needs[j] -= n
                exact += 0.65 * n
    return exact


def oriented(events, orientation):
    d, k = sequence.TRANSFORMS[orientation]
    if d == 1 and k == 0:
        return events
    rows = []
    for e in events:
        row = dict(e, p=sequence.transform(e['p'], d, k))
        if 'tail' in e:
            row['tail'] = sequence.transform(e['tail'], d, k)
            row['path'] = [
                re.sub('[1-8]', lambda m: sequence.transform(m[0], d, k), s) for s in e['path']
            ]
        rows.append(row)
    return rows


def losses(src, dst, threshold, local, *, allow_reduction=False):
    failures = []
    a, b = sum(src['kinds'].values()), sum(dst['kinds'].values())
    n, m = src['roles']['起音时刻'], dst['roles']['起音时刻']
    reduced = allow_reduction and m < n
    density = m / n if reduced else 1
    # Keep the distribution and shape checks, but no absolute source-hit floor
    # on a reduced phrase. Empty gestures still fail the structural comparison.
    if not reduced:
        for name, old, new in [('物件数', a, b), ('起音数', n, m)]:
            if abs(old - new) > int(local) and min(old, new) + EPS < max(old, new) * threshold:
                failures.append(f'{name} {new}/{old}')
        retained = sum((src['kinds'] & dst['kinds']).values())
        if retained + int(local) < max(a, b) * threshold - EPS:
            failures.append(f'原种类保留 {retained}/{max(a,b)}')
    if src['traces'] >= 4 and dst['traces']:
        if overlap(src['shapes'], dst['shapes']) + EPS < threshold - 0.15:
            failures.append('滑轨路径形态流失')
        if len(src['durations']) >= 3 and len(dst['durations']) == 1 and src['traces'] >= 6:
            failures.append('滑轨时值退化为单一档')
    for key, n in src['roles'].items():
        if reduced and key == '起音时刻':
            continue
        # An isolated secondary ornament need not occur in the exact same local bin.
        if n < 2 and (local or key not in ('滑行轨迹', '连接轨迹', '分支轨迹', '长按锁手')):
            continue
        if local and n < 4 and dst['roles'][key] >= n - 1:
            continue
        # Discrete counts use the nearest attainable target. The three main
        # distribution tests above keep their exact fractional floors.
        factor = density if key in ('双押','同侧双押','长按','长按锁手','触摸') else 1
        if dst['roles'][key] < max(1, math.floor(n * factor * threshold + 0.5 + EPS)):
            failures.append(f"{key} {dst['roles'][key]}/{n}")
    return failures


def compare(reference, candidate, bars, threshold=STRICT, hand_starts=(), *, allow_reduction=False):
    """Compare same-length excerpts. Beat zero is local. hand_starts are (beat, opposite)."""
    if not reference or bars < 1:
        raise ValueError('没有有效的锁定参考')
    tiles = []
    for a, b in spans(bars):
        left, right = subset(reference, a, b), subset(candidate, a, b)
        tiles.append((a, b, profile(left), profile(right), sequence_scores(left, right, allow_reduction=allow_reduction)))
    # A different global transform in every block would mask long-range drift.
    mean = np.mean([tile[-1] for tile in tiles], axis=0)
    orientation = int(np.argmax(mean))
    aligned = oriented(reference, orientation)
    ref, cur = profile(aligned), profile(candidate)
    metrics = rates(ref, cur, float(mean[orientation]))

    def percent(x):
        return {k: round(v * 100, 2) for k, v in x.items()}

    def below(metrics, floor):
        labels = {
            'alignment': '整体对齐',
            'types': '物件分布',
            'positions': '相对位置',
            'order': '排列次序',
        }
        return [
            f'{labels[k]} {v:.1%} < {limit:.0%}'
            for k, v in metrics.items()
            for limit in (floor - 0.10 if k == 'order' else floor,)
            if v + EPS < limit
        ]

    reasons = below(metrics, threshold) + losses(ref, cur, threshold, False, allow_reduction=allow_reduction)
    results = []
    floor = max(0.5, threshold - 0.10)
    for a, b, source, target, order in tiles:
        rotated = profile(subset(aligned, a, b)) if orientation else source
        m = rates(rotated, target, float(order[orientation]))
        fail = below(m, floor) + losses(rotated, target, floor, True, allow_reduction=allow_reduction)
        hand = [opposite for beat, opposite in hand_starts if 4 * a - EPS <= beat < 4 * b - EPS]
        risky = habits(target, hand)
        original = habits(source)
        for label in risky:
            if label == '模拟手序固定分区' and m['alignment'] >= 0.90 and not habits(target):
                continue
            if label not in original or m['alignment'] + EPS < STRICT:
                # A gesture inherited almost intact from a reference is handled
                # separately from a newly introduced left/right fallback.
                if label == '模拟手序固定分区' and original and m['alignment'] + EPS >= STRICT:
                    continue
                fail.append(label)
        results.append(
            dict(
                bars=[a + 1, b],
                **percent(m),
                spatial=spatial(target),
                flags=risky,
                inherited=original,
                failures=fail,
            )
        )
    hand = [opposite for _, opposite in hand_starts]
    overall = habits(cur, hand)
    for label in overall:
        if (
            label not in habits(profile(reference))
            or bars >= 8
            or metrics['alignment'] + EPS < STRICT
        ):
            reasons.append(label)
    # Also scan longer overlapping windows for a sustained fallback below the
    # minimum sample size of each individual four-bar check.
    if bars > 8:
        for i in range(bars - 7):
            interval = profile(subset(candidate, i, i + 8))
            group = [o for beat, o in hand_starts if 4 * i - EPS <= beat < 4 * (i + 8) - EPS]
            for label in habits(interval, group):
                if (
                    label == '模拟手序固定分区'
                    and not habits(interval)
                    and all(
                        r['alignment'] >= 90
                        for r in results
                        if i <= r['bars'][0] - 1 and r['bars'][1] <= i + 8
                    )
                ):
                    continue
                if (
                    label in habits(profile(subset(reference, i, i + 8)))
                    and label != '中线镜像双押'
                ):
                    continue
                reasons.append(f'第 {i+1}–{i+8} 小节：{label}')
    return dict(
        **percent(metrics),
        threshold=threshold * 100,
        localThreshold=round(floor * 100, 2),
        passed=not reasons and not any(row['failures'] for row in results),
        failures=reasons,
        windows=results,
        flags=overall,
        transform=list(sequence.TRANSFORMS[orientation]),
        spatial=spatial(cur),
        oppositeStarts=[sum(hand), len(hand)],
        referenceRoles=dict(ref['roles']),
        actualRoles=dict(cur['roles']),
        referenceKinds=dict(ref['kinds']),
        actualKinds=dict(cur['kinds']),
    )
