"""Rebuild or query the annotated local AstraNotes library with no paid providers."""

import argparse
from collections import Counter
import json
import zlib

from ndua import segments, storage, slide_shapes
from .segment_collect import ROOT, run as collect, selection
from .segment_parse import run as parse
from .segment_build import build


def assemble(opts):
    """Leave the previous published database intact unless a complete replacement is ready."""
    prepared = 'sources' in storage.read(ROOT / 'segments/parse-report.json', {})
    if prepared and opts.limit is not None:
        raise ValueError('请用 tools.segment_build --limit 配合 --output 另存抽样库')
    if opts.full or prepared:
        from .segment_prepare import prepare

        if opts.limit is not None:
            raise ValueError('--full 和 --limit 不能同时使用')
        prepare(workers=opts.workers, online=opts.online, batch=opts.batch, interval=opts.interval)
        build(workers=opts.workers, full=True)
        return
    count = opts.limit if opts.limit is not None else 1000
    if count < 1:
        raise ValueError('样本数应为正整数')
    folder = ROOT / 'segments'
    size = len(selection())
    if count > size:
        raise ValueError('超出已匹配的紫谱和白谱总数')
    folder.mkdir(exist_ok=True)
    while True:
        texts = len(list((folder / 'texts').glob('*.json')))
        if opts.online and texts < count:
            collect(count, opts.interval, True)
        parse(count, 0)
        report = storage.required(folder / 'parse-report.json')
        missing = count - report['verified']
        if missing <= 0:
            break
        if not opts.online:
            raise ValueError(f'还缺 {missing} 张核验通过的转录。可加 --online 补采')
        before = len(list((folder / 'texts').glob('*.json')))
        collect(min(size, before + missing), opts.interval, True)
        if len(list((folder / 'texts').glob('*.json'))) <= before:
            raise ValueError(
                '无法补足，旧索引保持不变。请检查 parse-report.json 和 unavailable.json'
            )
    build(limit=count, workers=opts.workers)


def audit(root, path=None):
    """Inspect all citations, exact event windows, individual source rows and postings."""
    if not __debug__:
        raise RuntimeError('请在开启断言的标准 Python 模式下审计')
    report = Counter()
    catalog = storage.required(root / 'catalog.json')['sheets']
    with segments.database(root, path) as db:
        stats = segments.value(db, 'stats')
        labels = segments.value(db, 'labels')
        counts = segments.value(db, 'tags')
        tally = Counter()
        missing = set()
        for cid, meta, payload in db.execute(
            'SELECT cid, meta, data FROM docs JOIN timeline USING(cid)'
        ):
            sheet = json.loads(meta)
            doc = json.loads(zlib.decompress(payload))
            ref = catalog[cid]
            assert doc['id'] == sheet['id'] == cid
            assert all(
                sheet[k] == ref[k] for k in ('title', 'artist', 'type', 'difficulty', 'counts')
            )
            assert ref['counts'].get('total')
            assert all(
                (ref['counts'].get(k) or 0) == doc['counts'].get(k)
                for k in ('tap', 'hold', 'slide', 'touch', 'break', 'total')
            )
            if sheet.get('transcription'):
                sources = {
                    'Maichart-Converts': 'https://github.com/Neskol/Maichart-Converts/',
                    'mai-chart-collection': 'https://github.com/MerryMing/mai-chart-collection/',
                }
                assert doc['transcription'] == sheet['transcription']
                assert sheet['player'] is doc['player'] is None
                assert sheet['playerUrl'].startswith(sources[sheet['transcription']])
            else:
                assert sheet['player'] == doc['player'] == ref['player']
            assert sheet['type'] in ('std', 'dx', 'utage')
            ev = doc['events']
            report['sheets'] += 1
            report[sheet['difficulty']] += 1
            report[sheet['type']] += 1
            report['events'] += len(ev)
            expected = {i for i, x in enumerate(ev) if 'move' in x}
            assert all(e['line'] > 0 and e['col'] > 0 and e['cell'] and e['bpm'] > 0 for e in ev)
            for row in db.execute('SELECT * FROM routes WHERE cid=?', (cid,)):
                i = row['idx']
                expected.remove(i)
                assert row['raw'] == ev[i]['notation']
                slide_shapes.route(row['raw'])
                report['paths'] += 1
            assert not expected, cid
            seen = 0
            for row in db.execute('SELECT * FROM clips WHERE cid=?', (cid,)):
                assert row['start'] <= row['core'] <= row['end'] and row['start'] < row['end']
                assert abs(ev[row['focus']]['t'] - row['start']) < 0.00001
                tally.update(json.loads(row['labels']))
                report['records'] += 1
                if row['tag'] != '路径':
                    report['passages'] += 1
                    seen += 1
            if not seen:
                missing.add(cid)
        assert len(missing) == stats.get('withoutMotif', 0)
        assert dict(tally) == counts
        if 'weakLaunchClips' in stats:
            assert (
                db.execute('SELECT count(*) FROM clips WHERE weak=1').fetchone()[0]
                == stats['weakLaunchClips']
            )
            assert not db.execute(
                "SELECT 1 FROM clips WHERE weak=1 AND tag!='错位' LIMIT 1"
            ).fetchone()
        assert db.execute('SELECT count(*) FROM timeline').fetchone()[0] == report['sheets']
        for k, v in report.items():
            assert stats[k] == v, (k, stats[k], v)
        assert db.execute('SELECT count(*) FROM docs').fetchone()[0] == report['sheets']
        assert db.execute('SELECT count(*) FROM routes').fetchone()[0] == report['paths']
        assert db.execute('SELECT count(*) FROM clips').fetchone()[0] == report['records']
        assert db.execute('SELECT count(*) FROM hits').fetchone()[0] == sum(counts.values())
        assert not db.execute(
            '''SELECT 1 FROM clips c WHERE NOT EXISTS (
          SELECT 1 FROM evidence e WHERE e.pid=c.pid AND e.eid%1000000=c.focus) LIMIT 1'''
        ).fetchone()
        assert not db.execute(
            '''SELECT 1 FROM hits h JOIN clips c ON c.pid=h.pid
                                   WHERE instr(c.labels,'"'||h.tag||'"')=0 LIMIT 1'''
        ).fetchone()
        unobserved = [r['name'] for r in labels['labels'] if r['name'] not in counts]
        combo = segments.value(db, 'combos')
        assert set(r['shape'] for r in combo['单形']) == set(slide_shapes.GUIDE)
        return dict(
            stats=stats,
            catalogSheets=len(catalog),
            withoutMotif=sorted(missing),
            tags=counts,
            noEvidence=unobserved,
            combinations={
                k: [{field: r[field] for field in ('shape', 'count', 'charts')} for r in v[:12]]
                for k, v in combo.items()
            },
        )


def main():
    ap = argparse.ArgumentParser(description=__doc__)
    ap.add_argument('action', choices=['build', 'info', 'search', 'study', 'shapes', 'audit'])
    ap.add_argument('--tag', dest='tags', action='append')
    ap.add_argument('--include-weak', dest='includeWeak', action='store_true')
    ap.add_argument('--shape')
    ap.add_argument('--query')
    ap.add_argument('--difficulty')
    ap.add_argument('--type')
    ap.add_argument('--level')
    ap.add_argument('--sort', choices=['relevance', 'random'], default='relevance')
    ap.add_argument('--offset', type=int, default=0)
    ap.add_argument('--seed', type=int)
    ap.add_argument('--focus', type=int)
    ap.add_argument('--clip', type=int)
    ap.add_argument('--at', type=float)
    ap.add_argument('--limit', type=int)
    ap.add_argument('--online', action='store_true')
    ap.add_argument('--full', action='store_true')
    ap.add_argument('--batch', action='store_true')
    ap.add_argument('--interval', type=float, default=0.7)
    ap.add_argument('--workers', type=int, default=2)
    opts = ap.parse_args()
    req = {k: v for k, v in vars(opts).items() if v is not None}
    if opts.action == 'build':
        assemble(opts)
        return
    if opts.action == 'audit':
        result = audit(ROOT)
        file = ROOT / 'segments' / 'audit.json'
        storage.write(file, result)
        print(file, result['stats'], result['noEvidence'])
        return
    if opts.action == 'info':
        result = segments.info(ROOT)
    if opts.action == 'search':
        result = segments.search(ROOT, req, limit=opts.limit or 6)
    if opts.action == 'study':
        if opts.clip is None:
            ap.error('请传入 --clip')
        result = segments.study(ROOT, req)
    if opts.action == 'shapes':
        result = segments.guide(ROOT, req)
    print(json.dumps(result, ensure_ascii=False, indent=2))


if __name__ == '__main__':
    main()
