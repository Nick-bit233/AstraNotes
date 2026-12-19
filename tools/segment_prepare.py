"""Resolve all catalog IDs to verified transcriptions without replacing an existing source."""

import argparse
from collections import Counter, defaultdict
from concurrent.futures import ProcessPoolExecutor
import json
from pathlib import Path
import subprocess
import time
from urllib.parse import quote
import zipfile

from ndua import chart, knowledge as kb, storage
from ndua.patterns import norm
from . import segment_ma2
from .segment_collect import ROOT, matches, run as collect
from .segment_parse import VERSION, parse

BATCH = ROOT.parents[1] / '.local/muri/segment_batch.exe'
CONVERTS = 'Maichart-Converts'
ARCHIVE = ROOT.parents[1] / '.local/maichart-texts.zip'
SOURCE = 'https://github.com/Neskol/Maichart-Converts/blob/master/'
LEVELS = ('basic', 'advanced', 'expert', 'master', 'remaster')


def archive_index(archive, root):
    raw = storage.required(root / 'dx.json')['data']['songs']
    table = kb.load(root)['sheets']
    index = defaultdict(list)
    for song in raw:
        for row in song['sheets']:
            sheet = table.get(row['id'])
            if not sheet or not row.get('internalId') or row['type'] == 'utage2p':
                continue
            if (row['type'], row['difficulty'], row.get('noteCounts'), kb.clean(song['title'])) != (
                sheet['type'],
                sheet['difficulty'],
                sheet['counts'],
                sheet['title'],
            ):
                raise ValueError('DXRating snapshot does not match catalog: ' + sheet['id'])
            index[str(row['internalId'])].append((song, sheet))
    candidates = {}
    conflicts = set()
    with zipfile.ZipFile(archive) as z:
        for member in z.infolist():
            if not member.filename.endswith('/maidata.txt') or member.file_size > 1200000:
                continue
            fields = {
                k: v.strip() for k, v in chart.fields_of(z.read(member).decode('utf-8-sig')).items()
            }
            for song, s in index.get(fields.get('shortid'), ()):
                kind = s['type']
                suffix = {'dx': '[DX]', 'std': '[SD]', 'utage': '[宴]'}.get(kind)
                if not suffix or norm(fields.get('title')) != norm(song['title'] + suffix):
                    continue
                if (kind == 'utage') != (fields.get('genre') == '宴会場'):
                    continue
                if kind != 'utage' and fields.get('cabinet') != suffix[1:-1]:
                    continue
                slot = 7 if kind == 'utage' else kb.SLOTS.get(s['difficulty'])
                body = fields.get(f'inote_{slot}', '')
                if not body or not s['counts'].get('total'):
                    continue
                cid = s['id']
                if cid in candidates:
                    if candidates[cid]['body'] != body:
                        conflicts.add(cid)
                    continue
                candidates[cid] = dict(
                    s,
                    body=body,
                    transcription=CONVERTS,
                    player=None,
                    playerUrl=SOURCE + quote(member.filename.split('/', 1)[1]),
                    internalId=int(fields['shortid']),
                    slot=slot,
                    sourceArtist=fields.get('artist', ''),
                    converter=fields.get('ChartConvertToolVersion'),
                )
    for cid in conflicts:
        candidates.pop(cid)
    return candidates


def cached(folder, item):
    p = folder / 'texts' / (kb.valid_id(item['id']) + '.json')
    doc = storage.read(p)
    if not matches(doc, item) or ('body' in item and doc['body'] != item['body']):
        return None, False
    out = folder / 'parsed' / p.name
    if out.exists():
        d = storage.required(out)
        if (
            (d.get('version'), d.get('source_time'), d.get('player'), d.get('id'))
            == (VERSION, doc['when'], doc.get('player'), item['id'])
            and d.get('events')
            and all(
                (item['counts'].get(k) or 0) == d['counts'].get(k)
                for k in ('total', 'tap', 'hold', 'slide', 'touch', 'break')
            )
        ):
            return doc, True
    return doc, False


def run_batch(args):
    folder, items, batch = args
    failures = {}
    valid = []
    for item in items:
        try:
            chart.safe(item['body'])
            valid.append(item)
        except ValueError as e:
            failures[item['id']] = str(e)
    if batch and valid:
        proc = subprocess.run(
            [str(BATCH)],
            input=json.dumps([s['body'] for s in valid]).encode(),
            capture_output=True,
            timeout=240,
            check=True,
            creationflags=getattr(subprocess, 'CREATE_NO_WINDOW', 0),
        )
        reports = proc.stdout.splitlines()
        if len(reports) != len(valid):
            raise ValueError('Incomplete native batch')
    else:
        reports = [None] * len(valid)
    for doc, report in zip(valid, reports):
        cid = doc['id']
        try:
            d = parse(doc, json.loads(report) if report else None)
            if doc.get('transcription') == segment_ma2.NAME:
                segment_ma2.verify(d['events'], doc['inventory'])
            p = folder / 'parsed' / (cid + '.json')
            tmp = p.with_suffix('.tmp')
            tmp.write_text(
                json.dumps(d, ensure_ascii=False, separators=(',', ':')), encoding='utf8'
            )
            tmp.replace(p)
        except (ValueError, KeyError, IndexError, subprocess.TimeoutExpired) as exc:
            failures[cid] = str(exc)[:220]
    return [s['id'] for s in items], failures


def prepare(root=ROOT, archive=ARCHIVE, workers=4, online=False, batch=False, interval=0.7):
    if batch and not BATCH.exists():
        raise ValueError(
            'Build the optional native helper with tools/build_segment_batch.cmd first'
        )
    if online and root != ROOT:
        raise ValueError('Online collection requires the primary catalog')
    catalog = kb.load(root)['sheets']
    base = root / 'segments'
    verified, errors = {}, defaultdict(dict)
    started = time.monotonic()

    def check(pool, name, folder):
        for key in ('texts', 'parsed'):
            (folder / key).mkdir(exist_ok=True, parents=True)
        queue = []
        seen = set()
        for item in pool:
            cid = item['id']
            if cid in seen:
                raise ValueError('multiple supplemental texts for ' + cid)
            seen.add(cid)
            if cid in verified:
                continue
            doc, ok = cached(folder, item)
            if ok:
                verified[cid] = name
                continue
            if not doc:
                if 'body' not in item:
                    continue
                doc = dict(item, when=time.time())
                storage.write(folder / 'texts' / (cid + '.json'), doc)
            queue.append(doc)
        print(name, 'queued', len(queue), 'verified', len(verified), flush=True)
        if not queue:
            return
        size = 32 if batch else 4
        tasks = [(folder, queue[i : i + size], batch) for i in range(0, len(queue), size)]
        with ProcessPoolExecutor(workers) as executor:
            for i, (ids, failures) in enumerate(executor.map(run_batch, tasks)):
                for cid in ids:
                    if cid in failures:
                        errors[cid][name] = failures[cid]
                    else:
                        verified[cid] = name
                if i % 5 == 0 or i == len(tasks) - 1:
                    print(
                        name,
                        i + 1,
                        '/',
                        len(tasks),
                        'verified',
                        len(verified),
                        'elapsed',
                        round(time.monotonic() - started, 1),
                        flush=True,
                    )

    primary = [s for s in catalog.values() if s.get('player')]
    check(primary, 'mai-notes', base)
    if archive and archive.is_file():
        secondary = archive_index(archive, root)
        check(secondary.values(), CONVERTS, base / 'converts')
    supplemental = segment_ma2.candidates(
        root, (s for cid, s in catalog.items() if cid not in verified), errors
    )
    check(supplemental, segment_ma2.NAME, base / 'ma2')
    if online:
        pending = {
            s['id']
            for s in primary
            if s['id'] not in verified and 'mai-notes' not in errors.get(s['id'], {})
        }
        if pending:
            collect(len(pending), interval, True, wanted=pending)
            check([catalog[c] for c in sorted(pending)], 'mai-notes', base)
    bad = storage.read(base / 'unavailable.json', {})
    failures = {}
    for cid, s in catalog.items():
        if cid in verified:
            continue
        reason = (
            'two_player'
            if s['type'] == 'utage2p'
            else (
                'no_counts'
                if not s['counts'].get('total')
                else (
                    'rejected'
                    if errors.get(cid)
                    else (
                        'unavailable'
                        if cid in bad
                        else 'not_cached' if s.get('player') else 'no_matching_source'
                    )
                )
            )
        )
        failures[cid] = dict(
            title=s['title'],
            type=s['type'],
            difficulty=s['difficulty'],
            reason=reason,
            details=errors.get(cid, {}) or bad.get(cid, {}),
        )
    report = dict(
        verified=len(verified),
        sources=verified,
        failures=failures,
        recovered={cid: v for cid, v in errors.items() if cid in verified},
    )
    storage.write(base / 'parse-report.json', report)
    print(
        'verified',
        Counter(verified.values()),
        'unresolved',
        Counter(v['reason'] for v in failures.values()),
    )
    return report


def inputs(root):
    base = root / 'segments'
    cat = kb.load(root)['sheets']
    report = storage.required(base / 'parse-report.json')
    ids = report['sources']
    if set(ids) & set(report['failures']) or set(ids) | set(report['failures']) != set(cat):
        raise ValueError('Refresh the full coverage report before indexing')
    for cid, name in ids.items():
        s = cat[cid]
        folder = base
        if name in (CONVERTS, segment_ma2.NAME):
            folder = base / ('converts' if name == CONVERTS else 'ma2')
            item = storage.required(folder / 'texts' / (kb.valid_id(cid) + '.json'))
            if item['transcription'] != name:
                raise ValueError('unexpected source')
            s = dict(
                s,
                **{
                    key: item[key]
                    for key in (
                        'transcription',
                        'playerUrl',
                        'internalId',
                        'slot',
                        'sourceArtist',
                        'converter',
                    )
                },
                player=None,
            )
        elif name != 'mai-notes' or not s.get('player'):
            raise ValueError('unknown transcription')
        yield s, folder / 'parsed' / (kb.valid_id(cid) + '.json')


if __name__ == '__main__':
    ap = argparse.ArgumentParser(description=__doc__)
    ap.add_argument('--workers', type=int, default=4)
    ap.add_argument('--archive', type=Path, default=ARCHIVE)
    ap.add_argument('--batch', action='store_true')
    ap.add_argument('--online', action='store_true')
    prepare(**vars(ap.parse_args()))
