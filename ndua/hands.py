"""Read-only MaiPlay analysis and the optional MiaCode fixed-start estimator."""

import math
import re
from collections import Counter
from functools import lru_cache
from pathlib import Path
import os, json

from . import chart, maiplay

GEOMETRY = Path(
    os.getenv(
        'NDUA_SLIDES',
        Path(__file__).resolve().parents[1] / '.local/miacode/assets/reference/slide_data.json',
    )
)
EPS = 1e-5
TAP_SECONDS = 0.035


def xy(pad):
    pad = str(pad).upper()
    if pad in ('C', 'C1', 'C2'):
        return (0.0, 0.0)
    if not re.fullmatch(r'[ABDE]?[1-8]', pad):
        raise ValueError('起手位置应为 1–8 或触摸区，如 B2、C')
    group = pad[:-1]
    radius = {'': 1, 'A': 200 / 240, 'B': 110 / 240, 'D': 205 / 240, 'E': 155 / 240}[group]
    a = math.pi / 4 * (int(pad[-1]) - (1 if group in ('D', 'E') else 0.5))
    return (round(radius * math.sin(a), 5), round(-radius * math.cos(a), 5))


@lru_cache(maxsize=1)
def paths():
    if not GEOMETRY.is_file():
        raise ValueError('找不到 MiaCode 轨迹数据 slide_data.json')
    data = json.loads(GEOMETRY.read_bytes())

    def sample(points):
        return [(v['x'] / 240, v['y'] / 240) for v in points]

    result = {
        k: [sample(v.get('real_path_samples') or v['samples'])] for k, v in data['slides'].items()
    }
    for k, v in data['wifi'].items():
        result[k] = [
            sample(path)
            for path in (
                v.get('di_real_path_samples') or [v['lane_samples'][0], v['lane_samples'][-1]]
            )
        ]
    return result


def task(t, end, kind, pad, line, col, route=None):
    if not route:
        route = [(t, *xy(pad)), (end, *xy(pad))]
    return dict(start=t, end=end, kind=kind, pad=pad, line=line, col=col, route=route)


def actions(markers):
    tasks = []
    heads = set()
    for m in markers:
        typ = m['type']
        line, col = m['line'], m['col']
        t = m['second']
        pad = m.get('touch_pad') or str(m['lane'])
        if typ in ('slide', 'wifi'):
            head = (round(t, 6), line, col, pad)
            if m.get('has_head_star') and head not in heads:
                tasks.append(task(t, t + TAP_SECONDS, 'star', pad, line, col))
                heads.add(head)
            for branch in range(2 if typ == 'wifi' else 1):
                route = []
                keys = m['segment_keys']
                if (
                    not keys
                    or len(keys) != len(m['segment_durations'])
                    or len(keys) != len(m['segment_shoot_seconds'])
                ):
                    raise ValueError(f'L{line} MiaCode 缺少分段轨迹数据')
                for key, at, duration in zip(
                    keys, m['segment_shoot_seconds'], m['segment_durations']
                ):
                    if key not in paths():
                        raise ValueError(f'L{line} 无可用轨迹 {key}')
                    curve = paths()[key][branch]
                    for i in range(33):
                        if route and i == 0:
                            continue
                        x, y = curve[round(i * (len(curve) - 1) / 32)]
                        route.append((at + duration * i / 32, x, y))
                tasks.append(task(route[0][0], route[-1][0], typ, '+'.join(keys), line, col, route))
        elif typ in ('tap', 'hold', 'touch', 'touch_hold'):
            end = m['end_second'] if typ in ('hold', 'touch_hold') else t + TAP_SECONDS
            tasks.append(task(t, max(t + EPS, end), typ, pad, line, col))
        else:
            raise ValueError('不支持的 MiaCode marker ' + str(typ))
    return sorted(tasks, key=lambda x: (round(x['start'], 6), -x['end'], x['line'], x['col']))


def point(route, t):
    if t <= route[0][0]:
        return route[0][1:]
    for (a, x, y), (b, u, v) in zip(route, route[1:]):
        if t <= b:
            k = (t - a) / max(b - a, 1e-9)
            return (x + (u - x) * k, y + (v - y) * k)
    return route[-1][1:]


def clip(action, start, end):
    t, u = max(start, action['start']), min(end, action['end'])
    route = action['route']
    poly = [(t, *point(route, t)), *(v for v in route if t < v[0] < u), (u, *point(route, u))]
    length = sum(math.dist(a[1:], b[1:]) for a, b in zip(poly, poly[1:]))
    return dict(
        action,
        route=poly,
        start=t,
        end=u,
        carried=action['start'] < t,
        continues=action['end'] > u,
        speed=round(length / max(u - t, EPS), 2),
    )


def solve(todo, start, left, right, speed):
    # States remember both release clocks and end locations. Assign simultaneous
    # actions jointly by retaining alternatives, including an explicit unmet demand.
    initial = ((start, *xy(left)), (start, *xy(right)))
    beam = {initial: ((0, 0.0), None)}
    for item in todo:
        t = item['start']
        nxt = {}

        def put(hands, cost, prev, which, flags, travel):
            if hands not in nxt or cost < nxt[hands][0]:
                nxt[hands] = (cost, (prev, which, flags, travel))

        for hands, ((miss, effort), prev) in beam.items():
            free = False
            for h in range(2):
                ready, x, y = hands[h]
                if ready > t + EPS:
                    continue
                free = True
                origin = item['route'][0][1:]
                dist = math.dist((x, y), origin)
                dt = max(0, t - ready)
                flags = []
                # The first contact may already be held when the observation starts.
                if item['carried']:
                    if dist > 0.45:
                        flags.append('initial')
                    travel = None
                else:
                    travel = round(dist / max(dt, 0.001), 2) if dist > 0.1 else 0.0
                    if dist > 0.32 + speed * dt:
                        flags.append('reach')
                if item['speed'] > speed:
                    flags.append('trace')
                endpos = item['route'][-1]
                opposite = hands[1 - h]
                cross = max(0.0, (endpos[1] - opposite[1]) * (1 if h == 0 else -1))
                effort2 = (
                    effort
                    + dist
                    + cross * 0.18
                    + len(flags) * 5
                    + max(0, dist - 0.32 - speed * dt) * 4
                )
                new = (endpos, hands[1]) if h == 0 else (hands[0], endpos)
                put(new, (miss, effort2), prev, 'LR'[h], flags, travel)
            if not free:
                put(hands, (miss + 1, effort), prev, '?', ['busy'], None)
        beam = dict(sorted(nxt.items(), key=lambda p: p[1][0])[:32])
    _, tail = min(beam.values(), key=lambda x: x[0])
    for item in reversed(todo):
        tail, hand, flags, travel = tail
        item.update(hand=hand, flags=flags, arrivalSpeed=travel)
        item['route'] = [[round(x, 5) for x in row] for row in item['route']]
        for k in ('start', 'end'):
            item[k] = round(item[k], 6)


def simulate(text, first, start, end, left=None, right=None, speed=None, *, engine='auto'):
    start, end = float(start), float(end)
    if not (math.isfinite(end) and 0 <= start < end):
        raise ValueError('请指定有效的曲内起止秒数')
    if engine not in ('auto', 'maiplay', 'estimate'):
        raise ValueError('未知的双手模拟方式')
    # Existing clients that specify hand positions are requesting a constrained start.
    custom = any(x is not None for x in (left, right, speed))
    if engine == 'maiplay' and custom:
        raise ValueError('MaiPlay 按整谱分手，指定起手或参考速度请使用 estimate')
    if engine == 'maiplay' or (engine == 'auto' and not custom and maiplay.available()):
        return maiplay.simulate(text, first, start, end, xy)
    left = '7' if left is None else left
    right = '2' if right is None else right
    speed = 12 if speed is None else float(speed)
    if not 0 < speed <= 200:
        raise ValueError('请指定有效的曲内起止秒数和手速参考值')
    xy(left)
    xy(right)
    result = chart.native_analysis(text, first, markers=True)
    if not result['ok']:
        raise ValueError('请先修正 MiaCode 解析错误 ' + str(result['parse']['errors'][:1]))
    todo = [
        clip(a, start, end)
        for a in actions(result['markers'])
        if a['start'] < end - EPS and a['end'] > start + EPS
    ]
    solve(todo, start, left, right, speed)
    counts = Counter(f for x in todo for f in x['flags'])
    usage = {h: round(sum(x['end'] - x['start'] for x in todo if x['hand'] == h), 4) for h in 'LR'}
    return dict(
        engine='estimate',
        backend='起手估算' if custom or engine == 'estimate' else '起手估算（未安装 MaiPlay）',
        origins={'L': xy(left), 'R': xy(right)},
        start=start,
        end=end,
        left=str(left),
        right=str(right),
        speed=speed,
        count=len(todo),
        occupiedSeconds=usage,
        flags=dict(counts),
        rows=todo,
        guide='Estimate only. L/R candidate hand, ? unassigned, busy both occupied, initial carried contact away from start, reach transfer or trace slide above advisory radius/s. 35 ms taps. Touch clusters, shared slides and palm coverage can overstate conflicts. Not a verdict.',
    )


def compact(report, offset=0, limit=16):
    offset = max(0, int(offset))
    rows = report['rows']

    keys = ['start', 'end', 'hand', 'kind', 'pad', 'line', 'flags']
    if report.get('engine') == 'maiplay':
        keys += ['id', 'grade', 'method', 'reason', 'coveredBy']

    def one(x):
        return [x[k] if k != 'pad' else str(x[k])[:64] for k in keys]

    return dict(
        {k: v for k, v in report.items() if k not in ('rows', 'tracks', 'motionAlerts')},
        firstMotionAlerts=report.get('motionAlerts', [])[:8],
        offset=offset,
        fields=','.join(keys),
        firstAlerts=[one(x) for x in rows if x['flags']][:8],
        page=[one(x) for x in rows[offset : offset + limit]],
    )
