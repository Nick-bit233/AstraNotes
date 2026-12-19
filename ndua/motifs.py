"""Observations on verified onsets. These are search heuristics, never authoring rules."""

from bisect import bisect_left, bisect_right
from collections import defaultdict
from functools import lru_cache
from itertools import groupby, pairwise
from math import dist
from statistics import median
from . import hands, slide_context

EPS = 0.00002


def direction(a, b):
    return {1: 1, 7: -1}.get((int(b) - int(a)) % 8, 0)


def delta(a, b):
    return min((int(b) - int(a)) % 8, (int(a) - int(b)) % 8)


def runs(seq, joins, minimum=2):
    """Maximal contiguous runs, None is a boundary."""
    run = []
    for x in seq:
        if x is None or (run and not joins(run, x)):
            if len(run) >= minimum:
                yield run
            run = []
        if x is not None:
            run.append(x)
    if len(run) >= minimum:
        yield run


def close(a, b, beats=1.05):
    return 0 < b['beat'] - a['beat'] <= beats and b['t'] - a['t'] < 1.2


def regular_runs(seq, minimum):
    run = []
    for x in seq:
        if x is None or (run and not regular(run, x)):
            if len(run) >= minimum:
                yield run
            run = run[-1:] if x and run and regular(run[-1:], x) else []
        if x:
            run.append(x)
    if len(run) >= minimum:
        yield run


def regular(run, x):
    gap = x['beat'] - run[-1]['beat']
    return close(run[-1], x, 0.76) and (
        len(run) < 2 or abs(gap - (run[-1]['beat'] - run[-2]['beat'])) < 0.025
    )


@lru_cache(maxsize=1024)
def length(key):
    path = hands.paths().get(key)
    return sum(dist(a, b) for a, b in pairwise(path[0])) if path else 0.0


def physical(events):
    """One plausible action allocation. Omits duplicate co-traces and headless taps."""
    actions = []
    traced = set()
    for e in events:
        t = e['t']
        if e.get('onset'):
            h = hands.task(
                t,
                t + hands.TAP_SECONDS if e['k'] not in ('hold', 'touch_hold') else e['end'],
                'tap',
                e['p'],
                e['line'],
                e['col'],
            )
            h.update(carried=False, speed=0, owner=e, role='strike')
            actions.append(h)
        if 'move' not in e:
            continue
        key = (e['move'], e['end'], tuple(e['path']))
        if key in traced:
            continue
        traced.add(key)
        e['speed'] = sum(length(k) for k in e['path']) / max(EPS, e['end'] - e['move'])
        for branch in range(2 if e['k'] == 'wifi' else 1):
            routes = hands.paths()
            if any(k not in routes or len(routes[k]) <= branch for k in e['path']):
                continue
            route = [
                (e['move'], *routes[e['path'][0]][branch][0]),
                (e['end'], *routes[e['path'][-1]][branch][-1]),
            ]
            a = hands.task(e['move'], e['end'], 'slide', e['p'], e['line'], e['col'], route)
            a.update(carried=False, speed=e['speed'], owner=e, role='trace')
            actions.append(a)
    actions.sort(key=lambda a: (a['start'], -a['end']))
    if not actions:
        return
    hands.solve(actions, 0, '7', '2', 12)
    last = {}
    for a in actions:
        e = a['owner']
        h = a['hand']
        if h == '?':
            continue
        e[a['role']] = h
        if a['kind'] == 'slide' and e['k'] == 'wifi':
            continue
        other = last.get('R' if h == 'L' else 'L')
        if other and other['end'] > a['start'] and other['kind'] == 'tap':
            x = other['route'][0][1]
            if (a['route'][0][1] - x) * (1 if h == 'L' else -1) > 0.5:
                e['cross'] = True
        last[h] = a


def analyze(source):
    events = [dict(x, i=i) for i, x in enumerate(source)]
    slides = [e for e in events if 'move' in e]
    heads, onset, headseq, chains = slide_context.annotate(events)
    physical(events)
    times = [x['t'] for x in onset]
    stamps = [list(g) for _, g in groupby(onset, key=lambda x: x['t'])]
    at = {g[0]['t']: g for g in stamps}

    def window(a, b):
        return onset[bisect_left(times, a) : bisect_right(times, b)]

    def outer(e):
        return e['p'].isdigit()

    def gap(rs):
        return median(b['t'] - a['t'] for a, b in pairwise(rs))

    found = []

    def add(tag, seq, why, score=75, attrs=(), until=None):
        if not seq:
            return
        start = min(x['t'] for x in seq)
        last = max(x['t'] for x in seq)
        end = max([until or 0] + [x.get('end', x['t']) for x in seq])
        if end <= start + EPS:
            return
        keys = set(attrs)
        if any(x.get('br') for x in seq):
            keys.add('含绝赞')
        if any(x.get('ex') for x in seq):
            keys.add('含 EX')
        if any(x.get('cross') for x in seq):
            keys.add('反手')
        if any(
            outer(x) and outer(y) and delta(x['p'], y['p']) >= 3 and 0 < y['t'] - x['t'] < 0.2
            for x, y in pairwise(seq)
        ):
            keys.add('大位移')
        found.append(
            dict(
                tag=tag,
                start=start,
                core=last,
                end=end,
                why=why,
                score=min(99, int(score)),
                attrs=keys - {tag},
                # An inserted head is evidence for a different star. It must
                # not itself match T036 in a path or multi-label query.
                ids=({seq[0]['i']} if tag in ('错位', '换手启动星星') else {x['i'] for x in seq}),
            )
        )

    def seqattrs(run):
        attrs = []
        if len(run) >= 3:
            gaps = [b['t'] - a['t'] for a, b in pairwise(run)]
            if median(gaps) < 0.1:
                attrs.append('高速')
            if median(gaps) > 0.26:
                attrs.append('低速')
            if max(gaps) - min(gaps) < 0.004:
                attrs.append('匀速')
            elif len(gaps) >= 4 and max(gaps) > min(gaps) * 1.35:
                if all(a >= b - 0.003 for a, b in pairwise(gaps)):
                    attrs += ['变速', '加速']
                elif all(a <= b + 0.003 for a, b in pairwise(gaps)):
                    attrs += ['变速', '减速']
        return attrs

    singles = [g[0] if len(g) == 1 and outer(g[0]) else None for g in stamps]
    segments = []
    for run in runs(
        singles,
        lambda a, x: close(a[-1], x, 0.76) and a[-1]['p'] == x['p'] and x['t'] - a[-1]['t'] <= 0.21,
    ):
        tag = '纵连' if run[-1]['beat'] - run[0]['beat'] >= 3.49 else '叠键'
        add(
            tag,
            run,
            f"{run[0]['p']} 号连续 {len(run)} 次，间隔中位 {gap(run)*1000:.0f} ms",
            65 + len(run) * 3,
            seqattrs(run),
        )

    def sweep(run, x):
        if not close(run[-1], x, 0.55):
            return False
        if not outer(x) and run[-1]['p'][0] != x['p'][0]:
            return False
        d = direction(run[-1]['p'][-1], x['p'][-1])
        return d and (len(run) == 1 or direction(run[-2]['p'][-1], run[-1]['p'][-1]) == d)

    def sweep_runs(items):
        # The pivot of a reversal participates in both phrases.
        a = []
        for x in items:
            if x is None or (a and not sweep(a, x)):
                if len(a) >= 2:
                    yield a
                a = a[-1:] if x and a and sweep(a[-1:], x) else []
            if x:
                a.append(x)
        if len(a) >= 2:
            yield a

    for run in sweep_runs(singles):
        n = len(run)
        d = direction(run[0]['p'], run[1]['p'])
        typ = '转圈' if n >= 8 and gap(run) <= 0.16 else '扫键' if gap(run) <= 0.15 else '楼梯'
        if n >= 3:
            attrs = seqattrs(run) + ['顺时针' if d == 1 else '逆时针']
            add(typ, run, f"{n} 个同向邻键，中位间距 {gap(run)*1000:.0f} ms", 66 + n * 2, attrs)
            if n >= 8:
                arcs = [s for s in run if s.get('path') and s['path'][0][1] in '<>']
                opposite = [
                    s
                    for s in arcs
                    if ((int(s['p']) in (1, 2, 7, 8)) == (s['path'][0][1] == '>')) != (d == 1)
                ]
                if len(opposite) >= 2:
                    add(
                        '死镰',
                        run,
                        '转圈输入内含至少两条反向弧线星，核对滑行与按键',
                        70,
                        ['转圈'] if typ == '转圈' else ['楼梯'],
                    )
        if segments:
            prev = segments[-1]
            if prev[-1] == run[0] and min(n, len(prev)) >= 3 and max(gap(run), gap(prev)) <= 0.15:
                add(
                    '折返扫',
                    prev + run[1:],
                    '邻键串共用折返点，需复核正攻手序',
                    78,
                    ['折返', '扫键'],
                )
        segments.append(run)
    for run in runs(
        [s if len(s) == 2 and gap(s) <= 0.115 else None for s in segments],
        lambda a, x: close(a[-1][0], x[0], 1.05) and x[0]['t'] - a[-1][0]['t'] > 0.12,
    ):
        add(
            '二连扫',
            [e for pair in run for e in pair],
            f'{len(run)} 组快速相邻双音，须与伪双押对照',
            64 + len(run),
        )
    # Test alternating hands on the full stream, preserving groups across changes of position.
    for run in regular_runs(singles, 4):
        parts = []
        j = 0
        while j + 3 < len(run):
            k = j + 2
            if run[j]['p'] != run[j + 1]['p']:
                while k < len(run) and run[k]['p'] == run[k - 2]['p']:
                    k += 1
            if k - j >= 4:
                parts.append(run[j:k])
                j = k
            else:
                j += 1
        merged = []
        for part in parts:
            if (
                merged
                and close(merged[-1][-1], part[0], 0.76)
                and part[0]['t'] - merged[-1][-1]['t'] < gap(run) * 1.2
            ):
                merged[-1] += part
            else:
                merged.append(part[:])
        for a in merged:
            shifted = len(set(x['p'] for x in a)) > 2
            attrs = seqattrs(a) + ['交互']
            if a[-1]['beat'] - a[0]['beat'] >= 3.5 and a[1]['beat'] - a[0]['beat'] <= 0.51:
                attrs.append('长交互')
            add(
                '位移交互' if shifted else '交互',
                a,
                f'{len(a)} 次等距交替，按相邻键对堆并',
                73 + len(a),
                attrs,
            )
        for offset in (0, 1):
            every = run[offset::2]
            for axis in runs(every, lambda a, x: x['p'] == a[-1]['p'], 3):
                first = run.index(axis[0])
                part = run[max(0, first - 1) : first + len(axis) * 2]
                if len({x['p'] for x in part}) >= 3 and all(
                    x['p'] != axis[0]['p'] for x in run[first + 1 : first + len(axis) * 2 : 2]
                ):
                    add(
                        '轴交互',
                        part,
                        f"{axis[0]['p']} 号固定隔次回击，另一侧换位",
                        76 + len(part),
                        ['交互'],
                    )
        if len(run) >= 6:
            pos = [int(x['p']) for x in run]
            if len(set(pos)) >= 4 and sum(delta(a, b) >= 2 for a, b in pairwise(pos)) >= 3:
                if not merged or max(map(len, merged)) < len(run) * 0.75:
                    add(
                        '散打',
                        run,
                        '连续等距输入中有多个非邻键跳转',
                        66 + min(15, len(run)),
                        seqattrs(run),
                    )
            if len(set(pos[::2])) >= 2 and len(set(pos[1::2])) >= 2:
                for a in runs(
                    list(zip(run[::2], run[1::2])),
                    lambda a, x: all(delta(t['p'], s['p']) == 1 for t, s in zip(a[-1], x))
                    and delta(x[0]['p'], x[1]['p']) >= 2,
                    3,
                ):
                    flat = [e for pair in a for e in pair]
                    if any(delta(x['p'], y['p']) >= 3 for x, y in pairwise(flat)):
                        add('位移交互', flat, '两条隔次输入轨迹均沿邻键位移', 74, ['交互'])
    chords = [g if len(g) == 2 and all(map(outer, g)) else None for g in stamps]
    for seq in runs(chords, lambda a, g: close(a[-1][0], g[0], 1.1), 3):
        flat = [x for g in seq for x in g]
        pairs = [sorted([int(e['p']) for e in g]) for g in seq]
        if flat[-1]['beat'] - flat[0]['beat'] >= 3.49 and len(set(map(tuple, pairs))) >= 2:
            attrs = []
            if all((b - a) % 8 == 4 for a, b in pairs):
                attrs.append('对称')
            if all((a + b) == 9 for a, b in pairs):
                attrs.append('镜像')
            add('位移双押', flat, f'{len(seq)} 组双押持续换位', 80, attrs)
    for a in runs(
        chords,
        lambda a, g: close(a[-1][0], g[0], 0.55)
        and {x['p'] for x in a[-1]} == {x['p'] for x in g}
        and g[0]['t'] - a[-1][0]['t'] < 0.22,
    ):
        flat = [x for g in a for x in g]
        long = flat[-1]['beat'] - flat[0]['beat'] >= 3.49
        add('双押纵连' if long else '叠键', flat, '同一对键重复双押', 77, ['纵连'] if long else [])

    def step(a, g):
        if not close(a[-1][0], g[0], 0.55) or g[0]['t'] - a[-1][0]['t'] > 0.155:
            return False
        return any(all(delta(x['p'], y['p']) == 1 for x, y in zip(a[-1], b)) for b in (g, g[::-1]))

    for a in runs(chords, step, 3):
        # Two stationary chords alternating back and forth are not two sweeps.
        # Keep the pivot when a real run reverses.
        matched = [a[0]]
        for g in a[1:]:
            order = next(
                b
                for b in (g, g[::-1])
                if all(delta(x['p'], y['p']) == 1 for x, y in zip(matched[-1], b))
            )
            matched.append(order)
        edges = [
            tuple(direction(x['p'], y['p']) for x, y in zip(u, v)) for u, v in pairwise(matched)
        ]
        start = 0
        for dirs, grouped in groupby(edges):
            size = len(list(grouped))
            if size >= 2:
                add(
                    '双押扫键',
                    [x for g in matched[start : start + size + 1] for x in g],
                    '两侧各沿固定方向移动至少三键',
                    73,
                    ['同向' if dirs[0] == dirs[1] else '反向', '扫键'],
                )
            start += size
    for a in runs(
        stamps,
        lambda a, g: close(a[-1][0], g[0], 1.05) and sorted((len(g), len(a[-1]))) == [1, 2],
        5,
    ):
        add('单双押交替', [x for g in a for x in g], '单音与双押交替出现', 81)
    for a in regular_runs([g[0] for g in stamps], 4):
        iv = a[1]['beat'] - a[0]['beat']
        if abs(iv - 0.75) < 0.01:
            add('连续附点八分', a, '连续间隔 3/4 拍', 86, ['附点'])
        if min(abs(iv - q) for q in [1 / 3, 1 / 6, 1 / 12]) < 0.002:
            add('三连音', a, '连续三等分拍距', 86)
        if iv <= 0.25 and len(a) >= 12 and gap(a) < 0.096:
            add('爆发', a, '快速连续输入，需结合前后密度判断', 65)
        if len(a) > 20 and a[-1]['t'] - a[0]['t'] >= 3 and gap(a) < 0.133:
            add('持续密集', a, '多秒持续高速输入', 75)
    groups = [g[0] for g in stamps]
    for a in runs(
        groups,
        lambda a, x: close(a[-1], x, 1.1)
        and abs(x['beat'] - a[-1]['beat'] - 1) < 0.01
        and abs(x['beat'] % 1 - 0.5) < 0.01
        and abs(a[-1]['beat'] % 1 - 0.5) < 0.01,
        4,
    ):
        add('连续反拍', a, '按谱面拍网格，连续在半拍处起音', 80, ['反拍'])
    for a in runs(
        groups,
        lambda a, x: close(a[-1], x, 1.05)
        and (
            len(a) < 3 or abs((x['beat'] - a[-1]['beat']) - (a[-2]['beat'] - a[-3]['beat'])) < 0.01
        ),
        6,
    ):
        u, v = [y['beat'] - x['beat'] for x, y in pairwise(a[:3])]
        if 1.45 < max(u, v) / max(EPS, min(u, v)) < 3.1:
            add('短长交替', a, '两种拍距周期性交替', 75, ['跳拍'])
    for i, a in enumerate(groups[:-3]):
        b, c, d = groups[i + 1 : i + 4]
        unit = (d['beat'] - a['beat']) / 8
        if (
            0.11 < unit < 0.51
            and abs(b['beat'] - a['beat'] - 3 * unit) < 0.005
            and abs(c['beat'] - b['beat'] - 3 * unit) < 0.005
        ):
            add(
                '332 节奏型',
                [a, b, c, d],
                f'骨干输入间隔 3+3+2，每格 {unit:.3g} 拍',
                78,
                ['附点', '切分'],
                d['t'],
            )
    for a, b in pairwise(singles):
        if not a or not b or any(x['k'] not in ('tap', 'hold') for x in (a, b)):
            continue
        if 0.003 < b['t'] - a['t'] < 0.042 and a['p'] != b['p'] and outer(a) and outer(b):
            add('伪双押', [a, b], '异位输入非常接近，检查能否按双押处理', 60)
    for run in runs(
        [g[0] if len(g) == 1 else None for g in stamps],
        lambda a, x: close(a[-1], x, 0.55) and outer(a[-1]) != outer(x),
        4,
    ):
        add('TOUCH 与外键交替', run, '触摸区与按钮交替', 77)
    for run in runs(
        [g[0] if len(g) == 1 and not outer(g[0]) else None for g in stamps],
        lambda a, x: close(a[-1], x, 0.55),
        4,
    ):
        attrs = []
        if len({x['p'] for x in run}) >= 4:
            attrs.append('TOUCH 散打')
        if any(e['t'] < run[-1]['t'] and e['end'] > run[0]['t'] for e in slides):
            attrs.append('TOUCH 与星星复合')
        add('连续 TOUCH', run, '连续触摸输入', 70, attrs)
    for a in sweep_runs([g[0] if len(g) == 1 and g[0]['p'][0] in 'ABDE' else None for g in stamps]):
        if len(a) >= 3 and len({e['p'][0] for e in a}) == 1:
            add(
                'TOUCH 转圈' if len(a) >= 8 else 'TOUCH 扫键',
                a,
                '同一触摸环的相邻输入',
                78,
                ['连续 TOUCH'],
            )
    holds = [e for e in onset if e['k'] in ('hold', 'touch_hold')]
    for a in runs(holds, lambda a, x: close(a[-1], x, 2.05) and x['t'] <= a[-1]['end'] + 0.32, 3):
        add('连续 HOLD', a, '连续起按，检查前尾和后头的衔接', 75)
    for a in runs(
        holds,
        lambda a, x: a[-1]['t'] < x['t'] <= a[-1]['end'] + EPS
        and x['p'] != a[-1]['p']
        and x['end'] > a[-1]['end'] + EPS,
    ):
        add('交替 HOLD', a, '异位长押依次接入，后头不晚于前尾且释放顺序一致', 79, ['连续 HOLD'])
    for h in holds:
        if h['k'] == 'hold' and EPS < h['end'] - h['t'] < 0.105:
            add('伪 HOLD', [h], '短于 105 ms 的外键长按', 77)
        same = [x for x in at[h['t']] if x['k'] == 'hold']
        if len(same) == 2 and h is same[0] and abs(same[0]['end'] - same[1]['end']) > 0.002:
            add('不同步尾 HOLD', same, '同起长押的释放时间不同', 90)
        other = window(h['t'] + EPS, h['end'] - EPS)
        stars = [
            s
            for s in slides
            if max(h['t'], s['move']) + EPS < min(h['end'], s['end'])
            and s['k'] != 'wifi'
            and not s.get('shared')
        ]
        if len({x['t'] for x in other}) >= 2 or stars:
            tag = 'TOUCH HOLD 锁手' if h['k'] == 'touch_hold' else 'HOLD 锁手'
            add(tag, [h, *other, *stars], '长按持续期间有其他输入或滑行', 78, ['锁手'])
            if stars and h['k'] == 'hold':
                add(
                    'HOLD 锁手星星',
                    [h, *stars],
                    'HOLD 持续占用与滑行相交',
                    82,
                    ['HOLD 锁手', '锁手'],
                )

    # Mark head, waiting interior, launch, movement and tail independently.
    seen = []
    concurrent = defaultdict(list)
    for s in headseq:
        concurrent[s['t']].append(s)
    for s in slides:
        h, m, t = s['t'], s['move'], s['end']
        if t <= h + EPS:
            continue
        features = set()
        keys = s['path']
        if s.get('shared'):
            features.add('分岔')
        if len(keys) > 1 and s['tail'] == s['p']:
            features.add('往复')
        if any(k[1] == 'v' or (k[1] == '-' and delta(k[0], k[-1]) == 4) for k in keys):
            features.add('穿心')
        if s.get('early'):
            features.add('易蹭')
        if s.get('speed', 0) > 12:
            features.add('高速')
        between = window(h + EPS, m - EPS)
        launch = window(m - EPS, m + EPS)
        during = window(m + EPS, t - EPS)
        if any(not outer(x) for x in during):
            features.add('TOUCH 与星星复合')
        if len([x for x in during if x['k'] == 'tap']) >= 2:
            add('SLIDE 夹键', [s, *during], '滑行过程中穿插多次点按', 83)
        peers = heads[h, s['p']]
        if s['onset']:
            wait = m - h
            if wait > 60 / s['bpm'] + 0.01:
                features.add('慢启动')
                add(
                    '长延时启动星',
                    [s],
                    f"等待 {wait:.3f}s 超过当前一拍，需复核显式延时",
                    79,
                    ['慢启动'],
                )
            if wait <= 0.24 and t - m <= 0.15:
                features.add('秒划星星')
            if wait >= 0.52:
                features.add('慢启动')
            if len(peers) >= 2:
                distinct = len({(tuple(e['path']), e['move'], e['end']) for e in peers})
                add(
                    '同头多轨星',
                    peers,
                    f'共享星头，{len(peers)} 轨，{distinct} 种轨迹时序',
                    87 if distinct > 1 else 56,
                    ['分岔'] if distinct > 1 else ['重合'],
                )
            if s['offset']:
                evidence = s['offset_notes']
                attrs = []
                if wait >= 0.5 and len({x['t'] for x in s['insert']}) >= 2:
                    attrs.append('慢错位')
                if (
                    s['insert']
                    and s.get('strike')
                    and s.get('trace')
                    and s['strike'] != s['trace']
                    and s['k'] != 'wifi'
                ):
                    attrs.append('换手')
                    if any(
                        (x['k'] in ('hold', 'touch_hold') and x['end'] > m) or len(at[x['t']]) > 1
                        for x in evidence + launch
                    ):
                        add(
                            '换手启动星星',
                            [s, *evidence],
                            '独立异位输入伴长押或同押，模拟分手改变，非必然手法',
                            63,
                            ['换手', '错位'],
                        )
                if s['insert']:
                    taps = [s] + between + launch
                    for i in range(len(taps) - 3):
                        a, b, c, d = taps[i : i + 4]
                        if (
                            a['t'] < b['t'] < c['t'] < d['t']
                            and a['p'] == c['p'] != b['p'] == d['p']
                            and all(outer(v) and len(at[v['t']]) == 1 for v in (a, b, c, d))
                            and regular([a, b], c)
                            and regular([b, c], d)
                        ):
                            attrs.append('错位交互')
                            evidence = [*evidence, a, b, c, d]
                            break
                add('错位', [s, *evidence], s['offset_why'], 76 if s['insert'] else 48, attrs, t)
                found[-1]['weak'] = not s['insert']
            if (
                len(keys) > 1
                and s['chain'] is None
                and not between
                and not launch
                and not during
                and len(peers) == 1
                and len(at[h]) == 1
                and not any(x['t'] <= m < x['end'] for x in holds)
            ):
                add('FES 星星', [s], f'单头 {len(keys)} 段连接路径，未发现主要并发任务', 84)
        s['traits'] = features
        if features:
            add('路径', [s], '滑星的轨迹与时间属性', 68, features)
        for prev in reversed(seen):
            if prev['end'] <= m + EPS:
                continue
            if prev['move'] >= t - EPS:
                continue
            same_start = abs(prev['move'] - m) < EPS
            same_end = abs(prev['end'] - t) < EPS
            attrs = ['同步启动' if same_start else '异时启动']
            if same_start != same_end:
                attrs.append('错时双星')
            if prev['path'] == keys:
                attrs.append('重合')
            v, w = s.get('speed', 0), prev.get('speed', 0)
            if abs(prev['move'] - m) < 0.15 and min(v, w) > 0 and max(v, w) / min(v, w) > 1.28:
                attrs.append('异速双星')
            add(
                '滑行重叠', [prev, s], '两段运动存在正时长交集，已区分起止时间与轨迹长度', 78, attrs
            )
        seen = [x for x in seen if x['end'] >= h - EPS] + [s]

    # A simultaneous pair counts as one launch group, and both heads are evidence.
    groups_explicit = [[s for s in g if s['explicit']] or None for g in concurrent.values()]
    for groups_run in runs(
        groups_explicit,
        lambda a, g: close(a[-1][0], g[0], 2.05)
        and min(s['move'] for s in g) > max(s['move'] for s in a[-1]) + EPS,
    ):
        a = [s for g in groups_run for s in g]
        add(
            '拍划',
            a,
            f'{len(groups_run)} 组滑行启动拍有同位置输入',
            78 + len(groups_run),
            ['拍拍划'] if any(x['repeat'] for x in a) else [],
        )
    for a in runs(headseq, lambda a, x: close(a[-1], x, 1.1) and a[-1]['p'] == x['p'], 3):
        add('连续同起点星', a, '连续多颗独立星头出现在同一个位置', 82)
    for a in runs(
        [s if len(concurrent[s['t']]) == 1 and not s.get('shared') else None for s in headseq],
        lambda a, x: close(a[-1], x, 2.1)
        and x['move'] > a[-1]['move'] + EPS
        and not (x['p'] == a[-1]['tail'] and abs(x['move'] - a[-1]['end']) < 0.05),
        3,
    ):
        add('单星星阵列', a, '独立起星，滑行依次启动', 67 + len(a))
    for a in runs(
        [s if s['k'] == 'wifi' else None for s in headseq], lambda a, x: close(a[-1], x, 2.05)
    ):
        add('WIFI星星阵列', a, '连续多组扇形滑行', 80)
    for a in runs(
        [g if len(g) == 2 else None for g in concurrent.values()],
        lambda a, g: close(a[-1][0], g[0], 2.1)
        and min(x['move'] for x in g) > max(x['move'] for x in a[-1]) + EPS,
    ):
        flat = [s for g in a for s in g]
        add('双押星星阵列', flat, '多组双头双押，排除单头分支', 80 + len(a))
    # Circular streams with an accompanying part can be interrupted by EACH.
    for stepdir in (1, -1):
        ring = []
        for g in stamps + [[]]:
            buttons = [x for x in g if outer(x)]
            nxt = None
            if ring:
                target = ring[-1][0]
                nxt = next(
                    (
                        x
                        for x in buttons
                        if direction(target['p'], x['p']) == stepdir
                        and x['t'] - target['t'] <= 0.14
                    ),
                    None,
                )
                if not nxt:
                    extras = [x for _, others in ring for x in others]
                    if len(ring) >= 15 and len(extras) >= 3 and len(extras) * 3 < len(ring):
                        add(
                            '白潘圈',
                            [x for x, _ in ring] + extras,
                            '长距离转圈叠加多个独立外键输入，需确认分手',
                            72,
                            ['转圈'],
                        )
                    ring = []
            if buttons:
                nxt = nxt or buttons[0]
                ring.append((nxt, [x for x in buttons if x is not nxt]))
    for h in holds:
        if not outer(h) or h['end'] - h['t'] < 0.5:
            continue
        pre = [e for e in window(h['t'] - 0.7, h['t']) if len(at[e['t']]) == 2 and outer(e)]
        trail = [e for e in window(h['t'] + EPS, h['end'] + EPS) if outer(e)]
        if (
            len(pre) >= 8
            and len(trail) >= 12
            and all(delta(x['p'], y['p']) in (1, 2) for x, y in pairwise(trail))
        ):
            moves = [(int(y['p']) - int(x['p'])) % 8 for x, y in pairwise(trail)]
            if all(x <= 2 for x in moves) or all(x >= 6 for x in moves):
                add(
                    '墓守圈',
                    pre + trail,
                    '连续双押接长押锁手，另一侧多圈同向绕行',
                    84,
                    ['转圈', '锁手'],
                )
    for a in runs(
        [e if e.get('br') else None for e in onset], lambda a, x: x['t'] - a[-1]['t'] < 1, 4
    ):
        add('绝赞集中', a, '连续带绝赞标记的输入', 80, ['含绝赞'])
    for a in runs(
        groups, lambda a, x: close(a[-1], x, 1.05) and abs(x['beat'] - a[-1]['beat'] - 1) < 0.001, 6
    ):
        add('定拍', a, '连续一拍一个起音组', 75)
    for a in regular_runs(singles, 8):
        pads = [e['p'] for e in a]
        if (
            len(set(pads[:4])) == 4
            and pads[:4] == pads[4:8]
            and delta(pads[0], pads[2]) == delta(pads[1], pads[3]) == 1
            and delta(pads[0], pads[1]) >= 2
        ):
            add('大宇宙', a[:8], '四位置交错，隔次相邻换位并重复', 72, ['交互', '位移交互'])
    for a in regular_runs(singles, 3):
        if len(a) != 3 or len(set(x['p'] for x in a)) < 3:
            continue
        j = bisect_left(times, a[-1]['t'] + EPS)
        b = onset[j : j + 3]
        if (
            len(b) == 3
            and all(map(outer, b))
            and gap(a) * 1.4 < b[0]['t'] - a[-1]['t'] <= gap(a) * 2.6
            and all(abs(y['t'] - x['t'] - gap(a)) < 0.004 for x, y in pairwise(b))
        ):
            add('三角', a + b, '两组三击，有短停顿分组，检查左右手交替', 60, ['散打'])
    for count in (2, 3):
        # Short sweeps with a shared EACH at each successive boundary.
        for i in range(len(stamps) - 2 * count):
            bridge = stamps[i + count]
            if len(bridge) != 2:
                continue
            seq = stamps[i : i + 2 * count + 1]
            if any(len(g) != 1 for g in seq[1:count] + seq[count + 1 : -1]):
                continue
            if not all(outer(x) for g in seq for x in g):
                continue
            if any(y[0]['beat'] - x[0]['beat'] > 0.27 for x, y in pairwise(seq)):
                continue
            for x, y in (bridge, bridge[::-1]):
                for u in seq[0]:
                    for v in seq[-1]:
                        aa = [u] + [g[0] for g in seq[1:count]] + [x]
                        bb = [y] + [g[0] for g in seq[count + 1 : -1]] + [v]
                        ds = {
                            direction(q['p'], r['p'])
                            for part in (aa, bb)
                            for q, r in pairwise(part)
                        }
                        if len(ds) == 1 and 0 not in ds and direction(u['p'], y['p']) in ds:
                            add(
                                '如龙',
                                aa + bb,
                                '同向等长短扫经同押相接，后一组起点移动一键',
                                77,
                                ['扫键'],
                            )
    for a in runs(
        list(concurrent.values()),
        lambda a, g: len(a[-1]) == len(g) == 2
        and {x['p'] for x in a[-1]} == {x['p'] for x in g}
        and close(a[-1][0], g[0], 1.1),
        3,
    ):
        if delta(a[0][0]['p'], a[0][1]['p']) != 4:
            continue
        modes = [
            next(
                (
                    i
                    for i, chars in enumerate(('<>^', 'pq'))
                    if all(s['path'][0][1] in chars for s in g)
                ),
                -1,
            )
            for g in a
        ]
        if any(x == z != y and min(x, y) >= 0 for x, y, z in zip(modes, modes[1:], modes[2:])):
            add(
                'CYCLES',
                [x for g in a for x in g],
                '固定对向双头，成对弧线与环绕交替',
                85,
                ['双押星星阵列'],
            )
    for a in runs(
        [s if len(at[s['t']]) == 2 and len(concurrent[s['t']]) == 1 else None for s in headseq],
        lambda a, x: abs(a[-1]['move'] - x['t']) < 0.003
        and x['p'] != a[-1]['p']
        and any(y['p'] == a[-1]['p'] for y in at[x['t']]),
        3,
    ):
        attrs = ['拍划']
        add('连续双押错位拍划', a, '下一星头与上一启动位置的击打构成连续同押', 74 + len(a), attrs)
        if (
            len(a) >= 4
            and len(set(x['p'] for x in a)) == 2
            and sum(bool(x['insert']) for x in a) >= len(a) - 1
        ):
            add('海底谭', a, '两点交替双押起星，多次等待内插入异键', 89, ['拍划'])
    for a in runs(
        [
            (
                x
                if len(x['path']) == 1 and x['path'][0][1] == '-' and delta(x['p'], x['tail']) == 4
                else None
            )
            for x in headseq
        ],
        lambda a, x: close(a[-1], x, 1.1) and sweep_step(a, x),
        4,
    ):
        add('魔法阵', a, '连续穿心直线，起点逐键旋转', 86, ['穿心'])

    for chain in chains:
        attrs = []
        if any(
            a['p'] == b['tail'] and a['path'][0][1] == b['path'][0][1] == '-'
            for a, b in pairwise(chain)
        ):
            attrs += ['往复星', '往复']
        speeds = [s.get('speed', 0) for s in chain]
        if min(speeds) > 0 and max(speeds) / min(speeds) > 1.2:
            attrs += ['变速']
        add(
            '一笔画',
            chain,
            f'{len(chain)} 个独立星头，滑行尾首在 45 ms 内接续，允许头先拍和变速',
            80 + len(chain) * 3,
            attrs,
        )

    # Merge repeated observations within a phrase, retain subphrases and their evidence.
    result = []
    for tag, items in groupby(
        sorted(found, key=lambda z: (z['tag'], z['start'])), lambda z: z['tag']
    ):
        merged = []
        join = tag in ('错位', '换手启动星星', 'SLIDE 夹键', '高密度', '332 节奏型')
        for x in items:
            if join and merged:
                prev = merged[-1]
                beat = 60 / events[min(x['ids'])]['bpm']
                if (
                    x.get('weak') == prev.get('weak')
                    and x['start'] <= prev['end'] + 0.45 * beat
                    and x['start'] - prev['core'] <= 2.1 * beat
                ):
                    prev['core'] = max(prev['core'], x['core'])
                    prev['end'] = max(prev['end'], x['end'])
                    prev['ids'].update(x['ids'])
                    prev['attrs'].update(x['attrs'])
                    prev['score'] = min(97, max(prev['score'], x['score']) + 2)
                    prev['parts'] = prev.get('parts', 1) + 1
                    continue
            merged.append(x)
        for x in merged:
            if 'parts' in x:
                x['why'] = f"堆并 {x['parts']} 组 · 首组" + x['why']
            if tag == '错位' and x.get('parts', 1) == 1:
                x['score'] = min(x['score'], 52)
            if tag == '错位' and x.get('parts', 1) > 1:
                x['score'] = min(99, 65 + x['parts'] * 3 + int('慢错位' in x['attrs']) * 5)
            if x.get('weak'):
                x['score'] = min(x['score'], 48)
            result.append(x)
    return result


def sweep_step(run, x):
    d = direction(run[-1]['p'], x['p'])
    return d and (len(run) == 1 or d == direction(run[-2]['p'], run[-1]['p']))
