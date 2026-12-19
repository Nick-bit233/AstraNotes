"""Project MaiPlay's verified full-chart plan onto a read-only song-time window."""

from bisect import bisect_right
from collections import Counter
import json
import math
import os
from pathlib import Path
import shutil
import subprocess
import threading

from . import chart, turns

LOCAL = Path(__file__).resolve().parents[1] / '.local'
BRIDGE = Path(os.getenv('NDUA_MAIPLAY', LOCAL / 'maiplay/Ndua.MaiPlay.dll'))
LOCAL_HOST = LOCAL / 'dotnet10' / ('dotnet.exe' if os.name == 'nt' else 'dotnet')
HOST = str(LOCAL_HOST) if LOCAL_HOST.is_file() else shutil.which('dotnet')
_lock = threading.Lock()
_last = None


def available():
    return bool(HOST and BRIDGE.is_file())


def _run(text, first):
    env = {k: v for k, v in os.environ.items()
           if not any(s in k.upper() for s in ('API_KEY', 'AUTH_TOKEN', 'PASSWORD', 'SECRET'))}
    env['DOTNET_CLI_TELEMETRY_OPTOUT'] = '1'
    try:
        proc = turns.run(
            [HOST, str(BRIDGE.resolve())], cwd=BRIDGE.resolve().parent,
            input=json.dumps(dict(Text=text, First=first)).encode(), env=env,
            capture_output=True, timeout=120,
            creationflags=getattr(subprocess, 'CREATE_NO_WINDOW', 0),
        )
    except subprocess.TimeoutExpired as exc:
        raise ValueError('MaiPlay 整谱求解超过 120 秒，可改用起手估算') from exc
    except OSError as exc:
        raise ValueError(f'无法启动 MaiPlay：{exc}') from exc
    if proc.returncode:
        message = proc.stderr.decode('utf8', 'replace').strip()[:350]
        raise ValueError(f'MaiPlay 求解失败 ({proc.returncode})：{message}')
    try:
        plan = json.loads(proc.stdout)
        if (plan['schema'] != 1 or not isinstance(plan['tracks'], dict)
                or len(plan['notes']) != plan['fullChart']['notes']
                or len(plan['speedViolations']) != plan['fullChart']['speedLimitViolations']
                or len(plan['collisions']) != plan['fullChart']['collisions']):
            raise ValueError
        return plan
    except (KeyError, TypeError, ValueError) as exc:
        raise ValueError('MaiPlay 输出不完整或版本不兼容，请重新构建') from exc


def _plan(text, first):
    global _last
    text = chart.safe(text)
    first = float(first)
    if not math.isfinite(first):
        raise ValueError('首拍偏移无效')
    if not available():
        raise ValueError('缺少 MaiPlay 或 .NET 10，请运行 python -m tools.prepare_maiplay')
    # Reuse only the last exact input for paging and scrubbing. Never cache failures.
    key = text, first, BRIDGE, BRIDGE.stat().st_mtime_ns
    with _lock:
        if _last is None or _last[0] != key:
            _last = key, _run(text, first)
        return _last[1]


def _slice(frames, start, end):
    """Linear interpolation between anchors. Contact state changes at keyframes."""
    if not frames:
        return []

    def at(t, i):
        a, b = frames[max(0, i - 1)], frames[min(i, len(frames) - 1)]
        if a is b:
            return [t, *a[1:3], 0]
        f = (t - a[0]) / (b[0] - a[0])
        return [t, a[1] + f * (b[1] - a[1]), a[2] + f * (b[2] - a[2]), a[3]]

    i = bisect_right(frames, start, key=lambda frame: frame[0])
    j = bisect_right(frames, end, key=lambda frame: frame[0])
    out = [at(start, i), *frames[i:j]]
    if out[-1][0] < end:
        out.append(at(end, j))
    return out


def _overlaps(a, b, start, end):
    return start <= a < end if a == b else a < end and b > start


def simulate(text, first, start, end, xy):
    plan = _plan(text, first)
    radius = plan['buttonRadius']
    tracks, usage, origins, peaks = {}, {}, {}, {}
    for h in 'LR':
        frames = _slice(plan['tracks'].get(h, []), start, end)
        tracks[h] = [[t, round(x/radius, 6), round(y/radius, 6), down] for t, x, y, down in frames]
        usage[h] = round(sum(b[0] - a[0] for a, b in zip(frames, frames[1:]) if a[3]), 4)
        origins[h] = tracks[h][0][1:3] if frames else None
        fastest = max(((math.dist(a[1:3], b[1:3]) / (b[0] - a[0]) / radius, a[0], b[0])
                       for a, b in zip(frames, frames[1:]) if b[0] - a[0] > 1e-8),
                      default=(0, start, start))
        peaks[h] = dict(radiiPerSecond=round(fastest[0], 2), start=round(fastest[1], 6),
                        end=round(fastest[2], 6))
    motion = sorted(
        (dict(c, flag=flag, at=max(start, c['startTime']))
         for flag, field in [('collision', 'collisions'), ('overspeed', 'speedViolations')]
         for c in plan[field] if _overlaps(c['startTime'], c['endTime'], start, end)),
        key=lambda c: c['at'],
    )
    counts, grades = Counter(), Counter()
    counts.update(c['flag'] for c in motion)
    rows = []
    for n in plan['notes']:
        # A Wi-Fi or a handoff can use several strokes. A shared contact can use none.
        strokes = n['strokes'] or [dict(start=n['time'], end=n['endTime'],
                                        hand='?' if n['gap'] else '·', method='gap' if n['gap'] else 'indirect')]
        visible = [s for s in strokes if _overlaps(s['start'], s['end'], start, end)]
        if not visible:
            continue
        grade = 'Critical Perfect' if n['grade'] == 'Critical Perfect' else n['judgement']
        grades[grade] += 1
        alerts = ['gap'] if n['gap'] else []
        if grade != 'Critical Perfect':
            alerts.append(grade.lower())
        counts.update(alerts)
        for s in visible:
            a, b = max(s['start'], start), min(s['end'], end)
            hand = s['hand']
            flags = alerts.copy()
            if hand in tracks:
                route = [p[:3] for p in _slice(tracks[hand], a, b)]
            else:
                pos = xy(n['startPosition'] if n['kind'] in ('slide', 'wifi') else n['pad'])
                route = [[a, *pos], [b, *pos]]
            row = dict(n, **s)
            del row['strokes']
            row.update(start=round(a, 7), end=round(b, 7), route=route, flags=flags,
                       carried=s['start'] < start, continues=s['end'] > end)
            rows.append(row)
    rows.sort(key=lambda r: (r['start'], r['id']))
    return dict(
        engine='maiplay', backend='MaiPlay ' + plan['version'], start=start, end=end,
        origins=origins, count=len(rows), occupiedSeconds=usage, flags=dict(counts),
        fullChart=dict(plan['fullChart']), windowGrades=dict(grades), motionAlerts=motion,
        tracks=tracks, rows=rows, windowPeaks=peaks,
        guide='MaiPlay fullChart is global. Window grades and flags count unique notes with a stroke or indirect demand here. Motion alerts count intervals (speed in mm/s). Rows are strokes or demands without a separate stroke (· indirect, ? gap). A gap can also miss. Times are song seconds. Unsolved does not imply unplayable. Human review required.',
    )
