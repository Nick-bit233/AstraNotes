"""Draw stratified official MASTER charts and record complete native MaiPlay solutions."""

import json, random, re, sys, zlib, time
from concurrent.futures import ThreadPoolExecutor, as_completed
from pathlib import Path
from collections import Counter, defaultdict
from ndua import segments, maiplay
from ndua.storage import required, write

ROOT = Path(__file__).resolve().parents[1]
LIB = ROOT / 'data/knowledge'
OUT = ROOT / '.local/v10-official'


def tier(level):
    n = int(str(level).rstrip('+'))
    return '11-' if n < 12 else '12' if n == 12 else str(level)


def speed(b):
    return 'slow' if b < 155 else 'mid' if b < 185 else 'fast'


def sample(n):
    rows = defaultdict(list)
    with segments.database(LIB) as db:
        for (doc,) in db.execute("select meta from docs where difficulty='master' order by cid"):
            meta = json.loads(doc)
            if meta['source'] != 'dx' or meta['title'].casefold() in (
                'ないものねだり',
                '酸橙色信笺',
                'αterlβus',
                'αterlβus (2025 remaster)',
            ):
                continue
            for sub in ('', 'converts', 'ma2'):
                f = LIB / 'segments' / sub / 'texts' / (meta['id'] + '.json')
                if f.exists():
                    d = required(f)
                    if d['id'] != meta['id'] or d['difficulty'] != 'master':
                        continue
                    text = d['body']
                    tempos = set(float(t) for t in re.findall(r'\(([0-9.]+)\)', text))
                    if len(tempos) != 1:
                        continue
                    bpm = tempos.pop()
                    if not 40 < bpm < 400:
                        continue
                    r = {k: meta[k] for k in ('id', 'title', 'song', 'level', 'type', 'designer')}
                    rows[tier(meta['level']), speed(bpm)].append(
                        dict(r, bpm=bpm, file=str(f.relative_to(LIB)))
                    )
                    break
    rng = random.Random(10019)
    used = set()
    batch = []
    for key, entries in sorted(rows.items(), key=lambda x: len(x[1])):
        rng.shuffle(entries)
        added = 0
        for r in entries:
            if r['song'] in used:
                continue
            used.add(r['song'])
            batch.append(
                dict(r, stratum='-'.join(key), split='control' if added % 5 == 4 else 'fit')
            )
            added += 1
            if added == n:
                break
    rng.shuffle(batch)
    return batch


def solve(row):
    p = OUT / (row['id'] + '.z')
    if p.exists():
        doc = json.loads(zlib.decompress(p.read_bytes()))
    else:
        try:
            text = required(LIB / row['file'])['body']
            doc = maiplay._run(text, 0)
            p.write_bytes(zlib.compress(json.dumps(doc, separators=(',', ':')).encode(), 1))
        except Exception as e:
            return dict(row, error=str(e)[:180])
    return dict(row, version=doc['version'], **doc['fullChart'])


def main(n, workers):
    OUT.mkdir(exist_ok=True, parents=True)
    rows = sample(n)
    print(len(rows), Counter(r['stratum'] for r in rows), flush=True)
    write(OUT / 'sample.json', rows)
    done = []
    a = time.monotonic()
    with ThreadPoolExecutor(workers) as pool:
        for f in as_completed([pool.submit(solve, r) for r in rows]):
            x = f.result()
            done.append(x)
            if len(done) % 10 == 0 or len(done) == len(rows):
                write(OUT / 'progress.json', done)
                print(
                    len(done),
                    round(time.monotonic() - a),
                    Counter(
                        'fail' if 'error' in r else 'ok' if r['isExecutable'] else 'partial'
                        for r in done
                    ),
                    flush=True,
                )
    write(OUT / 'results.json', done)


if __name__ == '__main__':
    main(int(sys.argv[1]), int(sys.argv[2]))
