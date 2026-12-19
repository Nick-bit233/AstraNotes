"""V10: advisory motion evidence and one bounded, notation-preserving correction.
MaiPlay provides one execution. No crossover count or velocity is an isolated veto.
"""

from functools import lru_cache
from pathlib import Path
from collections import Counter
import json, math
from . import hand_motion, maiplay

PROFILE = Path(__file__).with_name('hand_profile.json')
LABELS = {
    'tap': '按键',
    'slide': '滑轨交接',
    'hold': '长按交接',
    'chord': '双押换位',
    'sweep': '扫键',
}


def active(job):
    return job.get('arrangementVersion') == 10 and job.get('handsEnabled', True)


@lru_cache(maxsize=1)
def profile():
    return json.loads(PROFILE.read_text('utf8'))


def ref(base, level, bpm, field):
    band = hand_motion.band(level)
    for k in dict.fromkeys((band + '-' + hand_motion.tempo(bpm), band + '-all', 'all-all')):
        row = base['quantiles'].get(k, {}).get(field)
        if row and (row['n'] >= 120 or k == 'all-all'):
            return row['q']
    return [math.inf] * 4


def locate(segs, t):
    s = next(
        (s for s in segs if s['start'] - 0.0001 <= t < s['end'] - 0.0001),
        segs[0] if t < segs[0]['start'] else segs[-1],
    )
    n = s['fromBar'] + int(max(0, t - s['start'] + 0.0001) / s['barSeconds'])
    return s, min(s['toBar'], n)


def labelnote(n):
    return (
        str(n)
        .replace('star', '星')
        .replace('slide', '划')
        .replace('hold', '按')
        .replace('wifi', '扇')
    )


def classify(plan, raw, level, segs, offset=0, base=None):
    base = base or profile()
    if plan['version'] != base['solver']:
        raise ValueError('MaiPlay 版本不匹配，需重新校准')
    issues = []
    scans = Counter()
    totals = Counter()
    all_hands = []
    for n in plan['notes']:
        for s in n['strokes']:
            if s['hand'] in ('L', 'R'):
                all_hands.append((s['start'], s['hand'] + labelnote(n['pad'])))
    all_hands.sort()

    def put(row, tag, label, txt, score, priority=False):
        t = row['t']
        s, bar = locate(segs, t + offset)
        trail = [x for u, x in all_hands if t - 0.39 < u < t + 0.26][:12]
        issues.append(
            dict(
                section=s.get('number', 1),
                bar=bar,
                at=round(t + offset, 4),
                label=label,
                kind=tag,
                evidence=txt,
                priority=bool(priority),
                rank=round(float(score), 3),
                contacts=' '.join(trail),
            )
        )

    def q(row, field):
        s, _ = locate(segs, row['t'] + offset)
        return ref(base, level, s['bpm'], field)

    cross = raw['cross']
    # A repeat at regular spacing or a run of alternating chord rotations is
    # positive evidence of a deliberate gesture, not a universal exemption.
    runs = [(q['t'], q.get('end', q['t'] + 0.135 * (q['n'] - 1))) for q in raw['chords']]
    motifs = Counter(
        (v['family'], v['src'], v['dst'], round(v['gap'] / 30)) for v in raw['flights']
    )
    for row in raw['flights']:
        f = row['family']
        sp = row['speed']
        gap = row['gap']
        dist = row['distance']
        rv = row['turn']
        travel = row['reach']
        scans[f] += 1
        if gap < 170 and dist >= 1.35:
            totals['wide'] += 1
        if rv > 0:
            totals['turns'] += 1
        if f == 'sweep' and rv == 0:
            totals['sweeps'] += 1
            continue
        s95, s99 = q(row, f + '.speed')[2:]
        d95 = q(row, f + '.distance')[2]
        r95, r99 = q(row, f + '.reach')[2:]
        t95, t99 = q(row, f + '.turn')[2:]
        # Separate long-but-prepared moves from time-constrained returns.
        urgent = dist >= min(1.35, d95) and sp > s95 and travel > r95
        flip = rv > t95 and sp > q(row, f + '.speed')[1]
        if not urgent and not flip:
            continue
        crossed = any(
            c['t'] < row['t'] and c['end'] > row['start'] and c['depth'] > 0.5 for c in cross
        )
        sharp = flip and rv > t99
        risk = (
            urgent
            and (sp > s99 or travel > r99 or crossed or flip)
            or sharp
            and (urgent or crossed)
        )
        rank = max(sp / s99 if urgent else 0, rv / t99 if flip and t99 > 0 else 0)
        if urgent:
            totals['reach'] += 1
        if flip:
            totals['reverse'] += 1
        if risk:
            totals['compound'] += 1
        repeated = motifs[(f, row['src'], row['dst'], round(gap / 30))] >= 3
        pattern = (
            (f == 'chord' and any(a - 0.02 <= row['t'] <= b for a, b in runs))
            or repeated
            or f == 'sweep'
        )
        # A statistical flag alone should not force replacement of a technique.
        # Escalate combinations, not a player's deliberate crossover or sweep.
        severe = risk and (rank >= 1.2 or ((crossed or sharp) and (sp > s99 or travel > r99)))
        if pattern and not (sharp and urgent and rank >= 1.2):
            severe = False
        if severe:
            totals['review'] += 1
        why = ('急折返' if flip else '赶位') + ('伴交叉' if crossed else '')
        desc = f"{row['hand']} {labelnote(row['src'])}→{labelnote(row['dst'])}，{gap:.0f}ms 跨{dist:.2f}R，{sp:.1f}R/s。"
        desc += f"同类换位P95={s95:.1f}。" + (
            '保留扫向，查进出手' if f == 'sweep' else '查前一次放手及下一击'
        )
        if pattern:
            desc += ' 有连续或反复动机，保留可读技法，先看进出。'
        put(row, 'move', LABELS[f] + why, desc, rank, severe)
    for row in cross:
        q95 = q(row, 'load')[2]
        if row['load'] <= q95:
            continue
        totals['crossLong'] += 1
        # Horizontal order alone is descriptive. Treat even a very deep, smooth
        # crossover as technique unless other measurements flag the transition.
        put(
            row,
            'cross',
            '交叉段',
            f"水平反序 {row['duration']:.0f}ms，最大{row['depth']:.2f}R。若有顺畅进入与解手，保留。",
            min(1.0, row['load'] / q95) * 0.66,
        )
    for row in raw['starts']:
        totals['runs'] += 1
        g, o = row['preferred'], row['other']
        if g['conflict'] == o['conflict']:
            continue
        if row['contrast'] < q(row, 'contrast')[0]:
            continue
        penalty = g['entry'] - o['entry']
        costly = penalty > max(0, q(row, 'leadPenalty')[2]) and g['entry'] > q(row, 'tap.speed')[2]
        if row['ambiguous']:
            totals['unclear'] += 1
        else:
            totals['cued'] += 1
        explanation = f"{row['pads'][:24]} 固定交替，{g['hand']}起横序反转{g['reversed']}，{o['hand']}起{ o['reversed']}。"
        explanation += (
            f"前手{g['hand']}在{labelnote(g['prior'] or '未定')}，接入约{g['entry']:.1f}R/s。"
        )
        put(
            row,
            'entry',
            '核对起手' if row['ambiguous'] else '有起手倾向',
            explanation,
            1.1 if costly else 0.86 if row['ambiguous'] else 0.22,
            costly,
        )
    for row in raw['chords']:
        totals['pairs'] += 1
        if row['forced'] <= 0 or row['detour'] <= 0:
            continue
        totals['trade'] += 1
        desc = f"{row['keys'][:45]} 按双押逐组分手，最小最大跨度{row['step']}R，至少{row['forced']}组反序；强求不交叉需跨{row['noCross']}R。核对引入与收束，顺畅双扫可留。"
        put(
            row,
            'pair',
            '双押交叉与跨度取舍',
            desc,
            0.95 if row['detour'] >= q(row, 'detour')[2] else 0.75,
        )
    issues.sort(key=lambda v: (not v['priority'], -v['rank'], v['at']))
    for i, x in enumerate(issues, 1):
        x['id'] = 'MOT' + str(i)
    # Additional baseline metrics are reported, never optimisation targets.
    counts = dict(
        totals,
        projected=plan['fullChart']['projectedCrossingCount'],
        flights=len(raw['flights']),
        crossingsMs=round(sum(x['duration'] for x in cross)),
        families=dict(scans),
    )
    return dict(
        status='measured',
        exit=[s for _, s in all_hands[-7:]],
        version=plan['version'],
        executable=plan['fullChart']['isExecutable'],
        totals=counts,
        issues=issues,
    )


def measure(job, plan, sections, offset):
    segs = [dict(s, number=job['plan']['segments'].index(s) + 1) for s in sections]
    return classify(plan, hand_motion.extract(plan), job['plan']['level'], segs, offset)


def short(report, limit=5):
    if not report:
        return None
    if report.get('status') != 'measured':
        return report
    seen = set()
    facts = []
    for x in report['issues']:
        if (x['bar'], x['kind']) in seen:
            continue
        seen.add((x['bar'], x['kind']))
        facts.append({k: v for k, v in x.items() if k != 'rank'})
        if len(facts) >= limit:
            break
    return dict(status='measured', executable=report['executable'], checks=facts)


def study(job, i, text):
    if not active(job):
        return None
    try:
        seg = job['plan']['segments'][i]
        plan = maiplay._plan(text, 0)
        return measure(job, plan, [seg], seg['start'])
    except (ValueError, OSError) as exc:
        return dict(status='unavailable', reason=str(exc)[:140])


# The one constrained pass runs only on an otherwise valid adaptation.
def shape(job, i, text):
    from . import music_review

    events, _ = music_review.parse_excerpt(job, i, text)
    return sorted(
        (
            round(e['t'], 4),
            e['k'],
            e.get('head', True),
            round(e.get('end', -1), 4),
            round(e.get('move', -1), 4),
        )
        for e in events
    )


def recheck(job, i, text, answer, report, attempt):
    m = job['movements'][i]
    r = report.get('ergonomics') or {}
    pending = m.get('motionRetry')
    if pending:
        if text == pending['text']:
            if not pending.get('compared') or not answer.get('keepReason'):
                raise ValueError(
                    '先试一次实质换位，再决定保留；保留需写 keepReason 说明双手怎样进入和退出。'
                )
            attempt['retainedMotion'] = answer['keepReason']
            return
        if shape(job, i, text) != shape(job, i, pending['text']):
            raise ValueError(
                '手顺专项只调整位置和顺序。沿 motionBase 保留每个起音的种类、同押数量、长按与滑轨时值。'
            )
        pending['compared'] = True
        newer = sum(1 for x in r.get('issues', []) if x['priority'])
        if newer > pending['count'] and not pending.get('worse'):
            pending['worse'] = True
            raise ValueError(
                '换位后新增复合风险，检查是否把负担转给另一只手。可重排或复交 motionBase 并附 keepReason。'
            )
        attempt['motionComparison'] = [pending['count'], newer]
        return
    hot = [x for x in r.get('issues', []) if x['priority']]
    if not hot or m.get('motionTried') or job['parts'][i]:
        return
    m['motionTried'] = True
    m['motionRetry'] = dict(text=text, count=len(hot), checks=hot[:3])
    attempt['motionRequest'] = hot[:3]
    raise ValueError(
        '手顺复测要求试排一版：'
        + ' / '.join(f"M{x['bar']} {x['evidence']}" for x in hot[:3])
        + '。以 motionBase 为底稿，其余动作保留。'
    )


def decisions(job):
    r = job.get('musicAudit', {}).get('ergonomics', {})
    return [x['id'] for x in (short(r, 8) or {}).get('checks', []) if x['priority']]


def signoff(job, answer):
    needed = decisions(job)
    response = answer.get('handReview')
    if needed and (
        not isinstance(response, dict)
        or not all(
            isinstance(response.get(k), str) and len(response[k].strip()) >= 5 for k in needed
        )
    ):
        raise ValueError(
            '请修复重点手顺，或在 handReview 对象中逐项给出具体可行的进出手：' + '、'.join(needed)
        )


GUIDE = """
手顺专项：动作要好读、好接。预排前一组释放到下一组的两手去向，长交互考虑左右起手和入口暗示，检查忙手、扫后骤返、双押转位与滑尾。保留能自然进入和退出的出张、换侧、错位与双扫。不要以零交叉、最少位移为目标，不得退回长期左右分区、机械镜像或砍配置。优先调整整组方位、接续顺序、伴手及出口。绝不靠打滑尾键借判定。
"""


def prompt(job, payload):
    stage = job['stage']
    if stage not in ('transfer', 'compose', 'adapt', 'critique', 'final'):
        return ''
    note = GUIDE
    if stage in ('compose', 'adapt', 'transfer'):
        i = job['index']
        m = job['movements'][i] if job.get('movements') else {}
        if i:
            prev = job['movements'][i - 1].get('report') or {}
            if prev.get('ergonomics', {}).get('exit'):
                payload['entryFrom'] = prev['ergonomics']['exit']
        if stage == 'transfer':
            return note + '提交完整仿写。通过参考检查后会自动求解双手，下一步按实测修正。'
        if m.get('studyMotion'):
            payload['studyMotion'] = m['studyMotion']
        if m.get('motionRetry'):
            p = m['motionRetry']
            payload.update(motionBase=p['text'], motionRisks=p['checks'])
            note += '本轮专项复排：完整提交 motionBase 的局部排键修正，保留全部时刻、同押数、音符种类和时值，尽量只动问题附近。'
            if p.get('compared'):
                note += ' 如替代方案更差，可复交 motionBase 原文并附 keepReason，说明具体进出手。'
    else:
        if stage == 'final' and decisions(job):
            payload['verifyHands'] = decisions(job)
            note += ' verifyHands 必须复核。难以自然解开就 revisit；如有意保留，finish 时另附 handReview 对象，键为所列 MOT 编号，值为一句具体进出手。'
    return (
        note
        + ' motion、studyMotion 中的 MaiPlay 为一种解法，contacts 是实际接触先后，R 为外键圈半径。priority 重点复查，低风险的有意动作应保留。'
    )
