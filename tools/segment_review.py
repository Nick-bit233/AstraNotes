"""Check coverage against the local catalog, and compare identical IDs in a prior library."""

import argparse
from bisect import bisect_left, bisect_right
from collections import Counter
import json
from pathlib import Path
import zlib

from ndua import segments, storage, slide_context
from .segment_collect import ROOT

CHECKS = (
    '错位',
    '换手启动星星',
    '连续双押错位拍划',
    '拍划',
    '一笔画',
    '海底谭',
    '交互',
    '交替 HOLD',
    '伪双押',
    '二连扫',
    '双押扫键',
    'FES 星星',
    '332 节奏型',
)


def counts(db, ids):
    return dict(
        db.execute(
            """SELECT tag,count(*) FROM clips
           WHERE cid IN (SELECT value FROM json_each(?))
             AND tag IN (SELECT value FROM json_each(?)) GROUP BY tag""",
            (json.dumps(sorted(ids)), json.dumps(CHECKS)),
        )
    )


def review(root, baseline=None):
    folder = root / 'segments'
    catalog = storage.required(root / 'catalog.json')['sheets']
    report = storage.required(folder / 'parse-report.json')
    old = set()
    result = {}
    if baseline:
        if not baseline.is_file():
            raise ValueError('Missing baseline')
        with segments.database(root, baseline) as db:
            old = {r[0] for r in db.execute('SELECT cid FROM docs')}
            result['baseline'] = dict(sheets=len(old), before=counts(db, old))
    with segments.database(root) as db:
        published = {r[0] for r in db.execute('SELECT cid FROM docs')}
        gaps = set(report['failures'])
        assert old <= published and published == set(report['sources'])
        assert not gaps & published and gaps | published == set(catalog)
        if old:
            result['baseline']['after'] = counts(db, old)
            result['baseline']['defaultOffsets'] = db.execute(
                "SELECT count(*) FROM clips WHERE tag='错位' AND weak=0 AND cid IN "
                "(SELECT value FROM json_each(?))",
                (json.dumps(sorted(old)),),
            ).fetchone()[0]
        coverage = {}
        for cid, s in catalog.items():
            key = s['type'] if s['type'].startswith('utage') else s['difficulty']
            group = coverage.setdefault(key, Counter())
            group['catalog'] += 1
            group['indexed' if cid in published else report['failures'][cid]['reason']] += 1
        result.update(
            coverage=coverage,
            indexed=len(published),
            catalog=len(catalog),
            songs=len({catalog[cid]['song'] for cid in published}),
            sources=Counter(report['sources'].values()),
            gaps=Counter(g['reason'] for g in report['failures'].values()),
        )
        # Review every offset anchor. Compare to the former broad time-window
        # rule on the same events, independent of clip merging or subtag counts.
        total, sample = Counter(), Counter()
        for cid, payload in db.execute('SELECT cid, data FROM timeline'):
            doc = json.loads(zlib.decompress(payload))
            ev = doc['events']
            _, onset, stars, chains = slide_context.annotate(ev)
            expected = {s['i'] for s in stars if s['offset']}
            marked = {
                v[0]
                for v in db.execute(
                    """SELECT e.eid%1000000 FROM clips c JOIN evidence e ON c.pid=e.pid
                   JOIN hits h ON h.pid=c.pid AND h.tag='错位' WHERE c.cid=?""",
                    (cid,),
                )
            }
            if marked != expected:
                raise ValueError('Offset anchor mismatch ' + cid)
            strong = {s['i'] for s in stars if s['insert']}
            assert bool(strong) == bool(doc['located'].get('错位'))
            active = {
                v[0]
                for v in db.execute(
                    """SELECT e.eid%1000000 FROM clips c JOIN evidence e ON c.pid=e.pid
                   JOIN hits h ON h.pid=c.pid AND h.tag='错位' WHERE c.cid=? AND c.weak=0""",
                    (cid,),
                )
            }
            assert active == strong, cid
            row = Counter(heads=len(stars), tagged=len(expected))
            ts = [e['t'] for e in onset]
            for s in stars:
                a, b = s['t'], s['move']
                others = onset[
                    bisect_left(ts, a + slide_context.EPS) : bisect_right(ts, b + slide_context.EPS)
                ]
                broad = any(x['p'] != s['p'] for x in others)
                if broad:
                    row['priorTimingRule'] += 1
                if s['offset']:
                    assert broad
                    row['insert' if s['insert'] else 'weakLaunch'] += 1
                    if s['chain'] is not None:
                        assert s['insert']
                        row['chainWithInsert'] += 1
                    if s['explicit']:
                        assert s['insert']
                        row['explicitWithInsert'] += 1
                elif broad:
                    row['suppressed'] += 1
                    if s['chain'] is not None:
                        row['suppressedChain'] += 1
                    if s['explicit']:
                        row['suppressedExplicit'] += 1
            total.update(row)
            if cid in old:
                sample.update(row)
        result['heads'] = total
        if old:
            result['baseline']['heads'] = sample
        assert total['priorTimingRule'] == total['suppressed'] + total['tagged']
        result['note'] = (
            '按星头核对，全库每一个错位锚点均与分类器相符。接续和本位拍划可重叠。'
            'before/after 按同谱主标签片段计数。数量变化不能直接解释为准确率。'
        )
    return result


if __name__ == '__main__':
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument('--baseline', type=Path)
    args = parser.parse_args()
    result = review(ROOT, args.baseline)
    storage.write(ROOT / 'segments/review.json', result)
    print(json.dumps(result, ensure_ascii=False, indent=2))
