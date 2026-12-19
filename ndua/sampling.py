"""Freeze the author's musical instants before retrieval. No audio-derived point generator."""

from bisect import bisect_left
from fractions import Fraction
import math
from statistics import median

from .storage import write
from . import onsets


EPS = 0.0001
FORM = (
    '先通听确定全曲长段、主辅声部、节奏组织、情绪、体力和真实回归。此时不要检索、写谱或指定参考。'
    '分段后你将逐段复听，自己提交每个小节的实际采音点，统一审定全曲以后才选材。'
    '用 meter 字符串标明拍号。若有持续推升或爆发，在达到峰值的段落填写 hasPeak=true。'
    '将最强出力预留给实际高潮，从结尾倒推前面的预算。'
)
LISTEN = """只听目标音乐，为 activeSegment 整段一次确定所有采音点。先辨主声部、长音、呼吸与真正的切口，按当前段的结构、情绪、重音、前后句和已定主题安排脉搏。不要写配置、键位、星星或检索词。只留下值得玩家感知的声音，持续音允许稀疏和整小节无新起音，尾音本身可占一个点。稳定段保持分组，短细分要有明确音群或重音依据，避免孤立的加花和无来源的补拍。
蓄势依音乐发展细分与力度，峰值维持能完整打到真实切口的最高可行密度，禁止为省体力在高潮结束前降速。预算紧先给较早的铺垫、伴奏和重复段减负。真实休止、切分和不等分节奏按听感处理。只在实际释放处结束推进。
交 action=sample、summary(主声部和取舍一句)、rhythm(整段分组、密度变化和退出一句)、bars、peaks。bars 按顺序每小节一个数组 [D,格号,...]。D 是全音符等分数，与 Simai 分音一致，格号从 0 开始、递增、不重复，空小节只写 [D]。本小节总格数为 beats*D/4。分音可换，连音可用公分母。所有点表示音乐时刻，同拍多物件只记一次。peaks 是已抵达峰值后必须维持的区间数组，每项 {start:[全曲小节号,本小节格号], release:[全曲小节号,格号]}，起点是一个已列点，终点为实际退出时刻，不含终点，允许下一段首格。若退出本身有收束重音，必须另列该点。无峰值交空数组。"""
CONFIRM = """材料检索前最后一次听审。通看各段的 pulsePlan、关联和密度。按原曲确认所有具体采音点、分组、稳定性、段间发展、真实停顿和精确释放，核查离群细分及是否提前泄力。tapProjection 只是假设每个点都用单 TAP 的体力估算，不是要求。若预算紧，先削弱此前的铺垫与重复，峰值持续到实际释放。可 action=listen 或 stem 复听。
如需改变任何点，返回 action=resample,section(段号),summary(实听问题与整段修订目标)。capacity 列出按已定点位可容纳的综合窗与主导窗上限。若静段无法满足原预算，优先随 lock 用 allocation 数组重新分配，按段各一行 [mixed,lead]，主导计入综合，全曲总目标不降。不得为凑窗加虚音。若已确认，交 action=lock,summary(一句决定)，保留的疑似离群点必须用 keep 对象逐个以编号说明具体声音依据。硬性问题须先重定。可附 queries 对象，键为段号字符串，值为检索条件数组。签收后点位全曲冻结。"""
LOCK = (
    '使用本人签收的 lockedTiming。bars 每行 [D,格号,...]，按小节顺序，D 为全音符等分，格号从 0 起。'
    '任何阶段都不得新增、漏掉或移动采音点。起音必须在点上，同时输入共用一个点。实际 HOLD 放手、'
    'SLIDE 到达可代替一次起音，无须为尾音再补键。纯技术释放不作为额外攻击。默认等一拍启动。'
    '先把完整动作组按顺序整体伸缩、重排到目标节奏，不能拆掉局部来凑点。不合则整组换选。'
    '长音点少时优先找能由持续动作承接的整组，如长滑、HOLD 或 FES 连接，不硬加细分。'
    '高潮段必须维持已定的脉搏到精确释放，不能以尾音掩盖持续泄力。体力紧先减少更早段落的双押、'
    '长占手、连续重击与大位移，必要时重选前段。保持可行的最高密度，禁止提前收速。'
)


SELECTIVE = (
    'lockedTiming 是允许起音的候选集。每行 [D,格号,...]，全音符 D 等分，格号从零起。'
    '所有新起音只能选已有点，不能移位或在计划外补击。同刻多押共用一点。'
    '仿写、改写、复用和返修均可按乐句或重复节奏组重新取舍，按手序、体力和情绪选择统一的节奏层级。'
    '保留重心、切分相位、呼应和收束，避免零星抽点破坏连续性。可在后续版本恢复计划内的点。'
    '未用的点无需补齐，不要求由尾音代替。放手、起滑和滑尾不是新起音。'
    '写谱时若减密，在 summary 简述保留的节奏层。'
)
REVIEW_SELECTION = (
    '采音合规只查计划外起音。未用点数、使用率和与参考的起音数量差不能单独作为退回理由。'
    '另按实际听感和手序检查成组取舍、乐句连贯、主动作、回归与高潮走向。'
    '若要求修订，指出具体小节的结构或技术问题，不能要求逐点补满。'
)


def required(job):
    return job.get('arrangementVersion') in (8, 9, 10)


def flexible(job):
    # V8 sessions may also have used the V9 listening experiment. Only the
    # arrangement protocol controls whether a planned instant is mandatory.
    return job.get('arrangementVersion') in (9, 10)


def init(job):
    from . import listening
    if listening.active(job):
        preset = job.get('listeningInput','auto')
        if not flexible(job) and preset == 'auto':
            preset = 'fourwave'
        track,view=listening.presets()[preset]
        job.update(stage='sound_plan',index=0,listenView=view,
                   listenTrack=track,listenReview=listening.DEFAULT_REVIEW,
                   sampling=dict(locked=False, sections=[None]*len(job['parts'])))
        return
    job.update(
        stage=('drum_listen' if job.get('audio') and job.get('stems') else 'voice_plan') if job.get('singleVoice') else 'sample', index=0, sampling=dict(locked=False, sections=[None] * len(job['parts']))
    )


def ensure_locked(job):
    if required(job) and not job.get('sampling', {}).get('locked'):
        raise ValueError('请先完成全曲采音并确认，不能提前检索或写谱')


def slot(seg, n, div, k):
    return round(
        seg['start'] + (n - seg['fromBar']) * seg['barSeconds'] + k * 240 / (div * seg['bpm']), 7
    )


def point(plan, section, pos, *, boundary=False):
    if not isinstance(pos, list) or len(pos) != 2 or not all(type(v) is int for v in pos):
        raise ValueError('峰值位置须写 [全曲小节号,格号]')
    bar, k = pos
    if boundary and bar == plan['toBar'] + 1 and k == 0:
        return plan['end']
    if not plan['fromBar'] <= bar <= plan['toBar']:
        raise ValueError('峰值位置超出本段')
    div, *ticks = section['bars'][bar - plan['fromBar']]
    if not 0 <= k < plan['beats'] * div / 4 or (not boundary and k not in ticks):
        raise ValueError('峰值起点须是已列点，释放位置须在小节内或下一小节首格')
    return slot(plan, bar, div, k)


def decode(seg, answer):
    bars = answer.get('bars')
    if not isinstance(bars, list) or len(bars) != seg['barCount']:
        raise ValueError(f"须完整给出 {seg['barCount']} 个小节，包括空小节")
    times = []
    for bar, row in enumerate(bars, seg['fromBar']):
        if not isinstance(row, list) or not row or not all(type(n) is int for n in row):
            raise ValueError(f'第 {bar} 小节需要 [D,格号,...] 整数数组')
        div, *ticks = row
        width = Fraction(str(seg['beats'])) * div / 4
        if (
            not 1 <= div <= 4096
            or width.denominator != 1
            or ticks != sorted(set(ticks))
            or any(not 0 <= n < width for n in ticks)
        ):
            raise ValueError(f'第 {bar} 小节分音须能整除拍号，格号从 0 起且严格递增，不可越界')
        times.extend(slot(seg, bar, div, k) for k in ticks)
    peaks = answer.get('peaks')
    if not isinstance(peaks, list) or (seg.get('hasPeak') and not peaks):
        raise ValueError('请明确 peaks，计划有峰值的段落须给出峰值起止')
    if times and times[-1] >= seg.get('audioEnd', math.inf):
        raise ValueError('采音点超出实际录音，请复听收束位置')
    result = dict(
        bars=bars,
        counts=[len(x) - 1 for x in bars],
        points=times,
        peaks=[],
        rhythm=answer.get('rhythm'),
        summary=answer.get('summary'),
    )
    for k in ('summary', 'rhythm'):
        if not isinstance(result[k], str) or not result[k].strip():
            raise ValueError(f'请提交简短的 {k}')
    last = seg['start'] - EPS
    for p in peaks:
        if not isinstance(p, dict):
            raise ValueError('peaks 每项要有 start 和 release')
        a = point(seg, result, p['start'])
        b = point(seg, result, p['release'], boundary=True)
        if b <= a or a < last - EPS:
            raise ValueError('峰值区间按曲内次序提交，不可重叠或倒置')
        result['peaks'].append(dict(start=p['start'], release=p['release'], a=a, b=b))
        last = b
    return result


def locate(seg, t):
    number = (t - seg['start']) / seg['barSeconds']
    n = math.floor(number + 1e-5)
    return f"B{seg['fromBar']+n}:{round(1+(number-n)*seg['beats'],4):g}"


def view(job, i):
    s = job['sampling']['sections'][i]
    if not s:
        return None
    seg = job['plan']['segments'][i]
    return dict(
        section=i + 1,
        fromBar=seg['fromBar'],
        toBar=seg['toBar'],
        **{k: s[k] for k in ('bars', 'counts', 'peaks', 'rhythm', 'summary')},
        **({'policy':'allowedOnsets'} if flexible(job) else {}),
        **({'voiceSpans':s['voiceSpans']} if s.get('voiceSpans') else {}),
        **({k:s[k] for k in ('referenceRevision','exactSeconds','longSounds')} if s.get('referenceRevision') else {}),
    )


def audit_plan(job):
    """Review only model-supplied instants. Never infer a missing point from audio."""
    rows = job['sampling']['sections']
    issues = []
    capacity = []
    hard = []
    timeline = []
    for i, (s, seg) in enumerate(zip(rows, job['plan']['segments'])):
        times = s['points']
        timeline.extend(times)
        sizes = [
            sum(s['counts'][a - seg['fromBar'] : b - seg['fromBar'] + 1])
            for a, b in seg['allocation']['windows']
        ]
        capacity.append(
            dict(
                section=i + 1,
                assigned=[seg['allocation']['mixed'], seg['allocation']['lead']],
                maximum=[sum(x >= 2 for x in sizes), sum(x >= 3 for x in sizes)],
            )
        )
        for peak in s['peaks']:
            a, b = peak['a'], peak['b']
            inside = [t for t in times if a - EPS <= t < b - EPS]
            # Compare the ending to the established roll, including the last gap to release.
            gaps = [t - u for u, t in zip(inside, inside[1:] + [b])]
            if len(gaps) >= 4:
                split = len(gaps) // 2
                base = median(gaps[:split])
                if (
                    min(gaps[-2:]) > base * 1.7 + EPS
                    or gaps[-1] > base * 2.5 + EPS
                    or median(gaps[split:]) > base * 1.7 + EPS
                ):
                    hard.append(
                        f"第 {i+1} 段 {locate(seg,a)} 至 {locate(seg,b)} 峰值在释放之前降速或提前停止，请复听重定"
                    )
        for n in range(2, len(times) - 2):
            a, b, t, c, d = times[n - 2 : n + 3]
            before, after = b - a, d - c
            if (
                abs(before - after) < 0.12 * before
                and abs(c - b - before) < 0.12 * before
                and min(t - b, c - t) < 0.65 * before
                and before <= 120 / seg['bpm'] + EPS
            ):
                issues.append(
                    dict(
                        id=f'Q{len(issues)+1}',
                        section=i + 1,
                        at=locate(seg, t),
                        seconds=t,
                        reason='稳定间隔内有一次额外细分，请确认切分、弱起或其他真实起音',
                    )
                )
    return dict(questions=issues, failures=hard, points=len(timeline), capacity=capacity)


def commit(folder, job, answer):
    from . import budget, v7

    state = job['sampling']
    if state['locked']:
        raise ValueError('已签收的采音不可在写谱阶段修改')
    i = job['index']
    sections = state['sections']
    action = answer['action']
    if job['stage'] in ('sample','voice_check'):
        if job.get('singleVoice') and job['stage']!='voice_check':
            raise ValueError('先核查指定声部')
        if action != 'sample':
            raise ValueError('请先听音并提交 sample')
        result = decode(job['plan']['segments'][i], answer)
        result['turn'] = len(job['actions'])
        sections[i] = result
        state.pop('request', None)
        if None in sections:
            job.update(stage='sample',index=sections.index(None))
        else:
            state.update(audit_plan(job))
            events = [dict(k='tap', t=t) for row in sections for t in row['points']]
            state['tapProjection'] = budget.pressure(events, job['budget']['pressure'], True)
            state['tapProjection']['failures'] = [
                msg.split('，优先')[0] for msg in state['tapProjection']['failures']
            ]
            job.update(stage='sample_review', index=0)
        return
    if action == 'resample':
        n = answer['section']
        if type(n) is not int or not 1 <= n <= len(sections) or not answer.get('summary'):
            raise ValueError('重听须指定段号与问题')
        state['request'] = answer['summary']
        job.update(stage='sample', index=n - 1)
        return
    if action != 'lock' or None in sections or not state.get('points'):
        raise ValueError('全曲采音不完整或为空')
    if state['failures']:
        raise ValueError(' / '.join(state['failures']))
    keep = answer.get('keep', {})
    for q in state['questions']:
        if (
            not isinstance(keep, dict)
            or not isinstance(keep.get(q['id']), str)
            or not keep[q['id']].strip()
        ):
            raise ValueError(q['id'] + ' 缺少保留依据，或用 resample 重定整段')
    if job.get('singleVoice'):
        if not state.get('voices') or not all(s.get('review') for s in sections):
            raise ValueError('缺少声部计划或分段复核')
        if job.get('timingOnly'):
            approved=dict(state,locked=True,keep=keep,turn=len(job['actions']),summary=answer['summary'])
            path=folder/'sessions'/job['id']
            path.mkdir(exist_ok=True,parents=True)
            write(path/'sampling.json',approved)
            job.update(sampling=approved,stage='sample_done',status='complete',index=0)
            onsets.captured(folder,job)
            return
    queries = answer.get('queries', {})
    if not isinstance(queries, dict):
        raise ValueError('queries 须按段号索引')
    segments = job['plan']['segments']
    proposed = answer.get('allocation', [r['assigned'] for r in state['capacity']])
    if not isinstance(proposed, list) or len(proposed) != len(segments):
        raise ValueError('每段需要一组 [mixed,lead]')
    for a, c in zip(proposed, state['capacity']):
        if not isinstance(a, list) or len(a) != 2 or any(type(x) is not int for x in a):
            raise ValueError('窗口分配需要两个整数')
        if any(x > y for x, y in zip(a, c['maximum'])):
            raise ValueError(
                f"第 {c['section']} 段现有点位不足，须按 capacity 重新分配 allocation，不得补点凑窗"
            )
    assigned = budget.allocate(
        job,
        dict(
            sections=[
                dict(mixed=a, lead=b, effort=s['effort']) for (a, b), s in zip(proposed, segments)
            ]
        ),
    )
    for n, qs in queries.items():
        if (
            not str(n).isdigit()
            or not 1 <= int(n) <= len(segments)
            or not isinstance(qs, list)
            or not all(isinstance(q, dict) for q in qs)
        ):
            raise ValueError('每段使用检索条件数组')
    approved = dict(
        state,
        locked=True,
        allocation=proposed,
        keep=keep,
        turn=len(job['actions']),
        summary=answer.get('summary', ''),
    )
    path = folder / 'sessions' / job['id']
    path.mkdir(parents=True, exist_ok=True)
    write(path / 'sampling.json', approved)
    job['sampling'] = approved
    for s, assignment in zip(segments, assigned):
        s['allocation'] = assignment
    for n, qs in queries.items():
        segments[int(n) - 1]['searches'] = qs or [{}]
    v7.stage_section(job, 0)
    if job['mode'] == 'review':
        job.update(status='review', checkpoint='sample_review')
    onsets.captured(folder,job)


def times(events):
    """Native attacks count once per instant. Only a genuine release/arrival can substitute."""
    attacks = set()
    ends = set()
    for e in events:
        if e.get('head', True):
            attacks.add(round(e['t'], 7))
        if ('move' in e or e['k'] in ('hold', 'touch_hold')) and e.get('end', 0) > e['t'] + EPS:
            ends.add(round(e['end'], 7))
    return sorted(attacks), sorted(ends)


def match(points, t):
    i = bisect_left(points, t - EPS)
    return i < len(points) and points[i] <= t + EPS


def check(job, events, sections, whole=False):
    ensure_locked(job)
    attacks, ends = times(events)
    failures = []
    report = []
    if not whole:
        i = job['plan']['segments'].index(sections[0])
        ends = sorted(set(ends).union(*(m.get('releaseTimes', []) for m in job['movements'][:i])))
    for seg in sections:
        i = job['plan']['segments'].index(seg)
        locked = job['sampling']['sections'][i]
        points = locked['points']
        start, end = seg['start'], seg['end']
        local = [t for t in attacks if start - EPS <= t < end - EPS]
        extra = [t for t in local if not match(points, t)]
        absent = [t for t in points if not match(local, t)]
        tails = [t for t in absent if match(ends, t)]
        missing = [t for t in absent if not match(ends, t)]
        if flexible(job):
            # No quota or per-omission justification. Count distinct onset times, not notes.
            if extra:
                failures.append(
                    f"第 {i+1} 段计划外起音 {len(extra)} 点 "
                    + '、'.join(locate(seg,t) for t in extra[:8])
                )
            report.append(dict(
                section=i+1, planned=len(points), attacks=len(local), extra=extra,
                tailPoints=tails, unusedCount=len(missing),
            ))
            continue
        for label, wrong in [('新增或移位', extra), ('未兑现', missing)]:
            if wrong:
                failures.append(
                    f"第 {i+1} 段{label} {len(wrong)} 点 "
                    + '、'.join(locate(seg, t) for t in wrong[:8])
                )
        report.append(
            dict(
                section=i + 1,
                planned=len(points),
                attacks=len(local),
                tailPoints=tails,
                extra=extra,
                missing=missing,
            )
        )
    if (whole or flexible(job)) and any(
        not any(s['start'] - EPS <= t < s['end'] - EPS for s in sections) for t in attacks
    ):
        failures.append('采音区间外出现计划外起音' if flexible(job) else '全曲采音范围外出现额外攻击')
    return dict(sections=report, failures=failures)


def review_row(row):
    # The workspace retains the complete counts. Reviews get only timing violations.
    if 'unusedCount' not in row:
        return row
    return dict(section=row['section'], extra=row['extra'])


def reference_fit(job, i, source, offset, n):
    seg = job['plan']['segments'][i]
    state = job.get('sampling')
    if not state:
        return (0, 0, 0, 0)
    start = seg['start'] + offset * seg['barSeconds']
    end = start + n * seg['barSeconds']
    target = [t for t in state['sections'][i]['points'] if start - EPS <= t < end - EPS]
    origin = sorted({round(x['beat'], 4) for x in source if x.get('head', True)})
    direct = sum(match(target, start + t * seg['barSeconds'] / 4) for t in origin)
    tails = sum('move' in x or x['k'] in ('hold', 'touch_hold') for x in source)
    return (len(target), len(origin), direct, tails)


def bundles(events):
    """Ordered simultaneous inputs. Keep the full chord, hold, touch and star roles together."""
    groups = {}
    for e in events:
        beat = round(e['beat'], 4)
        k = 'slide' if 'move' in e else e['k']
        group = groups.setdefault(beat, {})
        group[k] = group.get(k, 0) + 1
    return sorted(groups.items())


def group_differences(source, actual):
    """Localize gaps without changing the monotone acceptance test in align."""
    ref, dst = bundles(source), bundles(actual)
    n, m = len(ref), len(dst)
    missing = [[0] * (m+1) for _ in range(n+1)]
    for i in range(n-1, -1, -1):
        missing[i][m] = n-i
        for j in range(m-1,-1,-1):
            if all(dst[j][1].get(k,0)>=v for k,v in ref[i][1].items()):
                missing[i][j] = missing[i+1][j+1]
            else:
                missing[i][j] = min(missing[i+1][j]+1, missing[i][j+1])
    lost=[]
    i=j=0
    while i<n:
        if j<m and all(dst[j][1].get(k,0)>=v for k,v in ref[i][1].items()):
            i+=1
            j+=1
        elif j<m and missing[i][j+1]<missing[i+1][j]+1:
            j+=1
        else:
            lost.append(dict(sourceGroup=i+1,sourceBeat=ref[i][0],roles=ref[i][1],
                             betweenTargetBeats=[dst[j-1][0] if j else None,
                                                 dst[j][0] if j<m else None]))
            i+=1
    return dict(sourceCount=n,actualCount=m,unmatched=lost)


def align(source, actual, *, allow_reduction=False):
    """Undo an ordered, whole-group retiming for the V4 structural comparison only.

    Never write this view to Simai. All sound, pressure and physical checks use real timestamps.
    Only extra support on existing points is permitted; no splitting or deleting a source chord.
    """
    ref = bundles(source)
    target = bundles(actual)
    if allow_reduction and len(target) < len(ref):
        # A full one-to-one warp would compress the reduced phrase toward its start.
        # Keep real bar locations for motion, span, and subsequence checks.
        return actual, []
    pairs = []
    cursor = 0
    for n, (sb, roles) in enumerate(ref, 1):
        while cursor < len(target):
            tb, got = target[cursor]
            cursor += 1
            if all(got.get(k, 0) >= v for k, v in roles.items()):
                pairs.append((tb, sb))
                break
        else:
            return actual, [
                f'参考第 {n} 组 {roles} 未按顺序完整保留。整体调整分组节奏或重选，不能拆组'
            ]
    if not pairs:
        return actual, []
    knots = [p[0] for p in pairs]

    def warp(b):
        idx = bisect_left(knots, b)
        if idx < len(knots) and knots[idx] == b:
            return pairs[idx][1]
        if idx == 0:
            return b * pairs[0][1] / knots[0] if pairs[0][1] else b * 0.001
        if idx == len(knots):
            return pairs[-1][1] + (b - knots[-1]) * 0.001
        x, y = pairs[idx - 1]
        return y + (b - x) * (pairs[idx][1] - y) / (knots[idx] - x)

    return [dict(e, beat=warp(round(e['beat'], 4))) for e in actual], []
