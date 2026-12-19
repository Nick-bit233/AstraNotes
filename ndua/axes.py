"""Continuous spatial evidence for a human or independent judge. Never infers handedness from lane."""

from collections import Counter, defaultdict
from itertools import combinations, groupby
import json
import zlib

import numpy as np

from . import segments, learning


AXES = ('垂直', '1–5', '斜轴 NE', '2–6', '水平', '3–7', '斜轴 SE', '4–8')


def axis(a, b):
    # Lane 1 is 22.5 degrees clockwise of top. Reflection interchanges the two points.
    return AXES[(a + b - 1) % 8]


def measure(events):
    heads = defaultdict(set)
    slides = []
    for e in events:
        if str(e['p']) not in '12345678' or len(str(e['p'])) != 1:
            continue
        if e.get('head', True):
            heads[round(e['t'], 4)].add(int(e['p']))
        if 'move' in e:
            slides.append(e)
    streams = defaultdict(list)
    chords = Counter()
    same = 0
    single = []
    for t, pads in sorted(heads.items()):
        if len(pads) == 2:
            a, b = sorted(pads)
            chords[f'{a}–{b}'] += 1
            same += (a <= 4) == (b <= 4)
            streams['双押'].append((t, axis(a, b)))
        if len(pads) != 1:
            single.clear()
        else:
            if single and t - single[-1][0] > 0.5:
                single.clear()
            single.append((t, next(iter(pads))))
            if len(single) % 2 == 0:
                a, b = single[-2][1], single[-1][1]
                streams['轮答'].append((t, axis(a, b) if a != b else None))
    for x, y in combinations(slides, 2):
        if max(x['move'], y['move']) >= min(x['end'], y['end']) - 0.00002:
            continue
        a, b = int(x['p']), int(y['p'])
        u, v = int(x['tail']), int(y['tail'])
        symmetric = a != b and u != v and axis(a, b) == axis(u, v)
        streams['双轨'].append((max(x['move'], y['move']), axis(a, b) if symmetric else None))
    for x in slides:
        a = int(x['p'])
        for t, pads in heads.items():
            if x['move'] - 0.0001 <= t < x['end'] - 0.0001 and len(pads) == 1:
                b = next(iter(pads))
                streams['伴手'].append((t, axis(a, b) if a != b else None))
    histogram = Counter()
    runs = []
    for family, stream in streams.items():
        stream.sort(key=lambda z: z[0])
        begin = 0
        for k, (t, label) in enumerate(stream):
            if k == 0 or stream[k - 1][1] != label or t - stream[k - 1][0] > 1.6:
                begin = k
            if label and k - begin >= 2:
                if k - begin == 2:
                    runs.append(dict(kind=family, axis=label, start=stream[begin][0], n=2))
                runs[-1].update(n=k - begin + 1, end=t)
        histogram.update(x for _, x in stream if x)
    total = sum(map(len, streams.values()))
    label, count = histogram.most_common(1)[0] if histogram else (None, 0)
    return dict(
        samples=total,
        mapped=sum(histogram.values()),
        axis=label,
        share=round(count / max(1, total), 3),
        histogram=dict(histogram),
        byKind={k: dict(Counter(x or '非镜像' for _, x in s)) for k, s in streams.items()},
        pairs=sum(chords.values()),
        sameSide=same,
        chords=dict(chords),
        longest=max((r['n'] for r in runs), default=0),
        runs=sorted(runs, key=lambda r: -r['n'])[:4],
    )


def calibrate(folder, job):
    plan = job['plan']
    excluded = learning.exclusions(folder, job)
    with segments.database(folder.parent / 'knowledge') as db:
        docs = [
            json.loads(r[0]) for r in db.execute("SELECT meta FROM docs WHERE difficulty='master'")
        ]
        docs = [
            d
            for d in docs
            if str(d['level']) == plan['level']
            and segments.norm(d['title']) not in excluded
            and d.get('bpm')
        ]
        docs.sort(key=lambda d: abs(float(d['bpm']) - plan['bpm']))
        rows = []
        for d in docs[:64]:
            row = db.execute('SELECT data FROM timeline WHERE cid=?', (d['id'],)).fetchone()
            if not row:
                continue
            ev = json.loads(zlib.decompress(row[0]))['events']
            if not ev:
                continue
            # Compare non-overlapping eight-bar excerpts with similar track participation.
            by = defaultdict(list)
            for e in ev:
                by[int((e['beat'] + 0.00001) // 32)].append(e)
            examples = []
            for block in by.values():
                if len(block) < 12:
                    continue
                a = measure(block)
                if a['samples'] >= 8:
                    examples.append(
                        [
                            round(sum('move' in e for e in block) / len(block), 3),
                            a['share'],
                            a['longest'],
                        ]
                    )
            if examples:
                rows.append(examples)
    return rows


def thresholds(rows, density):
    # Split by chart, not by excerpt. Holdout exceedance is a screening rate, not a verdict.
    training, validation = [], []
    for i, chart in enumerate(rows):
        (validation if i % 5 == 0 else training).append(
            min(chart, key=lambda x: abs(x[0] - density))
        )
    if len(training) < 8:
        return dict(n=len(training), share=0.75, run=5, fallback=True)
    share, run = np.percentile(np.array(training)[:, 1:], 90, axis=0)
    sh, rn = max(0.45, round(float(share), 3)), max(3, int(np.ceil(run)))
    return dict(
        n=len(training),
        share=sh,
        run=rn,
        heldOut=len(validation),
        flagged=sum(x[1] > sh and x[2] >= rn for x in validation),
    )


def audit(job, events, sections):
    results = []
    for seg in sections:
        n = job['plan']['segments'].index(seg)
        local = [e for e in events if seg['start'] - 0.00002 <= e['t'] < seg['end'] - 0.00002]
        a = measure(local)
        limits = thresholds(
            job.get('axisPeers', []), sum('move' in e for e in local) / max(len(local), 1)
        )
        a.update(
            section=n + 1,
            limits=limits,
            flag=a['samples'] >= 8
            and a['share'] > limits['share']
            and a['longest'] >= limits['run'],
        )
        a['source'] = job['movements'][n].get('sourceAxis')
        results.append(a)
    repeated = Counter(
        r['axis']
        for r in results
        if r['samples'] >= 8
        and r['longest'] >= 3
        and r['share'] >= 0.45
        and r['axis']
        and not job['movements'][r['section'] - 1].get('derived')
    )
    for r in results:
        if repeated[r['axis']] >= 3 and r['share'] >= 0.45 and r['longest'] >= 3:
            r['flag'] = True
    return dict(sections=results, globalView=measure(events), recurring=dict(repeated))
