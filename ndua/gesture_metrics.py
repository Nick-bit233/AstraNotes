"""Movement relations measured from native markers and the archived transcription index."""

from collections import defaultdict
import math

import numpy as np

EPS = 0.00002

FIELDS = (
    'tracks',
    'chain',
    'fork',
    'wifi',
    'special',
    'pair',
    'stagger',
    'moving',
    'lock',
    'wait',
    'launch',
    'relational',
    'involved',
    'fast',
    'long',
    'curved',
)


def features(events):
    """Trace-centric observations. Association is measurable, exact handedness is not inferred."""
    slides = [s for s in events if 'move' in s]
    heads = [e for e in events if e.get('head', True)]
    starts = np.asarray(sorted({round(x['t'], 5) for x in heads}))
    held = [x for x in heads if x['k'] in ('hold', 'touch_hold')]

    def inside(a, b):
        k = starts.searchsorted(a + EPS, side='right')
        return k < len(starts) and starts[k] < b - EPS

    out = []
    for s in slides:
        a, b, c = s['t'], s['move'], s['end']
        chain = len(s['path']) > 1
        fork = any(x is not s and abs(x['t'] - a) < EPS and x['p'] == s['p'] for x in slides)
        wifi = s['k'] == 'wifi'
        pair = any(x is not s and abs(x['t'] - a) < EPS and x['p'] != s['p'] for x in slides)
        stagger = any(
            abs(x['t'] - a) > EPS and max(b, x['move']) < min(c, x['end']) - EPS for x in slides
        )
        moving = inside(b, c)
        lock = any(max(b, x['t']) < min(c, x['end']) - EPS for x in held)
        launch = inside(b - 2 * EPS, b + 2 * EPS)
        wait = inside(a, b)
        duration = (c - b) * s['bpm'] / 60
        special = chain or fork or wifi
        relation = special or pair or stagger or moving or lock
        out.append(
            dict(
                beat=s['beat'],
                t=a,
                start=b,
                end=c,
                p=s['p'],
                tail=s['tail'],
                path=s['path'],
                duration=duration,
                tracks=1,
                chain=chain,
                fork=fork,
                wifi=wifi,
                special=special,
                pair=pair,
                stagger=stagger,
                moving=moving,
                lock=lock,
                wait=wait,
                launch=launch,
                relational=relation,
                involved=relation or launch or wait,
                fast=duration <= 0.5 + EPS,
                long=duration >= 1.5 - EPS,
                curved=any('-' not in q for q in s['path']),
            )
        )
    return out


def counts(traces):
    return {k: sum(int(t[k]) for t in traces) for k in FIELDS}


def coverage(events, tracks=None):
    """Four 4/4 bars on the transcription grid. No timing or shape comparison to a source."""
    tracks = features(events) if tracks is None else tracks
    bins = defaultdict(list)
    for row in tracks:
        bins[math.floor((row['beat'] + EPS) / 16)].append(row)
    active = sorted({math.floor((e['beat'] + EPS) / 16) for e in events})
    result = []
    for k in active:
        group = bins[k]
        heads = {round(s['t'], 5) for s in group}
        n = len(heads)
        rel = len({round(s['t'], 5) for s in group if s['relational']})
        inv = len({round(s['t'], 5) for s in group if s['involved']})
        # Sum the union of movement intervals, counting simultaneous arms only once.
        travel = 0
        end = -math.inf
        for s in sorted(group, key=lambda x: x['start']):
            if s['end'] > s['start']:
                travel += (
                    max(0, s['end'] - max(end, s['start']))
                    * s['duration']
                    / (s['end'] - s['start'])
                )
                end = max(end, s['end'])
        mixed = (n >= 2 and rel >= 1) or (n >= 3 and inv >= 2)
        lead = mixed and n >= 3 and inv >= 2 and travel >= 4 - EPS
        result.append(
            dict(
                bar=4 * k + 1,
                heads=n,
                rich=rel,
                paired=inv,
                travel=round(travel, 2),
                mixed=bool(mixed),
                lead=bool(lead),
            )
        )
    return result
