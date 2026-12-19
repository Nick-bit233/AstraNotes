"""Facet search over the local, playable transcription index, with chart-level dates."""

from collections import defaultdict
import json
import math
import random
import re
import zlib

from . import learning, prototypes, segments
from .storage import read

EARLY = {'真', '超', '檄'}
SORTS = ('relevance', 'newest', 'oldest', 'hardest', 'easiest', 'closestBpm')
FIELDS = ('genre', 'version', 'designer', 'artist', 'title', 'difficulty', 'type', 'level')
norm = segments.norm


def metadata(root, db):
    raw = read(root / 'dx.json', {}).get('data', {})
    editions = {}
    for version in raw.get('versions', []):
        label = version.get('abbr', '')
        mark = re.search(r'\(([^()]+)\)\s*$', label)
        editions[version['version']] = (
            label,
            mark[1] if mark else '',
            version.get('releaseDate', ''),
        )
    lookup = {s['id']: (song, s) for song in raw.get('songs', []) for s in song['sheets']}
    result = {}
    for row in db.execute('SELECT cid,meta FROM docs ORDER BY cid'):
        doc = json.loads(row['meta'])
        if doc.get('source') != 'dx':
            continue
        song, sheet = lookup.get(row['cid'], ({}, {}))
        version = sheet.get('version') or doc.get('version', '')
        label, mark, date = editions.get(version, ('', doc.get('era', ''), ''))
        if not mark:
            mark = {'maimai': '真', 'maimai PLUS': '真', 'GreeN': '超', 'GreeN PLUS': '檄'}.get(
                version, ''
            )
        doc.update(
            version=version,
            edition=label,
            era=mark,
            early=mark in EARLY,
            genre=song.get('category') or doc.get('genre', ''),
            release=sheet.get('releaseDate') or doc.get('release', '') or date,
            id=row['cid'],
        )
        result[row['cid']] = doc
    return result


def menu(root):
    with segments.database(root) as db:
        docs = list(metadata(root, db).values())
        tags = sorted(set(segments.vocabulary(db).values()))

    def values(name):
        return sorted({str(d[name]) for d in docs if d.get(name)})

    return dict(
        genres=values('genre'),
        versions=values('edition') or values('version'),
        designers=values('designer'),
        levels=values('level'),
        tags=tags,
        sorts=SORTS,
        unknownVersions=sum(not d['version'] for d in docs),
        available=len(docs),
    )


def validate(query):
    if not isinstance(query, dict):
        raise ValueError('检索条件需为对象')
    extra = (
        set(query)
        - set(FIELDS)
        - {'tags', 'sort', 'bpm', 'tolerance', 'bars', 'limit', 'offset', 'eraReason'}
    )
    if extra:
        raise ValueError('未知检索条件 ' + ', '.join(sorted(extra)))
    if query.get('sort', 'relevance') not in SORTS:
        raise ValueError('请选择检索排序方式')
    for key in FIELDS:
        if key not in query:
            continue
        val = query[key]
        if not isinstance(val, list):
            val = [val]
        if not val or any(not isinstance(s, str) or not s.strip() for s in val):
            raise ValueError(key + ' 需为文字或文字数组')
    tags = query.get('tags', [])
    if not isinstance(tags, list) or not all(isinstance(t, str) and t.strip() for t in tags):
        raise ValueError('tags 需为名称数组')
    for k, a, b in [('limit', 1, 12), ('offset', 0, 1000), ('bars', 1, 64)]:
        if k in query and (type(query[k]) is not int or not a <= query[k] <= b):
            raise ValueError(f'{k} 必须是 {a} 到 {b} 的整数')
    for k in ('bpm', 'tolerance'):
        if k in query and not (
            isinstance(query[k], (int, float))
            and math.isfinite(query[k])
            and (query[k] > 0 if k == 'bpm' else query[k] >= 0)
        ):
            raise ValueError(k + ' 无效')
    if 'eraReason' in query and not isinstance(query['eraReason'], str):
        raise ValueError('请说明选择早期谱面的音乐或用户依据')
    return query


def accepts(doc, q):
    if doc['early'] and not q.get('eraReason', '').strip():
        return False
    for field in FIELDS:
        values = q.get(field)
        if values is None:
            continue
        choices = [values] if isinstance(values, str) else values
        text = norm(str(doc.get(field) or ''))
        if field == 'version':
            possible = {norm(str(doc[k])) for k in ('version', 'edition', 'era') if doc.get(k)}
            if not any(norm(x) in possible for x in choices):
                return False
        elif field in ('designer', 'title', 'artist'):
            if not any(norm(x) in text for x in choices):
                return False
        elif not any(norm(x) == text for x in choices):
            return False
    return True


def sort_key(doc, order):
    date = doc.get('release', '').replace('-', '')[:8]
    date = int(date) if len(date) == 8 and date.isdigit() else None
    rating = doc.get('constant')
    if rating is None:
        value = str(doc['level'])
        rating = (
            float(value.rstrip('+')) + (0.7 if '+' in value else 0)
            if value.rstrip('+').isdigit()
            else None
        )
    value = {
        'newest': date,
        'oldest': date,
        'hardest': rating,
        'easiest': rating,
        'closestBpm': doc['distance'],
        'relevance': doc['rank'],
    }[order]
    sign = -1 if order in ('newest', 'hardest', 'relevance') else 1
    return (value is None, sign * float(value or 0), -doc['rank'], doc['clip'])


def contrasts(folder, job, i, queries, excluded):
    """Find whole two-bar gestures with a marked change in activity, in either direction.

    Tag hits favour the busy bar. Scan neighbouring measures in the actual timeline
    so that the quieter half is also visible, with the same exclusions and clock checks.
    """
    seg = job['plan']['segments'][i]
    if seg['barCount'] < 2 or seg['barCount'] > 4:
        return []
    rec = job.get('recording', {}).get('bars', [])[seg['fromBar'] - 1 : seg['toBar']]
    if len(rec) < 2:
        return []
    diff = max((y['accents'] - x['accents'] for x, y in zip(rec, rec[1:])), key=abs)
    if abs(diff) < 3:
        return []
    blocked = learning.exclusions(folder, job)
    root = folder.parent / 'knowledge'
    found = []
    with segments.database(root) as db:
        for cid, doc in metadata(root, db).items():
            if norm(doc['title']) in blocked:
                continue
            qs = [q for q in queries if accepts(doc, q)]
            if not qs:
                continue
            row = db.execute('SELECT data FROM timeline WHERE cid=?', (cid,)).fetchone()
            if not row:
                continue
            ev = json.loads(zlib.decompress(row[0]))['events']
            bars = defaultdict(list)
            for k, e in enumerate(ev):
                bars[int((e['beat'] + 0.00001) // 4)].append(k)
            for n in list(bars):
                if n + 1 not in bars:
                    continue
                quiet, busy = (bars[n], bars[n + 1]) if diff > 0 else (bars[n + 1], bars[n])
                if len(quiet) > 2 or len(busy) < 4:
                    continue
                src = prototypes.window(ev, bars[n][0], 2)
                if not src or src['beat'] != n * 4:
                    continue
                if any(
                    x['id'] == cid
                    and x['start'] < src['end'] - 0.001
                    and src['start'] < x['end'] - 0.001
                    for x in excluded
                ):
                    continue
                eligible = [
                    q
                    for q in qs
                    if abs(src['bpm'] - float(q.get('bpm', seg['bpm'])))
                    <= q.get('tolerance', math.inf)
                ]
                if not eligible:
                    continue
                hit = db.execute(
                    'SELECT pid,labels FROM clips WHERE cid=? AND core>=? AND core<? '
                    'ORDER BY score DESC,pid LIMIT 1',
                    (cid, src['start'] - 0.00002, src['end'] - 0.00002),
                ).fetchone()
                if not hit or any(x['clip'] == hit['pid'] for x in excluded):
                    continue
                tags = {label for q in eligible for label in q.get('tags', [])}
                matches = sorted(tags.intersection(json.loads(hit['labels'])))
                quietMotion = any('move' in ev[k] or 'end' in ev[k] for k in quiet)
                variety = len({ev[k]['beat'] for k in busy})
                if variety < 4:
                    continue
                score = (
                    len(quiet) == 1,
                    quietMotion,
                    any('move' in ev[k] for k in quiet),
                    len(matches),
                    -abs(variety - abs(diff)),
                    -abs(src['bpm'] - seg['bpm']),
                )
                info = {
                    k: doc.get(k)
                    for k in (
                        'id',
                        'title',
                        'artist',
                        'designer',
                        'genre',
                        'difficulty',
                        'level',
                        'type',
                        'edition',
                        'version',
                        'early',
                        'release',
                    )
                }
                found.append(
                    (
                        score,
                        dict(
                            **src,
                            **info,
                            clip=hit['pid'],
                            matches=matches,
                            eraReason=eligible[0].get('eraReason', ''),
                            contrast=True,
                        ),
                    )
                )
    result = []
    for _, row in sorted(found, key=lambda x: x[0], reverse=True):
        if not any(x['title'] == row['title'] for x in result):
            result.append(row)
        if len(result) == 5:
            break
    return result


def search(folder, job, i, query, excluded=()):
    """Select representative windows from matching charts. Never trust model metadata."""
    q = validate(query)
    section = job['plan']['segments'][i]
    bars = q.get('bars', min(8, section['barCount']))
    target = float(q.get('bpm', section['bpm']))
    limit = q.get('limit', 8)
    offset = q.get('offset', 0)
    blocked = learning.exclusions(folder, job)
    root = folder.parent / 'knowledge'
    pins = {p['id']: p for p in job.get('studyPins', [])}
    rng = random.Random(job['selectionSeed'] + i)
    with segments.database(root) as db:
        vocab = segments.vocabulary(db)
        try:
            tags = sorted({vocab[norm(t)] for t in q.get('tags', [])})
        except KeyError as exc:
            raise ValueError('未知片段标签 ' + str(exc)) from exc
        docs = {
            k: d
            for k, d in metadata(root, db).items()
            if norm(d['title']) not in blocked and accepts(d, q)
        }
        if not docs:
            return []
        sql = """SELECT c.pid,c.cid,c.focus,c.labels,c.score,c.core FROM clips c
            WHERE c.cid IN (SELECT value FROM json_each(:ids)) AND c.focus>=0 """
        if tags:
            sql += " AND c.pid IN (SELECT pid FROM hits WHERE tag IN (SELECT value FROM json_each(:tags)))"
        else:
            sql += " AND (c.pid%13=0 OR c.cid IN (SELECT value FROM json_each(:pins)) OR :n<24)"
        keys = defaultdict(list)
        for row in db.execute(
            sql + " ORDER BY c.pid",
            dict(
                ids=json.dumps(list(docs)),
                tags=json.dumps(tags),
                pins=json.dumps(list(pins)),
                n=len(docs),
            ),
        ):
            doc = docs[row['cid']]
            pin = pins.get(row['cid'])
            match = sorted(set(tags).intersection(json.loads(row['labels']))) if tags else []
            pinned = bool(
                pin
                and (
                    pin.get('clip') == row['pid']
                    if pin.get('clip') is not None
                    else abs(row['core'] - pin.get('time', 0)) < 1
                )
            )
            score = (
                1000 * pinned
                + 100 * len(match)
                + row['score'] / 15
                + rng.random() * 6
                + 15 * (doc['level'] == str(job['plan']['level']))
                - min(30, abs(float(doc.get('bpm') or target) - target) / 3)
            )
            keys[row['cid']].append((score, row, match, pinned))
        order = q.get('sort', 'relevance')

        # Order charts before decoding their timelines. For variable BPM excerpts
        # apply the speed filter and final sort to the selected passage itself.
        def initial(cid):
            doc = docs[cid]
            return sort_key(
                dict(
                    doc,
                    rank=max(t[0] for t in keys[cid]),
                    clip=0,
                    distance=abs(float(doc.get('bpm') or target) - target),
                ),
                order,
            )

        rows = []
        seen = set()
        for cid in sorted(keys, key=initial):
            doc = docs[cid]
            if norm(doc['title']) in seen:
                continue
            timeline = db.execute('SELECT data FROM timeline WHERE cid=?', (cid,)).fetchone()
            if not timeline:
                continue
            ev = json.loads(zlib.decompress(timeline[0]))['events']
            for rank, row, matched, pinned in sorted(keys[cid], key=lambda x: -x[0])[:32]:
                if row['focus'] >= len(ev):
                    continue
                if any(x['id'] == cid and x['clip'] == row['pid'] for x in excluded):
                    continue
                piece = (prototypes.window(ev, row['focus'], bars, section=True)
                         if job.get('arrangementVersion') in (7, 8, 9, 10) else prototypes.window(ev, row['focus'], bars))
                if not piece:
                    continue
                distance = abs(piece['bpm'] - target)
                if 'tolerance' in q and distance > q['tolerance']:
                    continue
                if any(
                    x['id'] == cid
                    and x['start'] < piece['end'] - 0.001
                    and piece['start'] < x['end'] - 0.001
                    for x in excluded
                ):
                    continue
                info = {
                    k: doc.get(k)
                    for k in (
                        'id',
                        'title',
                        'artist',
                        'designer',
                        'type',
                        'difficulty',
                        'level',
                        'constant',
                        'version',
                        'edition',
                        'era',
                        'genre',
                        'release',
                        'early',
                    )
                }
                rows.append(
                    dict(
                        **info,
                        **piece,
                        clip=row['pid'],
                        matches=matched,
                        pinned=pinned,
                        rank=rank,
                        distance=distance,
                        eraReason=q.get('eraReason', '').strip(),
                    )
                )
                seen.add(norm(doc['title']))
                break
            if order != 'closestBpm' and len(rows) >= offset + limit:
                break
        return sorted(rows, key=lambda r: sort_key(r, order))[offset : offset + limit]
