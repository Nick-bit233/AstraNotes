"""Evaluate the frozen V10 rule on the held-out set and write a transparent calibration table."""

from .v10_official import *
from ndua import hand_review as hr, hand_motion as hm
import numpy as np, csv

DEST = ROOT / 'exports/V10-Full'


def evaluate():
    rows = required(OUT / 'results.json')
    profile = hr.profile()
    validation = []
    for r in rows:
        if not r.get('isExecutable') or r['split'] != 'control':
            continue
        p = json.loads(zlib.decompress((OUT / (r['id'] + '.z')).read_bytes()))
        b = r['bpm']
        review = hr.classify(
            p,
            hm.extract(p),
            r['level'],
            [dict(start=0, end=9999, barSeconds=240 / b, fromBar=1, toBar=4096, bpm=b)],
        )
        validation.append(
            dict(
                id=r['id'],
                priority=sum(x['priority'] for x in review['issues']),
                **review['totals']
            )
        )
    metrics = {u['id']: u for u in validation}
    assert len(metrics) + profile['sheets']['all-all'] == sum(
        bool(x.get('isExecutable')) for x in rows
    )
    q = np.array([r['priority'] for r in validation])
    summary = dict(
        official=len(rows),
        fit=profile['sheets']['all-all'],
        heldout=len(q),
        flagged=int((q > 0).sum()),
        median=float(np.median(q)),
        mean=round(float(np.mean(q)), 2),
        unparsed=sum(bool(r.get('error')) for r in rows),
        partial=sum(r.get('isExecutable') is False for r in rows),
    )
    DEST.mkdir(exist_ok=True, parents=True)
    write(DEST / 'calibration.json', dict(**summary, profile=profile, controls=validation))
    with (DEST / '官谱样本.csv').open('w', encoding='utf-8-sig', newline='') as f:
        w = csv.writer(f)
        w.writerow(
            [
                '官谱',
                '等级',
                'BPM',
                '谱师',
                '官方索引编号',
                '分层',
                '样本用途',
                '求解',
                '重点复查数（仅留出集）',
            ]
        )
        for r in sorted(rows, key=lambda r: (r['stratum'], r['title'])):
            u = metrics.get(r['id'])
            w.writerow(
                [
                    r['title'],
                    r['level'],
                    r['bpm'],
                    r['designer'],
                    r['id'],
                    r['stratum'],
                    '校准' if r['split'] == 'fit' else '留出',
                    '通过' if r.get('isExecutable') else '失败' if r.get('error') else '未全解',
                    u['priority'] if u else '',
                ]
            )
    with (DEST / '官谱分位.csv').open('w', encoding='utf-8-sig', newline='') as f:
        w = csv.writer(f)
        w.writerow(['等级与速度组', '指标', '观测数', 'P50', 'P90', 'P95', 'P99', '应用'])
        for group, facts in sorted(profile['quantiles'].items()):
            for metric, u in sorted(facts.items()):
                w.writerow(
                    [
                        group,
                        metric,
                        u['n'],
                        *u['q'],
                        '本组' if u['n'] >= 120 or group == 'all-all' else '回退至上层',
                    ]
                )
    print(summary, Counter(q), flush=True)


if __name__ == '__main__':
    evaluate()
