"""Resume a rate-limited local study of public mai-notes transcriptions."""

import argparse
from collections import Counter
from pathlib import Path
import random
import re
import time

import requests

from ndua import knowledge as kb, patterns, storage

ROOT = Path(__file__).resolve().parents[1] / 'data' / 'knowledge'
PRIORITY = {
    'dsht_pegyqwmqqg',
    'dsht_q9k3a8hgmy',
    'dsht_7e25bz9gnm',
    'dsht_jxnmx39rwt',
    'dsht_4y45rtgkte',
    'dsht_d8xsqt6rsa',
    'dsht_3wptc75cjk',
    'dsht_jsdab4qbtn',
    'dsht_8rsgpcbmn6',
    'dsht_7rq69cydfs',
    'dsht_8twzvx374x',
    'dsht_92jbb2j4rw',
    'dsht_9bdevptshc',
    'dsht_zsbb25pwxh',
    'dsht_fx8nkqecxw',
    'dsht_a85j225ysf',
    'dsht_jahqjv73xf',
}


def selection(root=ROOT, *, all_levels=False):
    pool = [
        s
        for s in kb.load(root)['sheets'].values()
        if s.get('player')
        and (all_levels or s['difficulty'] in ('master', 'remaster'))
        and s['type'] in ('dx', 'std')
    ]
    pool.sort(key=lambda s: s['id'])
    random.Random(1214).shuffle(pool)
    pool.sort(key=lambda s: (s['id'] not in PRIORITY, s['difficulty'] != 'remaster'))
    return pool


def matches(doc, item):
    return doc and all(
        doc.get(k) == item.get(k)
        for k in (
            'id',
            'player',
            'title',
            'artist',
            'counts',
            'difficulty',
            'type',
            'transcription',
        )
    )


def run(goal, interval, skip_cached_errors=False, *, wanted=None):
    dest = ROOT / 'segments' / 'texts'
    dest.mkdir(parents=True, exist_ok=True)
    counts = Counter()
    session = requests.Session()
    session.headers.update({'User-Agent': 'AstraNotes/1 local chart study', 'Accept': 'text/html'})
    rejected = dest.parent / 'unavailable.json'
    errors = storage.read(rejected, {})
    failed = 0
    start = time.monotonic()
    due = start
    for item in selection(all_levels=wanted is not None):
        if wanted is not None and item['id'] not in wanted:
            continue
        if counts['cached'] + counts['fetched'] >= goal:
            break
        cid = kb.valid_id(item['id'])
        path = dest / (cid + '.json')
        if matches(storage.read(path), item):
            counts['cached'] += 1
            continue
        if skip_cached_errors and cid in errors and errors[cid].get('player') == item['player']:
            continue
        player = item['player']
        if not re.fullmatch('[0-9a-f-]{36}', player):
            raise ValueError('invalid player id')
        time.sleep(max(0, due - time.monotonic()))
        due = time.monotonic() + max(0.55, interval)
        try:
            with session.get(
                'https://mai-notes.com/player/' + player,
                timeout=(8, 20),
                stream=True,
                allow_redirects=False,
            ) as response:
                if response.status_code in (403, 429, 503) or 'Retry-After' in response.headers:
                    raise SystemExit(
                        f"Paused: HTTP {response.status_code}, Retry-After={response.headers.get('Retry-After')}"
                    )
                if response.status_code != 200:
                    raise ValueError(f'HTTP {response.status_code}')
                raw = bytearray()
                for buf in response.iter_content(65536):
                    raw.extend(buf)
                    if len(raw) > 1500000:
                        raise ValueError('response too large')
            body = patterns.official_body(raw.decode('utf-8-sig'), item)
            if not body or len(body) > 300000:
                raise ValueError('missing or oversized transcription')
            storage.write(path, dict(item, body=body, when=time.time()))
            if cid in errors:
                del errors[cid]
                storage.write(rejected, errors)
            counts['fetched'] += 1
            failed = 0
        except (ValueError, requests.RequestException) as exc:
            errors[cid] = dict(player=player, when=time.time(), error=str(exc)[:180])
            storage.write(rejected, errors)
            failed += 1
            counts['failed'] += 1
            print(cid, str(exc)[:180], flush=True)
            if failed >= 5:
                raise SystemExit('Paused after consecutive errors')
            time.sleep(2**failed)
        if counts['fetched'] % 50 == 1:
            print(dict(counts), round(time.monotonic() - start, 1), 'seconds', flush=True)
    print('collection', dict(counts), flush=True)


if __name__ == '__main__':
    ap = argparse.ArgumentParser()
    ap.add_argument('--goal', type=int, default=1000)
    ap.add_argument('--interval', type=float, default=0.7)
    ap.add_argument('--skip-errors', action='store_true')
    args = ap.parse_args()
    run(args.goal, args.interval, args.skip_errors)
