"""Compile a local SQLite index from cached verified MiaCode timelines."""

import argparse
from collections import Counter, defaultdict
from concurrent.futures import ProcessPoolExecutor
from itertools import groupby, pairwise
import json
from contextlib import closing
from pathlib import Path
import sqlite3
import time
import uuid
import zlib

from ndua import motifs, slide_shapes as shapes, storage
from ndua.patterns import norm, windows
from .segment_collect import ROOT, selection, matches
from .segment_parse import VERSION

LABEL_FILE = Path(__file__).resolve().parents[1] / 'ndua/segment_labels.json'
SCHEMA = """
CREATE TABLE docs(cid TEXT PRIMARY KEY, title TEXT, difficulty TEXT, kind TEXT, level TEXT, words TEXT, meta TEXT);
CREATE TABLE timeline(cid TEXT PRIMARY KEY, data BLOB);
CREATE TABLE clips(pid INTEGER PRIMARY KEY,cid TEXT,start REAL,core REAL,end REAL,tag TEXT,why TEXT,score INTEGER,focus INTEGER,labels TEXT,weak INTEGER NOT NULL DEFAULT 0);
CREATE TABLE hits(pid INTEGER,tag TEXT,PRIMARY KEY(pid,tag)) WITHOUT ROWID;
CREATE TABLE evidence(pid INTEGER,eid INTEGER,PRIMARY KEY(pid,eid)) WITHOUT ROWID;
CREATE TABLE routes(eid INTEGER PRIMARY KEY,cid TEXT,idx INTEGER,raw TEXT,physical TEXT,shape TEXT,bundle TEXT,mode TEXT,pair TEXT,following TEXT);
CREATE TABLE counts(key TEXT PRIMARY KEY, value TEXT);
"""
INDEXES = """
CREATE INDEX hit_tag ON hits(tag,pid);
CREATE INDEX event_matches ON evidence(eid,pid);
CREATE INDEX positions ON clips(cid,start);
CREATE INDEX route_spelling ON routes(raw);
CREATE INDEX route_forms ON routes(shape);
CREATE INDEX route_chart ON routes(cid);
"""


def dump(v):
    return json.dumps(v, ensure_ascii=False, separators=(',', ':'), allow_nan=False)


def compile_sheet(pair):
    s, path = pair
    raw = path.parents[1] / 'texts' / path.name
    doc = storage.required(path)
    original = storage.required(raw)
    if (
        not matches(original, s)
        or doc['version'] != VERSION
        or original['when'] != doc['source_time']
        or doc['id'] != s['id']
        or doc['player'] != s.get('player')
        or doc.get('transcription', 'mai-notes') != s.get('transcription', 'mai-notes')
        or not s['counts'].get('total')
        or any(
            doc['counts'].get(k) != (s['counts'].get(k) or 0)
            for k in ('tap', 'hold', 'slide', 'touch', 'break', 'total')
        )
    ):
        raise ValueError('检测到目录或转录变更，请重新解析 ' + s['id'])
    ev = doc['events']
    cuts = motifs.analyze(ev)
    # Preserve the original grid but use the native route for ambiguous compact chords.
    for x in ev:
        if 'move' not in x:
            continue
        try:
            shapes.route(x['notation'])
        except ValueError:
            x['normalizedOnly'] = True
            x['notation'] = x['path'][0][0] + ''.join(z[1:] for z in x['path'])
            shapes.route(x['notation'])
    # The catalog can read these same verified timelines offline. Store only
    # locator names in metadata so searching never decompresses thousands of charts.
    doc['located'] = windows(ev)
    s = dict(s, locators=list(doc['located']))
    data = zlib.compress(dump(doc).encode(), 2)
    return s, ev, cuts, data


def effective_labels():
    labels = storage.required(LABEL_FILE)
    byid = {r['id']: r for r in labels['labels']}
    # Round-one accepted clarifications which were recorded as responses.
    byid['T008']['parents'] = []
    for name in ('T008', 'T007'):
        other = 'T007' if name == 'T008' else 'T008'
        if other not in byid[name]['related']:
            byid[name]['related'].append(other)
    for k in ['T072', 'T073']:
        byid[k]['parents'] = ['T071']
    return labels


def add_sheet(db, index, s, ev, cuts, data, labels, aliases, stats, examples):
    cid = s['id']
    offset = index * 1000000
    if len(ev) >= 1000000:
        raise ValueError('event limit')
    words = [s['title'], s['artist'], s['designer'], *aliases.get(s['song'], [])]
    db.execute(
        'INSERT INTO docs VALUES (?,?,?,?,?,?,?)',
        (
            cid,
            norm(s['title']),
            s['difficulty'],
            s['type'],
            s['level'],
            '|'.join(map(norm, words)),
            dump(s),
        ),
    )
    db.execute('INSERT INTO timeline VALUES(?,?)', (cid, data))
    stats['events'] += len(ev)
    stats[s['difficulty']] += 1
    stats[s.get('transcription', 'mai-notes')] += 1
    stats[s['type']] += 1
    stats['sheets'] += 1
    routes = []
    slides = [(i, x) for i, x in enumerate(ev) if 'move' in x]
    batches = [list(g) for _, g in groupby(slides, lambda p: p[1]['t'])]

    def example(mode, key, x):
        k = (mode, key)
        if k not in examples:
            examples[k] = [0, set(), cid, x['t'], x['cell']]
        v = examples[k]
        v[0] += 1
        v[1].add(cid)

    for j, batch in enumerate(batches):
        forms = [shapes.tokens(x['notation']) for _, x in batch]
        part = shapes.strip_time(batch[0][1]['cell'])
        pair = following = ''
        if len(batch) > 1:
            op = '分支' if '*' in part else '同押'
            pair = (' * ' if op == '分支' else ' / ').join(forms)
            example(op, pair, batch[0][1])
        successive = False
        if j + 1 < len(batches) and len(batch) == 1 and len(batches[j + 1]) == 1:
            next_note = batches[j + 1][0][1]
            if next_note['beat'] - batch[0][1]['beat'] <= 2.01:
                following = forms[0] + ' → ' + shapes.tokens(next_note['notation'])
                example('接续', following, batch[0][1])
                successive = True
        for (i, x), shape in zip(batch, forms):
            raw = x['notation']
            physical = x['path'][0][0] + ''.join(z[1:] for z in x['path'])
            if x.get('normalizedOnly'):
                stats['normalizedOnly'] += 1
            modes = []
            if ' ' in shape:
                example('连接', shape, x)
                modes.append('连接')
            if x.get('shared'):
                modes.append('分支')
            if len({z['p'] for _, z in batch}) > 1:
                modes.append('同押')
            if successive:
                modes.append('接续')
            for token in set(shape.split()):
                example('单形', token, x)
            routes.append(
                (
                    offset + i,
                    cid,
                    i,
                    raw,
                    physical,
                    ' ' + shape + ' ',
                    part,
                    ' '.join(modes),
                    pair,
                    following,
                )
            )
    stats['paths'] += len(routes)
    db.executemany('INSERT INTO routes VALUES(?,?,?,?,?,?,?,?,?,?)', routes)
    # A bare path is also searchable even when it has no motif.
    clips = []
    links = []
    refs = []

    def record(tag, attrs, ids, t, core, end, why, score, weak=False):
        tags = set(attrs)
        if tag != '路径':
            tags.add(tag)
        for name in tuple(tags):
            tags.update(labels[name])
        if not ids or not 0 <= t <= core <= end:
            raise ValueError('invalid span ' + cid + ' ' + tag)
        pid = stats['records'] + 1
        stats['records'] = pid
        clips.append(
            (pid, cid, t, core, end, tag, why, score, min(ids), dump(sorted(tags)), int(weak))
        )
        links.extend((pid, key) for key in tags)
        refs.extend((pid, offset + n) for n in sorted(ids))

    traits = defaultdict(set)
    for x in cuts:
        if x['tag'] == '路径':
            traits[min(x['ids'])].update(x['attrs'])
            continue
        record(
            x['tag'],
            x['attrs'],
            x['ids'],
            x['start'],
            x['core'],
            x['end'],
            x['why'],
            x['score'],
            x.get('weak', False),
        )
    stats['passages'] += len(clips)
    if not clips:
        stats['withoutMotif'] += 1
    for i, x in slides:
        attrs = traits[i]
        if x.get('br'):
            attrs.add('含绝赞')
        if x.get('ex'):
            attrs.add('含 EX')
        record(
            '路径',
            attrs,
            [i],
            x['t'],
            x['t'],
            x['end'],
            x['notation'] + ' · ' + str(len(x['path'])) + ' 段轨迹',
            50 + min(15, 4 * len(x['path'])),
        )
    db.executemany('INSERT INTO clips VALUES (?,?,?,?,?,?,?,?,?,?,?)', clips)
    db.executemany('INSERT INTO hits VALUES (?,?)', links)
    db.executemany('INSERT INTO evidence VALUES (?,?)', refs)


def build(root=ROOT, limit=1000, workers=1, output=None, *, full=False):
    folder = root / 'segments'
    dest = output or folder / 'library.sqlite3'
    if not full and output is None and (folder / 'parse-report.json').is_file():
        if 'sources' in storage.required(folder / 'parse-report.json'):
            raise ValueError('全量库已就绪，请使用 --full 重建；抽样请另指定 --output')
    labels = effective_labels()
    mapping = {r['id']: r['name'] for r in labels['labels']}
    parents = {r['name']: [mapping[k] for k in r['parents']] for r in labels['labels']}
    for k in parents:
        for key in parents[k]:
            parents[k].extend(v for v in parents[key] if v not in parents[k])
    if full:
        from .segment_prepare import inputs as prepared

        inputs = list(prepared(root))
        if not inputs:
            raise ValueError('没有可用的已核验转录')
        if dest.exists():
            with closing(
                sqlite3.connect(dest.resolve().as_uri() + '?mode=ro', uri=True)
            ) as published:
                lost = {r[0] for r in published.execute('SELECT cid FROM docs')} - {
                    s['id'] for s, _ in inputs
                }
            if lost:
                raise ValueError(
                    f'新库将丢失 {len(lost)} 张已有谱，未发布。请检查来源或指定独立输出。'
                )
    else:
        pool = selection(root)
        inputs = [(s, folder / 'parsed' / (s['id'] + '.json')) for s in pool]
        inputs = [pair for pair in inputs if pair[1].is_file()][:limit]
        if not inputs or len(inputs) < limit:
            raise ValueError(f'只有 {len(inputs)} 张已解析，请先补足或指定 --limit')
    aliases = storage.required(root / 'catalog.json')['aliases']
    pending = dest.with_name(dest.name + '.' + uuid.uuid4().hex + '.building')
    db = sqlite3.connect(pending)
    stats = Counter()
    examples = {}
    start = time.monotonic()
    executor = ProcessPoolExecutor(workers) if workers > 1 else None
    try:
        db.executescript(SCHEMA)
        db.execute('PRAGMA synchronous=OFF')
        db.execute('PRAGMA temp_store=MEMORY')
        db.execute('PRAGMA cache_size=-65536')
        size = max(16, workers * 8)
        for i in range(0, len(inputs), size):
            batch = inputs[i : i + size]
            stream = executor.map(compile_sheet, batch) if executor else map(compile_sheet, batch)
            with db:
                for j, (s, events, hits, data) in enumerate(stream, i):
                    add_sheet(db, j, s, events, hits, data, parents, aliases, stats, examples)
            if i % 96 == 0:
                print(
                    'indexed',
                    stats['sheets'],
                    stats['passages'],
                    round(time.monotonic() - start, 2),
                    flush=True,
                )
        db.executescript(INDEXES)
        combos = defaultdict(list)
        for (mode, key), (n, ids, cid, t, cell) in sorted(
            examples.items(), key=lambda kv: -kv[1][0]
        ):
            combos[mode].append(dict(shape=key, count=n, charts=len(ids), id=cid, at=t, cell=cell))
        stats['weakLaunchClips'] = db.execute('SELECT count(*) FROM clips WHERE weak=1').fetchone()[
            0
        ]
        tags = {r[0]: r[1] for r in db.execute('SELECT tag,count(*) FROM hits GROUP BY tag')}
        with db:
            for key, value in dict(stats=stats, labels=labels, tags=tags, combos=combos).items():
                db.execute('INSERT INTO counts VALUES (?,?)', (key, dump(value)))
        print(dict(stats), len(tags), 'tags', round(time.monotonic() - start, 2), 's', flush=True)
    finally:
        db.close()
        if executor:
            executor.shutdown()
    if full:
        from .segment_library import audit

        result = audit(root, pending)
        if result['stats']['sheets'] != len(inputs):
            raise ValueError('审计数量不符，未发布')
    pending.replace(dest)
    if full:
        storage.write(
            dest.with_name('audit.json' if output is None else dest.name + '.audit.json'), result
        )


if __name__ == '__main__':
    ap = argparse.ArgumentParser()
    ap.add_argument('--limit', type=int)
    ap.add_argument('--workers', type=int, default=1)
    ap.add_argument('--output', type=Path)
    ap.add_argument(
        '--full', action='store_true', help='Index every verified entry from segment_prepare'
    )
    args = ap.parse_args()
    if args.full and args.limit is not None:
        ap.error('--full 与 --limit 不能同时使用')
    full = args.full or (
        args.limit is None and 'sources' in storage.read(ROOT / 'segments/parse-report.json', {})
    )
    build(limit=args.limit or 1000, workers=args.workers, output=args.output, full=full)
