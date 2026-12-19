"""Build resumable MiaCode event snapshots. No change to editor projects or old study caches."""

import argparse
from bisect import bisect_right
from collections import Counter
import json
import math
import re
import time
import subprocess

from ndua import chart, storage
from ndua.chart import beat_map
from .segment_collect import ROOT, matches, selection

VERSION = 1


def parse(doc, res=None):
    body = doc['body']
    if res is None:
        res = chart.native_analysis(body, 0, markers=True)
    if not res['ok'] or not res.get('markers') or res['parse']['errors']:
        errors = res['parse']['errors']
        raise ValueError('MiaCode rejected chart: ' + (errors[0]['message'] if errors else 'empty'))
    counts = {k: res['summary'][k + '_count'] for k in ('tap', 'hold', 'slide', 'touch', 'break')}
    counts['total'] = res['summary']['note_count']
    if any((doc['counts'].get(k) or 0) != v for k, v in counts.items()):
        raise ValueError('count mismatch ' + str(counts))
    tempo = beat_map(body)
    times = [r[0] for r in tempo]
    lines = body.splitlines()
    markers = res['markers']
    states = {s['marker_key']: s for s in res.get('marker_states', [])}
    events = []
    branches = Counter()
    for m in markers:
        pos = m['line'], m['col']
        raw = lines[pos[0] - 1].split('||')[0]
        col = pos[1] - 1
        start = raw.rfind(',', 0, col) + 1
        cell = re.sub(r'\s+|\([0-9.]+\)|\{\d+\}', '', raw[start:].split(',', 1)[0])
        if not cell or len(cell) > 4096:
            raise ValueError('missing or oversized cell')
        atom = re.split(r'[/\x60]', raw[col:])[0].split(',', 1)[0].strip()
        k = m['type']
        t = m['second']
        zero, b, bpm, _ = tempo[max(0, bisect_right(times, t + 0.00002) - 1)]
        e = dict(
            t=round(t, 6),
            beat=round(b + (t - zero) * bpm / 60, 6),
            bpm=bpm,
            p=m['touch_pad'] or str(m['lane']),
            k=k,
            line=m['line'],
            col=m['col'],
            cell=cell,
            group=m['each_group_id'],
        )
        if k in ('hold', 'touch_hold', 'slide', 'wifi'):
            e['end'] = round(m['end_second'], 6)
        if k in ('slide', 'wifi'):
            path = m['segment_keys']
            if not path or len(path) != len(m['segment_durations']):
                raise ValueError('missing trajectory')
            idx = branches[pos]
            branches[pos] += 1
            parts = atom.split('*')
            part = parts[idx] if idx < len(parts) else atom
            base = re.sub(r'\[[^]]*\]|[bx?!@$]|\s+', '', part)
            if not base.startswith(e['p']):
                base = e['p'] + base
            e.update(
                head=m['has_head_star'],
                move=round(m['slide_trace_second'], 6),
                tail=str(m['end_lane']),
                path=path,
                notation=base,
                durations=[round(x, 6) for x in m['segment_durations']],
            )
            if m['same_head_slide']:
                e['shared'] = True
            if states.get(m['key'], {}).get('early_cleared'):
                e['early'] = True
            if not t - 1e-5 <= e['move'] <= e['end'] or not math.isfinite(e['end']):
                raise ValueError('invalid slide time')
            if 'b' in part:
                e['br'] = True
        if m['head_break'] or 'b' in atom.partition('[')[0]:
            e['br'] = True
        if m['head_ex'] or 'x' in atom.partition('[')[0]:
            e['ex'] = True
        events.append(e)
    events.sort(key=lambda e: e['t'])
    return dict(
        events=events,
        tempo=tempo,
        counts=counts,
        warnings=len(res['parse']['warnings']),
        source_time=doc['when'],
        version=VERSION,
        id=doc['id'],
        player=doc.get('player'),
        transcription=doc.get('transcription', 'mai-notes'),
    )


def run(limit, watch):
    dest = ROOT / 'segments' / 'parsed'
    dest.mkdir(exist_ok=True, parents=True)
    pool = selection()
    seen = set()
    success = 0
    start = time.monotonic()
    failures = {}
    while success < limit:
        for s in pool:
            cid = s['id']
            raw = ROOT / 'segments' / 'texts' / (cid + '.json')
            if cid in seen or not raw.exists():
                continue
            seen.add(cid)
            out = dest / raw.name
            try:
                doc = storage.required(raw)
                if not matches(doc, s):
                    raise ValueError('catalog changed')
                old = storage.read(out, {})
                if (old.get('version'), old.get('source_time'), old.get('player')) != (
                    VERSION,
                    doc['when'],
                    doc['player'],
                ):
                    d = parse(doc)
                    tmp = out.with_suffix('.tmp')
                    tmp.write_text(
                        json.dumps(d, ensure_ascii=False, separators=(',', ':')), encoding='utf8'
                    )
                    tmp.replace(out)
                success += 1
                if success % 100 == 1 or success == limit:
                    print(success, 'verified', round(time.monotonic() - start, 1), 's', flush=True)
                if success >= limit:
                    break
            except (ValueError, KeyError, IndexError, subprocess.TimeoutExpired) as exc:
                failures[cid] = str(exc)[:220]
                print('skip', cid, failures[cid], flush=True)
        if not watch or success >= limit or time.monotonic() - start > watch:
            break
        time.sleep(3)
    report = dest.parent / 'parse-report.json'
    if 'sources' in storage.read(report, {}):
        report = dest.parent / 'sample-parse-report.json'
    storage.write(report, dict(verified=success, failures=failures))
    print('done', success, len(failures), flush=True)


if __name__ == '__main__':
    ap = argparse.ArgumentParser()
    ap.add_argument('--limit', type=int, default=1000)
    ap.add_argument(
        '--watch', type=int, default=0, help='also parse incoming files for up to N seconds'
    )
    args = ap.parse_args()
    run(args.limit, args.watch)
