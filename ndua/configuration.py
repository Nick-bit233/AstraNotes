"""Compare the author's selected vocabulary against real, time-aligned MiaCode events."""

from bisect import bisect_right
from collections import Counter, defaultdict
import math

from . import arrangement, chart, motifs

EPS = .00002
UNMEASURED = {'文字押/图形押', '拆弹', '易留尾'}


def events_from(markers, body, first):
    tempo = chart.beat_map(body)
    keys = [r[0] for r in tempo]
    events = []
    for m in markers:
        t = m['second']
        origin, beat, bpm, _ = tempo[max(0, bisect_right(keys, t - first + EPS) - 1)]
        row = dict(t=t, k=m['type'], line=m['line'], col=m['col'],
                   p=m['touch_pad'] or str(m['lane']), bpm=bpm,
                   beat=beat + (t - first - origin) * bpm / 60,
                   br=m['head_break'], ex=m['head_ex'])
        if row['k'] in ('slide', 'wifi', 'hold', 'touch_hold'):
            row['end'] = m['end_second']
        if row['k'] in ('slide', 'wifi'):
            row.update(head=m['has_head_star'], shared=m['same_head_slide'],
                       move=m['slide_trace_second'], tail=str(m['end_lane']), path=m['segment_keys'])
        events.append(row)
    return sorted(events, key=lambda e: e['t'])


def slide_features(events, start, end):
    """Time and geometry are separate. A long curve may be traversed quickly."""
    active = [e for e in events if start - EPS <= e['t'] < end - EPS]
    slides = [e for e in active if 'move' in e]
    heads = [e for e in events if e.get('head', True)]
    holds = [e for e in events if e['k'] in ('hold', 'touch_hold')]
    timing, flags, shapes = [], Counter(), Counter()
    rows = []
    for e in slides:
        t, move, tail = e['t'], e['move'], e['end']
        beats = round((tail - move) * e['bpm'] / 60, 3)
        timing.append(beats)
        path = e['path']
        length = sum(motifs.length(k) for k in path)
        speed = length / max(tail - move, EPS)
        shape = ''.join(''.join(c for c in k if not c.isdigit()) for k in path)
        shapes[shape] += 1
        features = []
        def mark(condition, key):
            if condition:
                features.append(key)
                flags[key] += 1
        mark(len(path) > 1, '连接长轨')
        mark(motifs.delta(e['p'], e['tail']) >= 3 or length >= 2, '大跨度')
        mark(any(k[1] in 'pqsZvVz' for k in path) or len(path) > 1, '复合曲线')
        peers = [x for x in slides if abs(x['t'] - t) < EPS and x is not e]
        mark(any(x['p'] == e['p'] for x in peers), '同头分支')
        mark(any(x['p'] != e['p'] for x in peers), '双星并行')
        mark(any(move < x['end'] - EPS and x['move'] < tail - EPS and
                 abs(x['move'] - move) > EPS for x in slides), '错时启动')
        mark(any(t + EPS < x['t'] < move - EPS for x in heads), '等待期插键')
        mark(any(abs(x['t'] - move) <= EPS and x is not e for x in heads), '启动拍应答')
        mark(any(move + EPS < x['t'] < tail - EPS for x in heads), '滑行中伴奏')
        mark(any(x['t'] < tail - EPS and x['end'] > move + EPS for x in holds), '长押锁手')
        mark(any(x is not e and x['move'] < tail - EPS and x['end'] > move + EPS
                 for x in slides) or e['k'] == 'wifi', '双手合奏')
        mark(beats <= .5 + EPS, '短促快划')
        mark(beats >= 1.5 - EPS, '长线延展')
        rows.append([round(t, 4), ''.join(path), round((move - t)*e['bpm']/60, 3), beats,
                     round(length, 2) or None, round(speed, 2) or None, features])
    if any(min(a, b) > 0 and max(a, b) >= 1.5 * min(a, b) and x['t'] < y['t'] - EPS
           for a, b, x, y in zip(timing, timing[1:], slides, slides[1:])):
        flags['快慢交替'] = 1
    return dict(paths=len(slides), travelBeats=dict(Counter(timing)), shapes=dict(shapes),
                features=dict(flags), rows=rows)


def summary(events, seg, bpm, hits):
    start, stop, end = (float(seg[k]) for k in ('start', 'bridgeStart', 'end'))
    tone, step = seg['tone'], 240 / bpm
    inside = lambda x: start - EPS <= x < stop - EPS
    at = lambda t: 1 + max(0, math.floor((t - start + EPS) / step))
    n = max(1, math.ceil((stop - start - EPS) / step))
    attacks = defaultdict(set)
    for e in events:
        if inside(e['t']) and e.get('head', True):
            attacks[at(e['t'])].add(e['t'])
    found = {tag: set() for tag in tone['tags']}
    for hit in hits:
        for tag in found.keys() & (hit['attrs'] | {hit['tag']}):
            found[tag].update(at(events[i]['t']) for i in hit['ids'] if inside(events[i]['t']))
    slides = slide_features(events, start, stop)
    rows = slides.pop('rows')
    trace_bars = sorted({at(e['t']) for e in events if 'move' in e and inside(e['t'])})
    active = [e for e in events if inside(e['t'])]
    if 'questions' in tone:
        # Open plans have no mandatory note family. Compute relationships from the
        # actual objects, including held notes that have no slide underneath them.
        sustained = [e for e in events if 'hold' in e['k'] and e['t'] < stop - EPS
                     and e['end'] > start + EPS]
        signals = dict(objects=dict(Counter(e['k'] for e in active)))
        if sustained:
            signals['holdsWithOtherAttacks'] = [
                [round(h['t'], 5), round(h['end'], 5), h['p'],
                 len({x['t'] for x in active if x.get('head', True) and
                      h['t'] + EPS < x['t'] < h['end'] - EPS})]
                for h in sustained
            ][:32]
        if rows:
            signals['slides'] = slides
        blocks = []
        for lo in range(1, n + 1, 4):
            hi = min(lo + 3, n)
            group = [e for e in active if lo <= at(e['t']) <= hi]
            blocks.append(dict(bars=[lo, hi], objects=dict(Counter(e['k'] for e in group)),
                               attacks=[len(attacks[i]) for i in range(lo, hi+1)]))
        doubts = ['未自动检出' + tag + '，请依据实际动作判断' for tag, bars in found.items()
                  if not bars and tag not in UNMEASURED]
        touched = [e for e in events if start - EPS <= e['t'] < end - EPS]
        return dict(coreBars=n, windows=blocks, tagBars={tag: sorted(b) for tag, b in found.items()},
                    attackSeconds=[[round(t, 5) for t in sorted(attacks[i])] for i in range(1, n + 1)],
                    guide='局部小节从 1 开始。标签为候选。长按数据为起止秒、位置和持续期间其他起音次数。'
                          + ('滑行数据为起秒、路径、等待拍、滑行拍、长度、速度、并发关系。' if rows else ''),
                    signals=signals, timeline=rows[:20], missing=[], review=doubts,
                    transition=dict(start=stop, end=end,
                                    carriedIn=sum(e['t'] < start-EPS and e.get('end', 0) > start+EPS
                                                  for e in events),
                                    lastRelease=round(max((e.get('end', e['t']) for e in touched),
                                                          default=start), 5),
                                    outgoing=[e['p'] for e in touched[-5:]]))
    absent, doubts = [], []
    star_lead = (tone['role'] in arrangement.STAR_ROLES or
                 arrangement.tags().get(tone['tags'][0]) == '星星')
    if star_lead and not rows:
        absent.append('核心区没有滑星')
    if tone['tags'][0] == 'FES 星星' and not slides['features'].get('连接长轨'):
        absent.append('FES 星星需要单头连接路径')
    if tone['tags'][0] == '同头多轨星' and not slides['features'].get('同头分支'):
        absent.append('未发现同一星头的多条轨迹')
    if tone['tags'][0] == '一笔画' and len(rows) < 2:
        absent.append('一笔画需要多条首尾相接的轨迹')
    if tone['role'] == '大位移' and not any(
        '大位移' in (h['attrs'] | {h['tag']}) and any(inside(events[i]['t']) for i in h['ids'])
        for h in hits
    ) and not slides['features'].get('大跨度'):
        doubts.append('未检出大位移，请结合双手模拟核对出张或移动')
    if tone['role'] == '内屏表演' and not any(e['k'].startswith('touch') for e in active):
        absent.append('核心区没有触摸')
    if tone['role'] == '长押协调' and not any('hold' in e['k'] for e in active):
        absent.append('核心区没有长按')
    for key in ('path', 'timing', 'partner'):
        item = tone[key]
        if item in ('图形', '留空'):
            doubts.append('需回看确认' + item)
        elif item not in ('自由', '随乐句') and not slides['features'].get(item):
            absent.append('未体现' + item)
    for tag, bars in found.items():
        if tag in UNMEASURED:
            doubts.append('仅能人工判断' + tag)
        elif not bars:
            doubts.append('未检出' + tag)
    lead = tone['tags'][0]
    blocks = []
    for lo in range(1, n + 1, 4):
        hi = min(lo + 3, n)
        blocks.append(dict(bars=[lo, hi], attacks=[len(attacks[i]) for i in range(lo, hi+1)],
                           lead=sorted(i for i in found[lead] if lo <= i <= hi),
                           slides=[i for i in trace_bars if lo <= i <= hi]))
    if len(blocks) > 1 and any(not block['lead'] for block in blocks) and lead not in UNMEASURED:
        doubts.append('部分四小节窗口缺少主配置，请核对有意留白和持续性')
    if star_lead and n >= 8 and len(trace_bars) == 1:
        absent.append('大段星星只在一个小节起星，需发展到后续乐句或重选')
    touched = [e for e in events if start - EPS <= e['t'] < end - EPS]
    return dict(coreBars=n, windows=blocks, tagBars={t: sorted(b) for t, b in found.items()},
                guide='局部小节从1开始。timeline 为 [星头秒,路径,等待拍,滑行拍,长度(外圈半径),速度(半径/秒),配合]。标签仅为候选。过门另计。',
                attackSeconds=[[round(t, 5) for t in sorted(attacks[i])] for i in range(1, n + 1)],
                signals=slides, timeline=rows[:20], totalRows=len(rows),
                transition=dict(start=round(stop, 5), end=round(end, 5),
                                carriedIn=sum(e['t'] < start-EPS and e.get('end', 0) > start+EPS for e in events),
                                starts=len({e['t'] for e in touched if e['t'] >= stop - EPS}),
                                lastRelease=round(max((e.get('end', e['t']) for e in touched), default=start), 5),
                                outgoing=[e['p'] for e in touched[-5:]]),
                missing=absent, review=doubts)


def audit(markers, state, plan, parts):
    events = events_from(markers, state['simai'], state['first'])
    hits = motifs.analyze(events)
    return [summary(events, seg, float(plan['bpm']), hits) if text else None
            for seg, text in zip(plan['segments'], parts)]


def check_accept(answer, evidence, tone, reference=None):
    if not evidence:
        raise ValueError('本版本尚无配置检查，请重新检查')
    if evidence['missing']:
        raise ValueError('请修改正文或重新定调：' + '、'.join(evidence['missing']))
    if not isinstance(answer.get('handoff'), str) or not answer['handoff'].strip():
        raise ValueError('需用 handoff 核对收手与下一段的衔接')
    if reference and reference.get('clip'):
        use = answer.get('referenceUse')
        if not (isinstance(use, dict) and use.get('clip') == reference['clip']
                and isinstance(use.get('adaptation'), str) and use['adaptation'].strip()):
            raise ValueError('请用 referenceUse 返回绑定片段的 clip 与 adaptation，说明沿用和改变的配置关系')
    anchors = answer.get('anchors')
    if not isinstance(anchors, list) or not 1 <= len(anchors) <= 48:
        raise ValueError('请用 anchors 给出核心区前后半段的局部小节号、标签、采音依据')
    n = evidence['coreBars']
    locations = set()
    doubts = list(evidence['review'])
    for anchor in anchors:
        bar = anchor.get('bar') if isinstance(anchor, dict) else None
        if (type(bar) is not int or not 1 <= bar <= n or anchor.get('tag') not in tone['tags']
                or not isinstance(anchor.get('cue'), str) or not anchor['cue'].strip()):
            raise ValueError('anchors 需引用核心区局部小节、已选标签和实际声音与动作')
        locations.add(bar)
        if 'attackSeconds' in evidence:
            onset = anchor.get('second')
            times = evidence['attackSeconds'][bar-1]
            if (times and (type(onset) not in (int, float) or
                           not any(abs(t - onset) <= .025 for t in times))):
                raise ValueError(f'第 {bar} 小节请用 second 引用实际起音秒数，例如 {times[:3]}')
        if bar not in evidence['tagBars'][anchor['tag']]:
            doubts.append('标记位置未被自动识别')
    if n >= 2 and not (min(locations) <= n // 2 < max(locations)):
        raise ValueError('请同时核对核心区前半和后半，过门不能代替主段')
    for first in range(1, n + 1, 8):
        if not any(first <= i < first + 8 for i in locations):
            raise ValueError(f'第 {first} 小节起的八小节缺少配置和采音证据')
    if doubts and not (isinstance(answer.get('exceptions'), str) and answer['exceptions'].strip()):
        raise ValueError('需修订、重选或用 exceptions 指明具体小节与保留依据：' + '、'.join(doubts))
