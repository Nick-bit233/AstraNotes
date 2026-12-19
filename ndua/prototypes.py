"""Retrieve complete, contiguous passages from the local official chart index."""

import json
import zlib
from . import segments


def pinned(library, pins, bars, used, accept):
    """Resolve locally pinned official excerpts from the index, never from client notes."""
    rows = []
    if not pins:
        return rows
    with segments.database(library) as db:
        for pin in pins:
            row = db.execute(
                '''SELECT c.pid,c.cid,c.focus,d.meta,t.data FROM clips c
                JOIN docs d USING(cid) JOIN timeline t USING(cid) WHERE c.cid=?
                AND (? IS NULL OR c.pid=?) ORDER BY abs(c.core-?) LIMIT 1''',
                (pin['id'], pin.get('clip'), pin.get('clip'), pin.get('time', 0)),
            ).fetchone()
            if not row:
                continue
            sheet = json.loads(row['meta'])
            key = segments.norm(sheet['title'])
            if sheet['source'] != 'dx' or key in used:
                continue
            events = json.loads(zlib.decompress(row['data']))['events']
            section = window(events, row['focus'], bars)
            if section and accept(section):
                rows.append(
                    dict(
                        **section,
                        id=row['cid'],
                        clip=row['pid'],
                        title=sheet['title'],
                        designer=sheet['designer'],
                        level=sheet['level'],
                        pinned=True
                    )
                )
                used.add(key)
    return rows


def window(events, focus, bars, *, section=False):
    """Keep a contiguous, complete window with the matched event inside it."""
    beat = events[focus]['beat']
    width = bars * 4
    start_bar = int((beat + 0.00001) // 4)
    starts = range(max(0, start_bar - bars + 1), start_bar + 1)
    def distance(i):
        if section:
            return (i % 4 != 0, i % 2 != 0, abs(i*4+width*0.4-beat))
        return abs(i * 4 + width * 0.4 - beat)
    for bar in sorted(starts, key=distance):
        origin = 4 * bar
        part = [e for e in events if origin - 0.0001 <= e['beat'] < origin + width - 0.0001]
        if not part or len({e['bpm'] for e in part}) != 1:
            continue
        bpm = part[0]['bpm']
        a = part[0]['t'] - (part[0]['beat'] - origin) * 60 / bpm
        b = a + width * 60 / bpm
        if (
            a < -0.001
            or events[-1]['beat'] < origin + width - 4
            or any(e['t'] < a - 0.0001 and e.get('end', 0) > a + 0.001 for e in events)
            or any(e.get('end', e['t']) > b + 0.001 for e in part)
        ):
            continue
        cells = list(dict.fromkeys((round(e['beat'] - origin, 5), e['cell']) for e in part))
        if not cells or any('normalizedOnly' in e and e['normalizedOnly'] for e in part):
            continue
        return dict(
            bpm=bpm,
            bars=bars,
            beat=origin,
            start=round(a, 6),
            end=round(b, 6),
            focusBeat=round(beat - origin, 5),
            cells=cells,
            events=[dict(e, beat=round(e['beat'] - origin, 5)) for e in part],
        )
    return None


def shortlist(library, query, src, used, rng, count, *, accept=None):
    """A query ranks clips, not chart styles. Multiple labels use overlap, not exact equality."""
    tags = query.get('tags') or []
    if not isinstance(tags, list) or any(not isinstance(t, str) for t in tags):
        raise ValueError('tags 格式有误')
    bpm = float(query.get('bpm') or src['bpm'])
    level = str(query.get('level') or '')
    data = []
    with segments.database(library) as db:
        aliases = segments.vocabulary(db)
        normalized = list(
            dict.fromkeys(aliases[segments.norm(t)] for t in tags if segments.norm(t) in aliases)
        )
        if tags and not normalized:
            return []
        sql = '''SELECT c.pid,c.cid,c.focus,c.start,c.core,c.labels,c.score,d.meta
               FROM clips c JOIN docs d USING(cid)
               WHERE d.title NOT IN (SELECT value FROM json_each(:blocked)) AND '''
        sql += (
            '''c.pid IN (SELECT pid FROM hits WHERE tag IN
                 (SELECT value FROM json_each(:labels)))'''
            if normalized
            else 'c.focus>=0 AND c.pid%11=0'
        )
        args = dict(blocked=json.dumps(sorted(used)), labels=json.dumps(normalized))
        meta = {}
        for row in db.execute(sql + ' ORDER BY c.pid', args):
            if row['cid'] not in meta:
                meta[row['cid']] = json.loads(row['meta'])
            sheet = meta[row['cid']]
            if sheet['source'] != 'dx' or segments.norm(sheet['title']) in used:
                continue
            matches = set(json.loads(row['labels'])).intersection(normalized)
            quality = (
                len(matches) * 100
                + (sheet['level'] == level) * 18
                - min(20, abs(float(sheet.get('bpm') or bpm) - bpm) / 5)
                + min(8, row['core'] - row['start'])
                + row['score'] / 25
                + rng.random() * 6
            )
            data.append((quality, row, sheet, matches))
        hits = []
        memo = {}
        for _, row, sheet, matches in sorted(data, key=lambda x: -x[0])[:400]:
            cid = row['cid']
            if segments.norm(sheet['title']) in used:
                continue
            if cid not in memo:
                buf = db.execute('SELECT data FROM timeline WHERE cid=?', (cid,)).fetchone()[0]
                memo[cid] = json.loads(zlib.decompress(buf))['events']
            section = window(memo[cid], row['focus'], src['coreBars'])
            if not section or (accept is not None and not accept(section)):
                continue
            used.add(segments.norm(sheet['title']))
            hits.append(
                dict(
                    **section,
                    id=cid,
                    clip=row['pid'],
                    title=sheet['title'],
                    designer=sheet['designer'],
                    level=sheet['level'],
                    matches=sorted(matches),
                    query=query
                )
            )
            if len(hits) >= count:
                break
    return hits
