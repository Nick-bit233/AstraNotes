"""Contrastive retrieval of a chart prototype, without any choices, names or tag scores."""

from collections import Counter
from itertools import groupby
import math
import re
import numpy as np

WEIGHTS = ((0.40, 0.35, 0.25), (0.60, 0.40, 0.0), (0.60, 0.0, 0.40))
TRANSFORMS = [(d, turn) for d in (1, -1) for turn in range(8)]


def transform(pad, d, k):
    # Ring numbering starts at 1. Preserve the physical ring of a touch note.
    if pad.startswith('C') or not pad[-1:].isdigit():
        return pad
    return pad[:-1] + str((d * (int(pad[-1]) - 1) + k) % 8 + 1)


def location(events, d, k):
    places = []
    for e in events:
        places.append(('start', transform(e['p'], d, k)))
        if 'path' in e:
            places.append(('end', transform(e['tail'], d, k)))
    return Counter(places)


def descriptor(events):
    """Simultaneity, shape and state at each attack, separate from the rhythmic grid."""
    out = []
    groups = [
        list(g)
        for _, g in groupby(
            sorted(events, key=lambda x: x['beat']), key=lambda x: round(x['beat'], 4)
        )
    ]
    for i, g in enumerate(groups):
        t = g[0]['t']
        b = g[0]['beat']
        shape = Counter()
        rhythm = Counter()
        rhythm['phase', round(b % 1 * 12) % 12] += 1
        if i + 1 < len(groups):
            rhythm['gap', round((groups[i + 1][0]['beat'] - b) * 12)] += 1
        for e in g:
            shape[e['k']] += 2
            if e.get('br'):
                shape['accent'] += 1
            if 'path' in e:
                shape[
                    'route',
                    tuple(
                        re.sub('[0-9]', '', p).translate(
                            str.maketrans({'<': '>', 'q': 'p', 'z': 's'})
                        )
                        for p in e['path']
                    ),
                ] += 2
                rhythm['wait', round((e['move'] - e['t']) * e['bpm'] / 60 * 12)] += 1
            if 'end' in e:
                rhythm[
                    'sustain', round((e['end'] - e.get('move', e['t'])) * e['bpm'] / 60 * 12)
                ] += 1
        for e in events:
            if e['t'] >= t - 0.00002 or e.get('end', 0) <= t + 0.00002:
                continue
            if 'move' not in e:
                shape['held'] += 1
            else:
                shape[
                    (
                        'waiting'
                        if e['move'] > t + 0.00002
                        else 'launch' if abs(e['move'] - t) < 0.00002 else 'moving'
                    )
                ] += 1
        out.append((math.floor((b + 0.00001) / 4), shape, rhythm, g))
    return out


def matrix(left, right):
    """Pairwise multiset Dice coefficients over one feature channel."""
    coords = {}

    def expand(items):
        keys = []
        for row in items:
            keys.append(
                [
                    coords.setdefault((key, i), len(coords))
                    for key, n in row.items()
                    for i in range(n)
                ]
            )
        return keys

    a = expand(left)
    b = expand(right)

    def array(keys):
        result = np.zeros((len(keys), len(coords)), dtype=np.float32)
        for i, cols in enumerate(keys):
            result[i, cols] = 1
        return result

    x, y = array(a), array(b)
    return 2 * np.einsum('ik,jk->ij', x, y) / np.maximum(1, x.sum(axis=1)[:, None] + y.sum(axis=1))


def align(scores):
    """Maximum ordered one-to-one similarity. Unmatched events lower the denominator-normalized score."""
    n, m = scores.shape[-2:]
    current = np.zeros(scores.shape[:-2] + (m + 1,), dtype=np.float32)
    for i in range(n):
        current[..., 1:] = np.maximum.accumulate(
            np.maximum(current[..., 1:], current[..., :-1] + scores[..., i, :]), axis=-1
        )
    return 2 * current[..., -1] / max(1, n + m)


def compare(left, right, bars):
    if not left or not right:
        return np.zeros((bars + 1, len(WEIGHTS)))
    shape = matrix([x[1] for x in left], [x[1] for x in right])
    rhythm = matrix([x[2] for x in left], [x[2] for x in right])
    dest = [location(x[3], 1, 0) for x in right]
    spatial = np.stack([matrix([location(x[3], d, k) for x in left], dest) for d, k in TRANSFORMS])
    scores = np.stack([w * shape + v * spatial + u * rhythm for w, v, u in WEIGHTS])
    blocks = []
    for drop in [-1, *range(bars)]:
        x = [i for i, g in enumerate(left) if g[0] != drop]
        y = [i for i, g in enumerate(right) if g[0] != drop]
        blocks.append(align(scores[:, :, x, :][:, :, :, y]).max(axis=1))
    return np.array(blocks)


def rank(events, pool, selected, bars):
    draft = descriptor(events)
    values = {k: compare(draft, descriptor(doc['events']), bars) for k, doc in pool.items()}
    focal = values[selected]
    ranked = sorted(values, key=lambda k: -values[k][0, 0])
    rivals = [v for k, v in values.items() if k != selected]
    if not rivals:
        return dict(
            score=round(100 * float(focal[0, 0]), 2),
            rank=1,
            total=1,
            margin=None,
            support=None,
            trials=0,
        )
    delta = focal - np.max(rivals, axis=0)
    return dict(
        score=round(100 * float(focal[0, 0]), 2),
        rank=1 + sum(int(v[0, 0] > focal[0, 0] + 1e-6) for v in rivals),
        total=len(values),
        top=ranked[0],
        margin=round(100 * float(delta[0, 0]), 2),
        support=int((delta > 0.000001).sum()),
        trials=int(delta.size),
        fullScores={k: round(100 * float(values[k][0, 0]), 2) for k in ranked},
        supportByWeight=[int(x) for x in (delta > 0.000001).sum(axis=0)],
    )
