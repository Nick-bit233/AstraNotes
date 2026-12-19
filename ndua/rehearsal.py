"""V8: an unpublished, verified whole-section imitation precedes musical adaptation."""

from collections import Counter, defaultdict
import re

from . import action_groups as groups, budget, composition, fidelity, music_review, sampling
from . import slide_start
from .storage import write

RULE = (
    '从选材起就保留滑星类型。仿写和改写均不得用别的星星类型替换、拆并或增删主参考范围内的滑轨，'
    '同头分支须保留，连接轨须保留各段形状及次序。允许整体旋转，起点、转折点、终点最多各微调一格；'
    '不可把长弧、穿心长线缩成两格短划。保留成组的接力和动作次序。'
    '先选与听到的节奏、休息、峰值相容的整段，确不合适时重选，不能靠补击或缩短路径过检。'
)
IMITATE = (
    '第一步，按目标拍速、拍号和已锁采音完整仿写主参考，交整段 Simai 底稿。'
    '源节奏只供理解分组。每个同时输入组必须按次序完整落在目标点上，不拆和弦，不删局部。'
    '可对整组伸缩节奏、调整时值；多出的目标点由真实尾音或必要伴手承接。'
    '若主音以长音为主，优先以保持或完整连接承接稀疏点。不能照搬不合拍的起音。'
    '按整组映射后的次序和布局审核，仍须完整保留形状与交接。'
)
ADAPT = (
    '第二步，基于通过的 imitation 或 workingCopies 改写整段，所有采音点仍冻结。'
    '按声部、手序和呼吸调整轻重、配合、标记与时值。不要将一组拆散为孤立片段。'
    '若需重排时序只能整体重映射到既定点；无法成立就 reselect。'
)
IMITATE_SELECTIVE = (
    '第一步，先决定整段节奏分组和出力层级，再把主参考的动作关系按顺序映射至所选点位，交整段仿写底稿。'
    '密集的节奏可成组减密，保留同时动作、交互方向、滑轨与关键接续。勿为用尽采音点增加伴手。'
)
ADAPT_SELECTIVE = (
    '第二步，以 imitation 或 workingCopies 为底稿。可重新选择计划内的起音子集，按整句手序和体力减密或恢复。'
    '保留主动作及回归的辨识点，按歌曲调整轻重、时值和配合。无法成立时 reselect。'
)
FORM = (
    '返回 action=write,text 为目标整段 Simai，仅本段，从 (BPM){分音} 开始，每行一小节，'
    '一格一个逗号，换行不计时。[d:n] 为 4*n/d 拍的滑行或保持。summary 一句。'
    '若参考不相容可 action=reselect,queries,summary。'
)


def enabled(job):
    return sampling.required(job)


def span(seg):
    return seg.get('referenceBars', [seg['fromBar'], seg['toBar']])


def part(rows, seg):
    return rows[seg['fromBar'] - 1 : seg['toBar']]


def segment_index(grid, seg, lo, hi):
    return groups.cut(grid, lo - seg['fromBar'], hi - seg['fromBar'] + 1)


def arc_distance(key):
    a, b = int(key[0]), int(key[-1])
    d = (b - a) % 8
    if key[1] == '^':
        return min(d, 8 - d)
    return (d if (a in (1, 2, 7, 8)) == (key[1] == '>') else 8 - d) or 8


def token(key):
    """MiaCode normalizes ^ into < or >. Track direction in panel coordinates."""
    if key[1] in '^<>':
        a, b = int(key[0]), int(key[-1])
        clockwise = (b - a) % 8 <= 4 if key[1] == '^' else (a in (1, 2, 7, 8)) == (key[1] == '>')
        return 'cw' if clockwise else 'ccw'
    return re.sub('[1-8]', '', key)


def profile(events):
    return dict(Counter(' '.join(token(k) for k in e['path']) for e in events if 'move' in e))


def lanes(key):
    return tuple(int(x) for x in key if x.isdigit())


def compatible(a, b, rotation):
    if len(a) != len(b):
        return False
    for x, y in zip(a, b):
        if token(x) != token(y):
            return False
        left, right = lanes(x), lanes(y)
        if len(left) != len(right) or any(
            (u + rotation - v) % 8 not in (0, 1, 7) for u, v in zip(left, right)
        ):
            return False
        if x[1] in '^<>':
            p, q = arc_distance(x), arc_distance(y)
        elif x[1] == '-':
            p, q = fidelity.gap(left[0], left[-1]), fidelity.gap(right[0], right[-1])
        else:
            continue
        if abs(p - q) > 1 or (p > 2 and q <= 2):
            return False
    return True


def topology(events):
    """Group shared branches, and compare simultaneous heads without text-order bias."""
    heads = defaultdict(lambda: defaultdict(list))
    for e in events:
        if 'move' in e:
            heads[round(e['beat'], 4)][e['p']].append(e['path'])
    return [list(heads[t].values()) for t in sorted(heads)]


def bijection(left, right, match):
    if len(left) != len(right):
        return False
    # Small same-time clusters. Augment a matching instead of enumerating permutations.
    assigned = {}

    def attach(i, seen):
        for j, x in enumerate(right):
            if j in seen or not match(left[i], x):
                continue
            seen.add(j)
            if j not in assigned or attach(assigned[j], seen):
                assigned[j] = i
                return True
        return False

    return all(attach(i, set()) for i in range(len(left)))


def check_paths(source, actual):
    a, b = topology(source), topology(actual)
    if len(a) != len(b):
        return [f'起星时刻数 {len(b)}/{len(a)}，保留同头分支和起星分组']
    viable = set(range(8))
    for i, (x, y) in enumerate(zip(a, b), 1):
        viable = {
            r
            for r in viable
            if bijection(x, y, lambda l, m: bijection(l, m, lambda p, q: compatible(p, q, r)))
        }
        if not viable:
            return [
                f'第 {i} 组起星路径或相对布局改变，参考 {x}，实际 {y}。保留类型和折点，仅微调端点'
            ]
    return []


def candidate(job, i, row):
    """Surface rhythm and source structure at selection time, without forcing more notes."""
    seg = job['plan']['segments'][i]
    source = row['events']
    options = []
    selective = sampling.flexible(job)
    starts = len({round(e['beat'], 4) for e in source if 'move' in e})
    lo, hi = span(seg)
    for offset in range(lo - seg['fromBar'], hi - seg['fromBar'] - row['bars'] + 2):
        total, required, hit, tails = sampling.reference_fit(job, i, source, offset, row['bars'])
        options.append(
            ((total >= max(1, starts)) if selective else required <= total,
             hit, 0 if selective else -abs(total - required), -offset, total, required, tails)
        )
    ok, hit, _, shift, total, required, tails = max(options)
    at = seg['fromBar'] - shift
    # Same scope as the final style meter, projected on the target timeline.
    mapped = []
    for e in source:
        scale = seg['barSeconds'] / (240 / row['bpm'])
        t = seg['start'] + (e['beat'] / 4 - shift) * seg['barSeconds']
        z = dict(e, t=t, bpm=seg['bpm'])
        for key in ('move', 'end'):
            if key in e:
                z[key] = t + (e[key] - e['t']) * scale
        mapped.append(z)
    style = budget.check_style(mapped, seg, seg['allocation'], job['controls'])
    demand = 2 * seg['allocation']['mixed'] + seg['allocation']['lead']
    return dict(
        shapes=profile(source),
        suggestedAt=at,
        insufficientStarts=row['bars'] == seg['barCount'] and starts < demand,
        targetPoints=total,
        sourceGroups=required,
        direct=hit,
        tails=tails,
        tooManyGroups=not ok,
        projectedMixed=style['mixed'],
        projectedLead=style['lead'],
    )


def save(folder, job, answer):
    """A failed study is never used as an approved draft or written to the project."""
    i = job['index']
    item = job['movements'][i]
    seg = job['plan']['segments'][i]
    g = item['groups'][0]
    trace = dict(
        turn=len(job['actions']), generation=item['generation'], proposal=answer, passed=False
    )
    item['studyAttempts'] = item.get('studyAttempts', 0) + 1
    try:
        if answer.get('action') != 'write':
            raise ValueError('先提交仿写整段 write')
        text = answer['text']
        events, entries = music_review.parse_excerpt(job, i, text)
        rows = part(job['recording']['bars'], seg)
        launch = slide_start.inspect(events, rows, job)
        grid = groups.normalize(events, seg['start'], seg['barSeconds'])
        actual = segment_index(grid, seg, *g['target'])
        ref = g['events']
        timing = sampling.check(job, events, [seg])
        selective = sampling.flexible(job)
        aligned, broken = sampling.align(ref, actual, allow_reduction=selective)
        paths = check_paths(ref, actual)
        measure = fidelity.compare(ref, aligned, g['source'][1], fidelity.STRICT, allow_reduction=selective)
        # Phase one tests inheritance. The final physical and song checks are in adaptation.
        trace.update(
            comparison=measure,
            timing=timing,
            groups=broken,
            paths=paths,
            slideStart=launch,
            warnings=music_review.panel(entries, seg['start']),
        )
        errors = (
            timing['failures'] + broken + slide_start.failures(launch) + paths + measure['failures']
        )
        for window in measure['windows']:
            errors.extend(
                f"参考第 {window['bars'][0]}–{window['bars'][1]} 小节 {e}"
                for e in window['failures']
            )
        if errors:
            raise ValueError(' / '.join(errors[:6]))
        trace['passed'] = True
        item.update(
            imitation=text,
            studyTurn=len(job['actions']),
            studyAlignment=measure['alignment'],
            studyTiming=timing['sections'],
            studyWarnings=trace['warnings'][:10],
        )
        from . import hand_review
        if hand_review.active(job):
            review = hand_review.study(job, i, text)
            trace['ergonomics'] = review
            item['studyMotion'] = hand_review.short(review, 6)
        item.pop('failedStudy', None)
        job['stage'] = 'adapt'
    except (ValueError, TypeError, KeyError) as e:
        trace['error'] = str(e)
        item['failedStudy'] = answer.get('text', '')
        raise
    finally:
        write(composition.path(folder, job, i) / f"imitate-{item['studyAttempts']:03}.json", trace)


def audit(job, events, sections):
    """Check final, revised, reused and assembled notation against the same source."""
    issues, detail = [], []
    for seg in sections:
        i = job['plan']['segments'].index(seg)
        item = job['movements'][i]
        grid = groups.normalize(events, seg['start'], seg['barSeconds'])
        for g in item['groups']:
            actual = segment_index(grid, seg, *g['target'])
            if not item.get('imitation'):
                issues.append(f"S{i+1} 缺少已通过的仿写底稿")
            failures = check_paths(g['events'], actual)
            if g.get('retimed'):
                _, broken = sampling.align(g['events'], actual, allow_reduction=sampling.flexible(job))
                failures.extend(broken)
            issues.extend(f"S{i+1} {x}" for x in failures)
            detail.append(
                dict(
                    section=i + 1,
                    source=profile(g['events']),
                    actual=profile(actual),
                    rehearsal=item.get('studyAlignment'),
                    failures=failures,
                )
            )
        for link in item.get('derived', []):
            src = link['section'] - 1
            original = job['plan']['segments'][src]
            if not job['parts'][src]:
                continue
            if original in sections:
                base = groups.normalize(events, original['start'], original['barSeconds'])
            else:
                base = job['movements'][src].get('slideEvents', [])
            prev = segment_index(base, original, *link['source'])
            dst = segment_index(grid, seg, *link['target'])
            if any('move' in e for e in prev):
                failures = check_paths(prev, dst)
                issues.extend(f"{link['id']} {x}" for x in failures)
                detail.append(
                    dict(
                        section=i + 1,
                        link=link['id'],
                        source=profile(prev),
                        actual=profile(dst),
                        failures=failures,
                    )
                )
    return dict(checks=detail, failures=issues)
