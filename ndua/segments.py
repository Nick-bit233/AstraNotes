"""Bounded, read-only local segment retrieval shared by AstraNotes UI, author and CLI."""

from contextlib import contextmanager
from collections import Counter
import json
import random
import re
import secrets
import sqlite3
import zlib

from . import patterns, positions, slide_shapes as shapes
from .patterns import norm

SCOPE = '自动识别候选 · 分数仅用于检索排序 · 使用转录谱自身的拍位，未校准录音'
MISSING = '本机未安装片段库。请先运行 python -B -m tools.segment_build'


def available(root):
    return (root / 'segments/library.sqlite3').is_file()


@contextmanager
def database(root, path=None):
    if path is None and not available(root):
        raise ValueError(MISSING)
    db = None
    try:
        db = sqlite3.connect(
            (path or root / 'segments/library.sqlite3').resolve().as_uri() + '?mode=ro', uri=True
        )
        db.row_factory = sqlite3.Row
        yield db
    except sqlite3.Error as e:
        raise ValueError('读取片段库失败，请检查索引版本') from e
    finally:
        if db:
            db.close()


def value(db, key):
    return json.loads(db.execute('SELECT value FROM counts WHERE key=?', (key,)).fetchone()[0])


def has_weak(db):
    # Previously published indexes did not distinguish launch-only evidence.
    return any(col[1] == 'weak' for col in db.execute('PRAGMA table_info(clips)'))


def vocabulary(db):
    table = value(db, 'labels')
    names = {r['id']: r['name'] for r in table['labels']}
    aliases = {}
    for r in table['labels']:
        for x in [r['name'], r['id'], *re.split('[、,，]', r['alias'])]:
            if x:
                aliases[norm(x)] = r['name']
    for m in table['mergeLookup']:
        aliases[norm(m['oldName'])] = names[m['lookup']]
    return aliases


def resolve(db, req):
    names = vocabulary(db)
    tags = req.get('tags') or ([req['tag']] if req.get('tag') else [])
    if isinstance(tags, str):
        tags = re.split('[、,，]', tags)
    if not isinstance(tags, list) or len(tags) > 4:
        raise ValueError('片段支持同时查询最多 4 个标签')
    out = []
    for t in tags:
        if not norm(t):
            continue
        name = names.get(norm(t))
        if not name:
            raise ValueError('分类表中没有该标签：' + str(t)[:50])
        if name not in out:
            out.append(name)
    return out


def info(root, compact=False):
    with database(root) as db:
        data = value(db, 'labels')
        counts = value(db, 'tags')
        labels = [
            dict(
                tag=x['name'],
                kind=x['kind'],
                group=x['group'],
                alias=x['alias'],
                note=x.get('note', ''),
                n=counts.get(x['name'], 0),
            )
            for x in data['labels']
        ]
        stats = value(db, 'stats')
        for item in labels:
            if item['tag'] == '错位':
                item['n'] -= stats.get('weakLaunchClips', 0)
        if compact:
            return dict(
                stats=stats, available=[x['tag'] for x in labels if x['n']], shapes=list(shapes.GUIDE)
            )
        return dict(stats=stats, labels=labels, scope=SCOPE, revision=data['rev'])


def guide(root, req, exclude=()):
    """No example text or IDs exposed by the statistics endpoint."""
    with database(root) as db:
        combos = value(db, 'combos')
        key = str(req.get('shape') or '').strip()
        key = shapes.ALIASES.get(key, key)
        if key and key not in shapes.GUIDE:
            raise ValueError('图鉴可指定单个形状符号')
        counts = {v['shape']: v for v in combos['单形']}
        items = []
        for token, (name, example, tip) in shapes.GUIDE.items():
            if key and token != key:
                continue
            count = counts.get(token, {})
            items.append(
                dict(
                    token=token,
                    name=name,
                    example=example,
                    n=count.get('count', 0),
                    charts=count.get('charts', 0),
                    tip=tip,
                )
            )
        out = {}
        for mode, rows in combos.items():
            if mode == '单形':
                continue
            out[mode] = [
                dict(shape=r['shape'], count=r['count'], charts=r['charts'])
                for r in rows
                if not key or key in r['shape'].split()
            ][:5]
        return dict(
            shapes=items,
            common=out,
            syntax=shapes.FORMATS,
            reference=shapes.REFERENCE,
            scope='本地样本计数，每种符号按含该符号的路径条数计。接续统计相邻两拍内的独立单轨起星，不推断手法。',
        )


def path_filter(shape, params, whole=False):
    mode, val = shape
    if mode in ('pair', 'next'):
        params['shape'] = val
        return ('r.pair=:shape' if mode == 'pair' else 'r.following=:shape'), '0'
    if mode == 'mode':
        params['shape'] = val
        return 'instr(r.mode,:shape)>0', '0'
    if mode == 'bundle':
        params['shape'] = val
        return 'instr(r.bundle,:shape)>0', '(r.bundle=:shape)*12'
    if mode == 'raw':
        params['shape'] = val
        if whole:
            return '(r.raw=:shape OR r.physical=:shape)', '(r.raw=:shape)*15'
        return (
            '(instr(r.raw,:shape)>0 OR instr(r.physical,:shape)>0)',
            '(r.raw=:shape)*15+(r.physical=:shape)*3',
        )
    params['shape'] = ' ' + val + ' '
    if whole:
        return 'r.shape=:shape', '12'
    return 'instr(r.shape,:shape)>0', '(r.shape=:shape)*12'


def search(root, req, exclude=(), limit=12):
    with database(root) as db:
        tags = resolve(db, req)
        shape = shapes.query(req.get('shape'))
        order = req.get('sort', 'relevance')
        if order not in ('relevance', 'random'):
            raise ValueError('排序应为 relevance 或 random')
        seed = (
            int(req['seed']) % 2147483647
            if req.get('seed') is not None
            else secrets.randbelow(2147483647)
        )
        offset = max(0, int(req.get('offset') or 0))
        params = dict(seed=seed, limit=min(max(1, int(limit)), 40), offset=offset)
        cond = []
        joins = []
        strict = has_weak(db) and req.get('includeWeak') is not True
        if strict:
            cond.append('c.weak=0')
        score = 'c.score'
        if tags:
            # Prefer the narrowest label, then require one common source event for all joins.
            counts = value(db, 'tags')
            tags.sort(key=lambda t: counts.get(t, 0))
            joins.append('JOIN hits h ON h.pid=c.pid AND h.tag=:tag0')
            params['tag0'] = tags[0]
            score += ' + (c.tag=:tag0)*8'
        else:
            cond.append("c.tag='路径'" if shape else "c.tag!='路径'")
        if len(tags) > 1 or shape:
            joins.append('JOIN evidence e ON e.pid=c.pid')
        for i, tag in enumerate(tags[1:], 1):
            params['tag' + str(i)] = tag
            strength = ('JOIN clips extra ON extra.pid=other.pid AND extra.weak=0'
                        if strict and tag == '错位' else '')
            cond.append(
                f'''EXISTS(SELECT 1 FROM evidence other JOIN hits match ON other.pid=match.pid
                            {strength} WHERE other.eid=e.eid AND match.tag=:tag{i})'''
            )
        if shape:
            joins.append('JOIN routes r ON r.eid=e.eid')
            pred, bonus = path_filter(shape, params, req.get('whole') is True)
            cond.append(pred)
            score += ' + ' + bonus
        for key, col in [
            ('type', 'kind'),
            ('level', 'level'),
            ('difficulty', 'difficulty'),
            ('id', 'cid'),
        ]:
            if req.get(key):
                params[key] = (
                    norm(req[key]).replace(':', '') if key == 'difficulty' else str(req[key])
                )
                cond.append(f'd.{col}=:{key}')
        if req.get('query'):
            params['term'] = norm(req['query'])[:100]
            cond.append('instr(d.words,:term)>0')
        if exclude:
            params['blocked'] = json.dumps(list(exclude))
            cond.append('d.title NOT IN (SELECT value FROM json_each(:blocked))')
        where = ' AND '.join(cond) or '1'
        join = ' '.join(joins)
        # Keep the actual matched event, even inside a long span.
        focus = 'min(e.eid % 1000000)' if len(tags) > 1 or shape else 'c.focus'
        group = 'GROUP BY c.pid' if len(tags) > 1 or shape else ''
        pid = 'c.pid'
        if (
            not tags
            and shape
            and (
                shape[0] in ('pair', 'bundle')
                or shape == ('mode', '同押')
                or shape == ('mode', '分支')
            )
        ):
            # Count simultaneous references once, not once per branch.
            group = 'GROUP BY c.cid,c.start'
            pid = 'min(c.pid)'
        rank = 'max(' + score + ')' if group else score
        ordering = (
            'points DESC, (pid*48271)%65537, pid'
            if order == 'relevance'
            else 'abs(((pid+17)*((:seed*65537+123456789)%2147483647)) % 2147483647), pid'
        )
        flag = 'c.weak' if has_weak(db) else '0'
        sql = f'''WITH matched AS (
            SELECT {pid} AS pid,{focus} AS focus_idx,{rank} AS points
            FROM clips c JOIN docs d ON d.cid=c.cid {join}
            WHERE {where} {group}
        ), page AS (
            SELECT *,count(*) OVER () AS amount FROM matched
            ORDER BY {ordering} LIMIT :limit OFFSET :offset
        )
        SELECT page.*,c.cid,c.start,c.end,c.core,c.tag,c.why,c.labels,d.meta,{flag} AS weak,
          r.raw,r.physical,r.shape,r.mode,r.pair,r.following
        FROM page JOIN clips c ON page.pid=c.pid JOIN docs d ON c.cid=d.cid
        LEFT JOIN routes r ON r.cid=c.cid AND r.idx=page.focus_idx
        ORDER BY {ordering.replace("pid","page.pid")}'''
        rows = list(db.execute(sql, params))
        if not rows and offset:
            params['offset'] = 0
            params['limit'] = 1
            first = db.execute(sql, params).fetchone()
            total = first['amount'] if first else 0
        else:
            total = rows[0]['amount'] if rows else 0
        results = []
        for r in rows:
            s = json.loads(r['meta'])
            item = {
                k: s.get(k)
                for k in (
                    'id',
                    'title',
                    'artist',
                    'designer',
                    'type',
                    'difficulty',
                    'level',
                    'url',
                    'playerUrl',
                    'transcription',
                )
            }
            item.update(
                clip=r['pid'],
                focus=r['focus_idx'],
                start=r['start'],
                end=r['end'],
                core=r['core'],
                tag=r['tag'],
                tags=list(dict.fromkeys([*tags, *json.loads(r['labels'])])),
                why=r['why'],
                weak=bool(r['weak']),
                score=r['points'],
                path=r['raw'],
                physical=r['physical'],
                mode=r['mode'],
                combination=(
                    r['following']
                    if shape and (shape[0] == 'next' or shape[1] == '接续')
                    else r['pair']
                ),
                source='dx',
                cached=True,
            )
            results.append(item)
        return dict(total=total, offset=offset, sort=order, seed=seed, results=results, scope=SCOPE)


def alternatives(root, labels, bpm, level, seed, exclude=(), used=(), limit=4):
    """Sample comparable but distinct phrases, without a preferred note family."""
    if not labels:
        return []
    rng = random.Random(seed)
    with database(root) as db:
        params = dict(wanted=json.dumps(labels, ensure_ascii=False), blocked=json.dumps(list(exclude)),
                      level=str(level))
        # Include joint hits first. Count all chosen labels equally. Keep multiple songs
        # in the pool even if a single chart contains many high-scoring matches.
        strength = 'AND c.weak=0' if has_weak(db) else ''
        rows = db.execute(f'''
            WITH candidates AS (
                SELECT h.pid, count(*) AS overlap FROM hits h
                WHERE h.tag IN (SELECT value FROM json_each(:wanted)) GROUP BY h.pid
            ), ranked AS (
                SELECT c.pid,c.cid,c.focus,c.labels,c.score,c.start,c.core,d.meta,overlap,
                       d.level=:level AS same_level,
                       row_number() OVER (PARTITION BY c.cid ORDER BY overlap DESC,
                         min(c.core-c.start,12) DESC,c.score DESC,c.pid) AS rn
                FROM candidates JOIN clips c USING(pid) JOIN docs d USING(cid)
                WHERE d.title NOT IN (SELECT value FROM json_each(:blocked)) {strength}
            )
            SELECT * FROM ranked WHERE rn=1 ORDER BY overlap DESC,same_level DESC,score DESC,pid
        ''', params)
        pool = []
        for row in rows:
            meta = json.loads(row['meta'])
            if norm(meta['title']) in exclude:
                continue
            quality = (row['overlap'] * 15 + row['same_level'] * 10
                       - min(14, abs(float(meta.get('bpm') or bpm) - bpm) / 6)
                       + min(8, row['core'] - row['start']) + row['score'] / 20
                       + rng.uniform(0, 8) - (16 if row['pid'] in used else 0))
            pool.append((quality, row, meta))
        candidates = []
        for quality, row, meta in sorted(pool, key=lambda v: -v[0])[:24]:
            raw = db.execute('SELECT data FROM timeline WHERE cid=?', (row['cid'],)).fetchone()
            events = json.loads(zlib.decompress(raw['data']))['events']
            focus = events[row['focus']]['beat']
            origin = max(0, min(int((focus + .0001) // 4) * 4,
                                int((events[-1]['beat'] + .0001) // 4) * 4 - 28))
            seq = [e for e in events if origin - .0001 <= e['beat'] < origin + 32 - .0001]
            if not seq:
                continue
            cells = list(dict.fromkeys((round(e['beat'] - origin, 4), e['cell']) for e in seq))
            kinds = Counter(e['k'] for e in seq)
            rhythm = Counter(round(b[0]-a[0], 3) for a, b in zip(cells, cells[1:]))
            selected = set(json.loads(row['labels'])) & set(labels)
            doc = dict(clip=row['pid'], id=row['cid'], title=meta['title'], designer=meta.get('designer'),
                       level=meta['level'], bpm=seq[0]['bpm'], matches=sorted(selected),
                       profile=dict(kinds), attacks=len({b for b, _ in cells}), cells=cells,
                       sourceSeconds=[seq[0]['t'], seq[-1]['t']], focus=round(focus-origin, 4))
            candidates.append((quality, doc, (kinds, rhythm)))
    def distance(x, y):
        def gap(a, b):
            return sum(abs(a[k]/max(1, sum(a.values())) - b[k]/max(1, sum(b.values())))
                       for k in a.keys() | b.keys()) / 2
        return sum(gap(a, b) for a, b in zip(x, y))

    picked = []
    while candidates and len(picked) < limit:
        def rank(item):
            quality, doc, features = item
            diversity = min((distance(features, other[2]) for other in picked), default=0)
            same_author = doc['designer'] and any(doc['designer'] == p[1]['designer'] for p in picked)
            return quality + 18 * diversity - (8 if same_author else 0)
        best = max(candidates, key=rank)
        picked.append(best)
        candidates = [c for c in candidates if norm(c[1]['title']) != norm(best[1]['title'])]
    rng.shuffle(picked)
    return [doc for _, doc, _ in picked]


def passage(root, choice, bpm, level, exclude=()):
    """One contiguous eight-bar study around a real hit, including its other voices."""
    from .configuration import slide_features

    with database(root) as db:
        requested = resolve(db, {'tags': choice['tags']})
        blocked = json.dumps(list(exclude))
        candidates = []
        strength = 'AND c.weak=0' if has_weak(db) else ''
        for lead in requested:
            rows = db.execute(f'''
                SELECT c.cid,c.pid,c.start,c.focus,c.labels,c.core,c.score,d.meta
                FROM hits h JOIN clips c ON h.pid=c.pid JOIN docs d ON d.cid=c.cid
                WHERE h.tag=? AND d.title NOT IN (SELECT value FROM json_each(?)) {strength}
                ORDER BY (d.level=?) DESC,(d.difficulty='master') DESC,
                         min(c.core-c.start,12) DESC,c.score DESC,c.pid LIMIT 36
            ''', (lead, blocked, str(level)))
            for row in rows:
                doc = json.loads(row['meta'])
                if norm(doc['title']) in exclude:
                    continue
                overlap = set(json.loads(row['labels'])) & set(requested)
                points = (len(overlap) * 15 + (doc['level'] == str(level)) * 12
                          + (doc['difficulty'] == 'master') * 6
                          + min(12, row['core'] - row['start'])
                          - min(15, abs(float(doc.get('bpm') or bpm) - bpm) / 6))
                candidates.append((points, row, doc))
            if candidates:
                break
        if not candidates:
            return None
        best = None
        for points, row, doc in sorted(candidates, key=lambda r: -r[0])[:6]:
            buf = db.execute('SELECT data FROM timeline WHERE cid=?', (row['cid'],)).fetchone()
            events = json.loads(zlib.decompress(buf['data']))['events']
            origin = max(0, int(events[row['focus']]['beat'] // 4) * 4)
            origin = max(0, min(origin, int(events[-1]['beat'] // 4) * 4 - 28))
            seq = [e for e in events if origin - .0001 <= e['beat'] < origin + 32 - .0001]
            if not seq:
                continue
            start, end = seq[0]['t'], seq[-1]['t'] + .0001
            signals = slide_features(events, start, end)
            rows = signals.pop('rows')
            actual = set()
            for hit in db.execute('''SELECT DISTINCT h.tag FROM clips c JOIN hits h ON h.pid=c.pid
                                     WHERE c.cid=? AND c.start>=? AND c.start<?''', (row['cid'], start, end)):
                actual.add(hit['tag'])
            score = (points + 8 * len(actual.intersection(requested)) +
                     10 * sum(k in signals['features'] for k in
                              (choice['path'], choice['timing'], choice['partner'])))
            if best and score <= best[0]:
                continue
            cells = []
            for event in seq:
                cell = [round(event['beat'] - origin, 4), event['cell']]
                if not cells or cells[-1] != cell:
                    cells.append(cell)
            best = score, dict(
                id=row['cid'], title=doc['title'], level=doc['level'], difficulty=doc['difficulty'],
                clip=row['pid'], matched=lead, observedTags=[x for x in requested if x in actual],
                focus=round(events[row['focus']]['beat'] - origin, 3), bpm=seq[0]['bpm'],
                sourceSeconds=[start, seq[-1]['t']], cells=cells, slides=signals,
                timeline=rows[:16],
                guide='连续八个参考小节的非空格 [相对拍位,原格]。时间来自异曲转录。标签为候选，比较落点、等待、启动、伴手与接续，按本曲重写。')
        return best[1] if best else None


def preview(study):
    """Small display-only polylines for the focused onset, never sent to the author."""
    from . import hands

    routes = []
    try:
        paths = hands.paths()
    except (OSError, ValueError):
        return []
    candidates = [x for x in study['events'] if 'move' in x and x['t'] >= study['at'] - 0.00001]
    if not candidates:
        return []
    t = candidates[0]['t']
    for e in candidates:
        if e['t'] != t:
            break
        for k in e['path']:
            for points in paths.get(k, []):
                if not points:
                    continue
                step = max(1, len(points) // 56)
                routes.append(
                    dict(
                        key=k,
                        points=[[round(x, 4), round(y, 4)] for x, y in points[::step] + [points[-1]]],
                    )
                )
                if len(routes) >= 24:
                    return routes
    return routes


def study(root, req, exclude=()):
    with database(root) as db:
        row = db.execute(
            '''SELECT c.*,d.meta,t.data FROM clips c JOIN docs d USING(cid)
                         JOIN timeline t USING(cid) WHERE c.pid=?''',
            (int(req['clip']),),
        ).fetchone()
        if not row or (req.get('id') and req['id'] != row['cid']):
            raise ValueError('片段或谱面不匹配')
        s = json.loads(row['meta'])
        if norm(s['title']) in exclude:
            raise ValueError('与当前作品同曲，已排除')
        doc = json.loads(zlib.decompress(row['data']))
        ev = doc['events']
        idx = int(req.get('focus', row['focus']))
        if (
            not 0 <= idx < len(ev)
            or not db.execute(
                'SELECT 1 FROM evidence WHERE pid=? AND eid % 1000000=?', (row['pid'], idx)
            ).fetchone()
        ):
            raise ValueError('请使用检索返回的事件位置')
        center = ev[idx]
        if req.get('anchor') is not None and abs(center['t'] - float(req['anchor'])) > 0.00002:
            raise ValueError('参考片段版本已变，请重新选择')
        grid = positions.reference_index(doc)
        at = center['t']
        if req.get('at') is not None:
            at = grid.resolve(req['at']) if grid else float(req['at'])
        last = max(x.get('end', x['t']) for x in ev)
        if not 0 <= at <= last:
            raise ValueError('超出转录时间范围')
        match = dict(start=row['start'], end=row['end'], core=row['core'], why=row['why'])
        tags = json.loads(row['labels'])
        strength = 'AND c.weak=0' if has_weak(db) and req.get('includeWeak') is not True else ''
        shared = db.execute(
            f'''SELECT DISTINCT c.tag,c.start,c.end,c.why,c.labels FROM evidence a
                    JOIN evidence b ON b.eid=a.eid JOIN clips c ON c.pid=b.pid
                    WHERE a.pid=? AND a.eid%1000000=? AND c.pid!=? {strength}
                    ORDER BY c.score DESC LIMIT 12''',
            (row['pid'], idx, row['pid']),
        ).fetchall()
        overlaps = [
            dict(tag=v['tag'], start=v['start'], end=v['end'], why=v['why'])
            for v in shared
            if v['tag'] != '路径'
        ]
        if row['tag'] == '路径':
            tags = list(dict.fromkeys(tags + [t for v in shared for t in json.loads(v['labels'])]))
        around = patterns.excerpt(
            ev, at, pre=0 if req.get('at') is not None else 0.18, span=4.5, limit=16
        )
        if req.get('at') is None and not any(
            x['t'] == center['t'] and x['col'] == center['col'] for x in around[:10]
        ):
            around = [
                {k: v for k, v in x.items() if k != 'head'} for x in ev[max(0, idx - 3) : idx + 13]
            ]
        extra = {}
        if req.get('bars') is not None:
            count = min(16, max(1, int(req['bars'])))
            event = next((e for e in ev if e['t'] >= at - .00002), ev[-1])
            origin = int((event['beat'] + .00001) // 4) * 4
            cells = list(dict.fromkeys(
                (round(e['beat'] - origin, 4), e['cell']) for e in ev
                if origin - .00001 <= e['beat'] < origin + count * 4 - .00001
            ))
            extra['passage'] = dict(bpm=event['bpm'], firstBeat=origin,
                                    bars=count, cells=cells, fields='相对拍位、原格；转录时间')
        return positions.reference_locations(dict(
            **extra, sheet=s,
            tag=row['tag'],
            tags=tags,
            clip=row['pid'],
            focus=idx,
            index=0,
            match=match,
            anchor=center['t'],
            path=center.get('notation'),
            keys=center.get('path'),
            overlaps=overlaps[:5],
            candidates=[match],
            detected={},
            at=at,
            last=last,
            counts=doc['counts'],
            warnings=doc['warnings'],
            clock='转录相对秒，未校准录音',
            scope=SCOPE,
            events=around,
            fields='t/beat/bpm 时刻与谱内拍位，line/col 原格位置，move/end 启动与结束，notation 原路径，path MiaCode 轨迹，durations 分段秒数',
        ), grid)
