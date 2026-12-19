"""MaiPlay trajectory features. Same extraction for calibration and real games.
Positions are in outer button radii. Times are seconds relative to the plan.
"""

from collections import Counter
from itertools import groupby, pairwise
import math
import numpy as np
from . import hands


def band(level):
    s = str(level).strip()
    try:
        n = float(s.rstrip('+'))
    except ValueError:
        return 'all'
    return (
        '11-'
        if n < 12
        else (
            '12'
            if n < 13
            else str(min(14, int(n))) + ('+' if s.endswith('+') or n % 1 >= 0.6 or n >= 15 else '')
        )
    )


def tempo(b):
    return 'slow' if b < 155 else 'mid' if b < 185 else 'fast'


def geometry(plan):
    tr = [np.asarray(plan['tracks'].get(h, []), float) for h in 'LR']
    r = plan['buttonRadius']

    def at(i, t):
        a = tr[i]
        return np.stack([np.interp(t, a[:, 0], a[:, u]) / r for u in (1, 2)], axis=-1)

    crosses = []
    if all(len(a) > 1 for a in tr):
        times = np.union1d(tr[0][:, 0], tr[1][:, 0])
        times = times[times >= max(a[0, 0] for a in tr)]
        dx = (at(0, times) - at(1, times))[:, 0]
        for i in np.flatnonzero((dx[1:] > 0) | (dx[:-1] > 0)):
            a, b = times[i], times[i + 1]
            x, y = dx[i], dx[i + 1]
            if min(x, y) <= 0:
                mid = a + (b - a) * (-x) / (y - x)
                if x <= 0:
                    a = mid
                else:
                    b = mid
            if crosses and a <= crosses[-1][1] + 1e-8:
                crosses[-1][1] = b
                crosses[-1][2] = max(crosses[-1][2], x, y)
            else:
                crosses.append([a, b, max(x, y)])
    return at, crosses


def key(n):
    return n['pad'] if n['kind'] == 'tap' else n['kind'] + str(n['pad'])


def motion(plan):
    at, crosses = geometry(plan)
    notes = plan['notes']
    chord = Counter(round(n['time'], 5) for n in notes if n['kind'] not in ('slide', 'wifi'))
    trips = []
    for i, h in enumerate('LR'):
        seq = sorted(
            [
                (s['start'], s['end'], n['id'], s['technique'], n)
                for n in notes
                for s in n['strokes']
                if s['hand'] == h
            ],
            key=lambda p: p[:3],
        )
        if not seq or not plan['tracks'].get(h):
            continue
        coords = at(i, [t for s in seq for t in s[:2]])
        prev = None
        # If several demands use one stroke, the latest release owns the next move.
        owner = 0
        for j in range(1, len(seq)):
            t, u, _, kind, n = seq[owner]
            v, w, _, nextkind, m = seq[j]
            a, b = coords[owner * 2 + 1], coords[j * 2]
            if w >= u:
                owner = j
            gap = v - u
            if gap <= 0.0001:
                continue
            dx, dy = map(float, b - a)
            dist = math.hypot(dx, dy)
            speed = dist / gap
            sweep = kind == nextkind == 'Rotation' and dist < 1.04
            if sweep:
                family = 'sweep'
            elif any(x['kind'] in ('slide', 'wifi') for x in (n, m)):
                family = 'slide'
            elif any('hold' in x['kind'] for x in (n, m)):
                family = 'hold'
            elif any(chord[round(x['time'], 5)] > 1 for x in (n, m)):
                family = 'chord'
            else:
                family = 'tap'
            turn = 0.0
            if prev and abs(t - prev[0]) < 0.0001 and dist > 0.2 and prev[3] > 0.2:
                cosine = (dx * prev[1] + dy * prev[2]) / (dist * prev[3])
                # Short reverse motions at the middle of a burst, including sweep exits.
                turn = min(speed, prev[4]) * max(0.0, -cosine) * min(1.0, 0.06 / max(0.001, u - t))
            prev = (v, dx, dy, dist, speed)
            if dist < 0.12:
                continue
            trips.append(
                dict(
                    t=v,
                    start=u,
                    hand=h,
                    src=key(n),
                    dst=key(m),
                    gap=round(gap * 1000, 1),
                    family=family,
                    distance=round(dist, 3),
                    speed=round(speed, 3),
                    turn=round(turn, 3),
                    reach=round(speed * min(1.6, dist), 3),
                )
            )
    trips.sort(key=lambda r: r['t'])
    switches = []
    for a, b, d in crosses:
        if b <= a:
            continue
        switches.append(
            dict(
                t=float(a),
                end=float(b),
                duration=round(float(b - a) * 1000, 1),
                depth=round(float(d), 3),
                load=round(float(b - a) * float(d), 5),
            )
        )
    return trips, switches


def simple_runs(plan):
    # Keep runs of single outer taps and two-button chords separate. Interior
    # slide/hold occupancy precludes the free two-hand counterfactual.
    notes = sorted(plan['notes'], key=lambda n: n['time'])
    prev = -100.0
    carry = -100.0
    seq = []
    for t, ns in groupby(notes, key=lambda n: round(n['time'], 5)):
        ns = list(ns)
        valid = (
            len(ns) in (1, 2)
            and carry < t - 0.0001
            and all(n['kind'] == 'tap' and str(n['pad']) in tuple('12345678') for n in ns)
        )
        if seq and (not valid or len(ns) != len(seq[-1]) or t - prev > 0.135):
            if len(seq) >= (5 if len(seq[0]) == 1 else 3):
                yield seq
            seq = []
        if valid:
            seq.append(ns)
        carry = max(carry, max(n['endTime'] for n in ns))
        prev = t
    if seq and len(seq) >= (5 if len(seq[0]) == 1 else 3):
        yield seq


def entry(plan, seq, at=None):
    # Nominal fixed alternation. Independent of which solution MaiPlay picked.
    t = seq[0][0]['time']
    pads = [str(c[0]['pad']) for c in seq]
    xy = [hands.xy(p) for p in pads]
    count = len(seq) - 1
    sweep = (
        sum(min((int(a) - int(b)) % 8, (int(b) - int(a)) % 8) == 1 for a, b in pairwise(pads))
        >= count * 0.8
    )
    if sweep:
        return None
    if at is None:
        at = geometry_at(plan)
    variants = []
    for start in range(2):
        inv = [
            max(0.0, (xy[i - 1][0] - xy[i][0]) * (1 if (i - 1 + start) % 2 == 0 else -1))
            for i in range(1, len(seq))
        ]
        h = 'LR'[start]
        last = at[h]
        ix = int(np.searchsorted(last[0], t - 0.0001)) - 1
        incoming = 0.0
        lead = None
        if ix >= 0:
            s, n = last[1][ix]
            dt = t - s['end']
            pos = last[2][ix]
            lead = key(n)
            incoming = math.dist(pos, xy[0]) / max(0.025, dt)
        variants.append(
            dict(
                hand=h,
                prior=lead,
                entry=round(incoming, 2),
                reversed=sum(x > 0.001 for x in inv),
                conflict=round(sum(inv) / count, 3),
            )
        )
    good, bad = sorted(variants, key=lambda x: (x['conflict'], x['entry']))
    return dict(
        t=t,
        pads=''.join(pads),
        preferred=good,
        other=bad,
        contrast=round(bad['conflict'] - good['conflict'], 3),
        ambiguous=good['entry'] > bad['entry'] + 1.0 or (good['hand'] == 'L') != (int(pads[0]) > 4),
    )


def geometry_at(plan):
    # Last contact before a phrase, with its real release position.
    at, _ = geometry(plan)
    out = {}
    for i, h in enumerate('LR'):
        rows = sorted(
            [(s, n) for n in plan['notes'] for s in n['strokes'] if s['hand'] == h],
            key=lambda p: p[1]['time'],
        )
        out[h] = (
            [n['time'] for s, n in rows],
            rows,
            at(i, [s['end'] for s, n in rows]) if rows else [],
        )
    return out


def pairs(seq):
    # Dynamic programming over both assignments of every simultaneous hit.
    # Minimise worst span, then count unavoidable crossings. Also force no crossing.
    def solve(avoid):
        dp = [(0.0, 0, None)]
        for chord in seq:
            nexts = []
            xy = [hands.xy(n['pad']) for n in chord]
            for pts in (xy, xy[::-1]):
                cross = int(pts[0][0] > pts[1][0] + 0.001)
                if avoid and cross:
                    continue
                nexts.append(
                    min(
                        (
                            max(d, max(math.dist(x, y) for x, y in zip(pp, pts)) if pp else 0.0),
                            c + cross,
                            pts,
                        )
                        for d, c, pp in dp
                    )
                )
            dp = nexts
        return min(dp)

    d, x, _ = solve(False)
    u, _, _ = solve(True)
    return dict(
        t=seq[0][0]['time'],
        end=seq[-1][0]['time'],
        keys=' '.join(''.join(str(n['pad']) for n in c) for c in seq),
        step=round(d, 3),
        noCross=round(u, 3),
        forced=x,
        detour=round(u - d, 3),
        n=len(seq),
    )


def extract(plan):
    flights, cross = motion(plan)
    starts = []
    chords = []
    cache = None
    for run in simple_runs(plan):
        if len(run[0]) == 2:
            chords.append(pairs(run))
        else:
            if cache is None:
                cache = geometry_at(plan)
            choice = entry(plan, run, cache)
            if choice:
                starts.append(choice)
    return dict(flights=flights, cross=cross, starts=starts, chords=chords)
