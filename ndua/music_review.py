"""Measure the actual score against the recording. No reference score enters these checks."""

from collections import Counter
from bisect import bisect_right
import re

from . import chart, configuration, fidelity, songform, transfer, maiplay
from . import arranger, budget, slide_start

KINDS = dict(
    SlideTooFast='内无', SlideHeadTap='外无', TapOnSlide='撞尾', MultiTouch='多押', Overlap='叠键'
)


def panel(entries, offset=0):
    return [
        dict(
            id=f'M{n}',
            kind=e['kind'],
            label=KINDS.get(e['kind'], '未知'),
            second=round(offset + e['occurrence_second'], 6),
            static=e['is_static'],
            blocking=e['kind'] in ('MultiTouch', 'TapOnSlide'),
            detail=e['detail'],
        )
        for n, e in enumerate(entries, 1)
    ]


def markings(text, offset, rows):
    """MuriDump's head flags omit some touch, tap and slide-body attributes."""
    starts = [r['start'] for r in rows]
    out = []
    for t, _, cell in chart.timing(text, offset, text.strip().endswith('E'))['events']:
        n = bisect_right(starts, t + 0.00002) - 1
        if n < 0:
            continue
        row = rows[n]
        slot = max(0, min(15, round((t - row['start']) * 16 / row['seconds'])))
        for token in re.split(r'[/\x60]', cell):
            marks = {
                name: token.count(key)
                for key, name in [('x', 'EX'), ('b', 'BREAK'), ('f', '烟花')]
                if key in token
            }
            if marks:
                out.append(
                    dict(
                        bar=row['bar'],
                        second=round(t, 5),
                        token=token,
                        marks=marks,
                        attackStrength=row['onsets'][slot],
                    )
                )
    return out


def check_risks(warnings, answer):
    reasons = answer.get('riskReview', {})
    for w in warnings:
        title = f"{w['id']} {w['second']:.4f}s {w['label']}"
        if w['blocking']:
            raise ValueError(title + ' 必须修改并重新检测，不能用模拟满判或文字说明放行')
        if (
            not isinstance(reasons, dict)
            or not isinstance(reasons.get(w['id']), str)
            or not reasons[w['id']].strip()
        ):
            raise ValueError(title + ' 请修正或在 riskReview 按编号说明手序与保留理由')


def windows(events, rows, hands):
    """Separate isolated gestures from persistent habits in overlapping measures."""
    if not rows:
        return [], []
    hits = []
    n = len(rows)
    spans = {(0, n)}
    for width in (4, 8):
        spans.update((i, i + width) for i in range(n - width + 1))
    for a, b in sorted(spans):
        begin = rows[a]['start'] - 0.00002
        end = rows[b - 1]['start'] + rows[b - 1]['seconds'] - 0.00002
        notes = [x for x in events if begin <= x['t'] < end]
        strokes = [o for t, o in hands if begin <= t < end]
        p = fidelity.profile(notes)
        labels = fidelity.habits(p, strokes)
        dense = p['roles']['起音时刻'] >= max(14, 3 * (b - a))
        # A stationary string of taps can evade both the chord and alternating tests.
        if (
            dense
            and p['moves']
            and p['repeats'] >= 0.85 * p['moves']
            and not p['traces']
            and not p['roles']['长按锁手']
        ):
            labels.append('长期原位填充')
        if (
            b - a >= 8
            and dense
            and not p['pairs']
            and set(p['kinds']) == {'tap'}
            and len({x['p'] for x in notes}) <= 2
        ):
            labels.append('长期双键散点填充')
        for label in labels:
            # A hand solver by itself is only one solution. Corroborate its estimate.
            certain = (
                label != '模拟手序固定分区'
                or len(labels) > 1
                or (p['switches'] >= 10 and not p['cross'] and p['pairs'] == p['split'])
            )
            activeBars = {int((x['t'] - begin) / (end - begin) * (b - a)) for x in notes}
            sustained = (
                b - a >= 4
                and len(activeBars) >= 4
                and (dense or p['pairs'] >= 8 or p['traces'] >= 6)
            )
            if label == '中线镜像双押':
                # A few mirrored accents amid real handovers do not imply a split chart.
                certain = p['mirror'] * 2 >= p['roles']['起音时刻'] and p['cross'] < 2
            hits.append(
                dict(
                    bars=[rows[a]['bar'], rows[b - 1]['bar']],
                    label=label,
                    blocking=certain
                    and sustained
                    and (
                        b - a >= 8
                        or label in ('中线镜像双押', '中线镜像轮答', '单点机械交替', '长期原位填充')
                    ),
                    spatial=fidelity.spatial(p),
                    opposite=[sum(strokes), len(strokes)],
                )
            )
    # Collapse repeated hits into their most actionable windows.
    result = []
    for h in sorted(hits, key=lambda x: (not x['blocking'], x['bars'][1] - x['bars'][0])):
        if any(
            x['label'] == h['label']
            and x['bars'][0] <= h['bars'][1]
            and x['bars'][1] >= h['bars'][0]
            for x in result
        ):
            continue
        result.append(h)
    failures = [
        f"第 {h['bars'][0]}–{h['bars'][1]} 小节 {h['label']}" for h in result if h['blocking']
    ]
    return result, failures


def assess(job, events, text, entries, sections, offset=0, *, whole=False):
    # MaiPlay returns times projected on the plan's nominal quarter beat. Convert back
    # to seconds so a subsequent tempo change never shifts the analysis windows.
    detail = {}
    hand, engine = transfer.hands(text, job, detail)
    hands = [(offset + t * 60 / job['plan']['bpm'], o) for t, o in hand]
    first, last = sections[0]['fromBar'], sections[-1]['toBar']
    raw = job['recording']['bars']
    rows = (
        raw[first - 1 : last]
        if raw
        else [
            dict(bar=n, start=t, seconds=step, onsets=[0] * 16, accents=0, energy=0)
            for n, t, step in songform.grid(job['plan'])
            if first <= n <= last
        ]
    )
    habits, fail = windows(events, rows, hands)
    warnings = panel(entries, offset)
    fail.extend(f"{w['id']} {w['label']} {w['second']}s" for w in warnings if w['blocking'])
    obs = songform.counts(events, rows)
    marked = markings(text, offset, rows)
    for bar in obs:
        totals = Counter()
        for x in marked:
            if x['bar'] == bar['bar']:
                totals.update(x['marks'])
        bar['marks'] = dict(totals)
    questions = songform.questions(rows, obs, job['recording']['returns']) if raw else []
    if raw:
        for start in range(0, len(rows) - 7, 4):
            block = obs[start : start + 8]
            if (
                all(
                    not any(b[k] for k in ('doubles', 'slides', 'holds', 'touches', 'carry'))
                    for b in block
                )
                and sum(b['attacks'] for b in block) >= 24
            ):
                questions.append(
                    dict(
                        kind='motion',
                        bars=[block[0]['bar'], block[-1]['bar']],
                        reason='连续八小节仅有单点。核实手路与主旋律是否仍有辨识度，检查有无退回填充',
                    )
                )
    # A sustained decay may still justify one musical event. Digital silence cannot
    # justify a filler run. Retain long tails that began before the silence.
    if raw:
        for row, count in zip(rows, obs):
            if row['energy'] == 0 and max(row['onsets']) <= 1 and count['attacks'] >= 2:
                fail.append(f"第 {row['bar']} 小节静音中仍有多个起音")
    p = fidelity.profile(events)
    extra = {}
    if budget.enabled(job):
        extra['v6'] = arranger.audit(job, events, sections, whole)
        if job.get('arrangementVersion') in (7, 8, 9, 10):
            from . import axes
            extra['axes'] = axes.audit(job, events, sections)
            extra['slideStart'] = slide_start.inspect(events, rows, job)
            fail.extend(slide_start.failures(extra['slideStart']))
        if job.get('arrangementVersion') in (8, 9, 10):
            from . import rehearsal, sampling, action_groups
            extra['routeAudit'] = rehearsal.audit(job, events, sections)
            fail.extend(extra['routeAudit']['failures'])
            extra['timing']=sampling.check(job,events,sections,whole)
            fail.extend(extra['timing']['failures'])
            if not whole:
                extra['releaseTimes']=sampling.times(events)[1]
            if not whole:
                extra['slideEvents'] = action_groups.normalize(
                    [x for x in events if 'move' in x], sections[0]['start'], sections[0]['barSeconds'])
        fail.extend(extra['v6']['failures'])
        from . import hand_review
        if engine.startswith('MaiPlay'):
            motion_plan = maiplay._plan(text, 0)
            if hand_review.active(job):
                extra['ergonomics'] = hand_review.measure(job, motion_plan, sections, offset)
            extra['handLoad'] = budget.hand_load(motion_plan, offset)
            if whole:
                extra['v6']['pressure']['hands'] = extra['handLoad']
        elif hand_review.active(job):
            extra['ergonomics'] = dict(status='unavailable', reason=engine)
    return dict(
        **extra,
        passed=not fail,
        failures=fail,
        questions=questions,
        observed=obs,
        habits=habits,
        warnings=warnings,
        engine=engine,
        simulation=detail,
        roles=dict(p['roles']),
        spatial=fidelity.spatial(p),
        opposite=[sum(o for t, o in hands), len(hands)],
        markings=marked,
    )


def parse_excerpt(job, i, text):
    seg = job['plan']['segments'][i]
    if not isinstance(text, str) or not re.match(r'^\s*\([0-9.]+\)\s*\{\d+\}', text):
        raise ValueError('每段请从 (BPM){分音} 开始')
    last = i == len(job['parts']) - 1
    clock = chart.timing(text, 0, final=last)
    if clock['errors']:
        raise ValueError(' / '.join(clock['errors'][:4]))
    if any(abs(b[2] - seg['bpm']) > 0.001 for b in chart.beat_map(text)):
        raise ValueError('本段拍速与乐段计划不同，变速点需独立成段')
    if abs(clock['end'] - (seg['end'] - seg['start'])) > 0.001:
        raise ValueError(
            f"按 {seg['meter']} 每小节 {seg['beats']} 个四分音符，"
            f"需要 {seg['barCount']} 小节，实际 {clock['end']/seg['barSeconds']:.5f} 小节"
        )
    raw = chart.native_analysis(text, 0, markers=True)
    if not raw['ok'] or raw['parse']['errors'] or not raw.get('markers'):
        raise ValueError('MiaCode 段落解析失败 ' + str(raw['parse']['errors'][:3]))
    events = configuration.events_from(raw['markers'], text, 0)
    for x in events:
        for key in ('t', 'end', 'move'):
            if key in x:
                x[key] += seg['start']
    if last and any(x.get('end', x['t']) > seg['end'] + 0.001 for x in events):
        raise ValueError('最后一个动作须在终止前收束')
    return events, raw['visible_panel_entries']


def excerpt(job, i, text):
    seg = job['plan']['segments'][i]
    events, entries = parse_excerpt(job, i, text)
    return assess(job, events, text, entries, [seg], seg['start'])


def assembled(job, state, markers, check):
    if not markers or check['errors'] or not check.get('muri'):
        return dict(
            passed=False,
            failures=['请先修正语法并取得整谱解析记录'],
            warnings=[],
            questions=[],
            habits=[],
            observed=[],
        )
    events = configuration.events_from(markers, state['simai'], float(state['first']))
    r = assess(
        job, events, state['simai'], [], job['plan']['segments'], float(state['first']), whole=True
    )
    r['warnings'] = panel(check['muri'].get('entries', []))
    if budget.enabled(job):
        r['failures'].extend(
            '独审退回 ' + x['id'] + ' ' + x['finding'] for x in job.get('groupRepairs', [])
        )
    if len(r['warnings']) != check['muri']['static'] + check['muri']['dynamic']:
        r['failures'].append('未取得完整的 MiaCode 分类记录')
    r['failures'].extend(
        f"{w['id']} {w['label']} {w['second']}s" for w in r['warnings'] if w['blocking']
    )
    r.update(passed=not r['failures'], revision=job.get('revision'))
    return r
