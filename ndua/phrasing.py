"""Musical form and read-only motion observations. Only the author supplies notation."""

from collections import defaultdict
import math

from . import chart


PLAN = """
Design movement before notes. Within each segment plan the phrase-level effort curve, the audible line chosen and the one deliberately dropped, both hands' trajectory and where the next phrase starts. Design the main hook and its return together. Decide which recognisable physical cue survives and which orchestration, release or lead-hand role changes. Moving a pattern up/down or mirroring it alone may feel identical. Use contrast inside phrases too. Stable grooves and literal returns can be intentional. Do not automatically make the last chorus denser.
Extend each segment with "motion":"entry, two-arm task, exit", "rhythm":"voice, omissions and pressure over time". Optionally add "returnOf":earlier 1-based segment number and "variation":"kept / changed and musical reason". In reference mode only, "studyTurns":[numbers] may select earlier study results to recall while writing.
For a multi-section song also return top-level "pair":{"a":earlier segment number,"b":later number,"keep":"shared physical or musical identity","develop":"specific difference and why"}. Choose the most important recurrence, or a contrasting pair if through-composed. These two passages will be sketched together before writing. All segment numbers start at 1. Keep entries concise in Chinese."""

REHEARSE = """Rehearse the two selected phrases together before writing the score. Read the arc and the two local acoustic windows. For each member of plan.pair, sketch one short decisive passage (roughly 1–4 bars within its section). Return {"action":"rehearse","summary":"how to recognise the hook and feel its evolution","a":{"start":"B1:1","text":"standalone Simai excerpt","exit":"hands and next event"},"b":{"start":"B5:1","text":"...","exit":"..."}}. Start each excerpt with (BPM){subdivision}, end with a trailing comma, omit E. These are playable studies, never auto-inserted. Compare what the player's arms do, what gets omitted, and where effort gives way to sustained motion or air. Keep the musical identity, explore a different use of space, a change of lead or a meaningful rhythmic reinterpretation. Consider whether the gestures still work if the panel were not split down the middle. Do not manufacture difficulty. You can instead listen with action listen, start, end, summary."""

WRITE = """
Use the arc, paired studies and actual earlier passages as material, revising freely. Read phraseEvidence as a description of the score so far, never as targets. Which musical line can be left unplayed here? Think in full physical phrases. Let an ending set up the next gesture. If prior phrases all split the panel or evenly mark subdivisions, try an alternative that serves this phrase before choosing. Preserve a recognisable gesture when music returns, then alter its role, effort, entry or release where the sound changes. State the specific musical cue and the resulting physical choice briefly."""

REVIEW = """
Compare measured phraseEvidence to the intended rhythm and motion. Read successive bars as a player. Where is the actual burst, suspension, change of hand roles or space? Look for repeated left/right confinement, uniform sampling, or a new slide shape hiding the same old motion. Name a concrete time and compare against an earlier phrase when available. Treat metrics as questions, never quotas. Repair a weak musical decision even when technical diagnostics pass. Keep purposeful repetition. When fixing a collision, first consider removing an accompaniment hit or changing the handoff rather than erasing the signature gesture."""

FINAL = """
Review both passages side by side in their final notation. Could a player identify the return or contrast without section titles? Compare evidence to the anonymous listener's reading when available. If the effect exists only in the plan, revisit a section. On finish include "formReview":"time A and B, recognisable gesture, how physical effort or rest actually develops, residual weakness or reason to retain repetition" in Chinese."""

CRITIQUE = """
All requests for evidence are plain JSON replies to AstraNotes. Do not call any client-side tools, planning functions, code execution or file access. Each listen request is limited to 150 seconds. The field completedInspections lists requests already served in this review. Do not restart the review when an attachment changes. Record a brief finding from the current observation in the summary of any subsequent request. Use hands if still missing and a stem if enabled and still missing. Once those checks and the musical comparison are available, return critique. State residual uncertainty rather than cycling through the same excerpts.
As a player without the author's notes, locate the most memorable bodily motif and its return (or absence). Find a passage that could be swapped with another without changing the feel. Listen for a change of intensity that the hands miss, or justify the restraint. Compare two concrete times using the score, not labels. Give this independent reading as "formReview" on critique, even if you find no strong motif. Do not infer emotion from counts alone."""

GUIDE = (
    'Song seconds. bars = distinct attacks per four reference beats from window start; '
    'last window may be partial. Chords count once; sustained motion can continue through rests. '
    'sameSidePairs=[same-half outer pairs,all outer pairs]; oppositeEnds=[slides ending in the '
    'other half,all paths]. Halves 1–4 / 5–8. Endpoints are not actual hand assignments. '
    'soloTaps excludes ongoing holds and stars from head through release. halfBeatIntervals '
    'counts gaps close to half a reference beat. No ideal ratios. Use hands to check a possible execution.'
)

HELP = """
Read-only musical comparison for the current notation: {"action":"phrasing","start":"B1:1","end":"B3:1","compareStart":"B3:1","compareEnd":"B5:1","summary":"question"}. The second window is optional. Each up to 32 reference bars. Read the actual score for gesture meaning. No other charts are used."""


def compare(text, first, bpm, duration, answer):
    windows = [(float(answer['start']), float(answer['end']))]
    if 'compareStart' in answer or 'compareEnd' in answer:
        windows.append((float(answer['compareStart']), float(answer['compareEnd'])))
    for a, b in windows:
        if not 0 <= a < b <= duration + .001 or b - a > 32 * 240 / bpm + .001:
            raise ValueError('请选择曲内至多 32 个参考小节')
    raw = chart.native_analysis(text, first, markers=True)
    if not raw['ok'] or raw['parse']['errors']:
        raise ValueError('请先修正谱面语法')
    return evidence(raw['markers'], windows, bpm)


def anonymous(markers, first, end, bpm):
    """Fixed reference windows reveal no author-defined section breaks."""
    span = 16 * 240 / bpm
    count = max(1, math.ceil((end - first) / span - 1e-8))
    return evidence(markers, [(first + i * span, min(end, first + (i + 1) * span))
                              for i in range(count)], bpm)


def hand_roles(report):
    """Only directly assigned outer starts, not slides, indirect demands or carried strokes."""
    assigned = []
    for row in report['rows']:
        if (row['kind'] not in ('tap', 'hold', 'star') or row.get('carried')
                or row['hand'] not in ('L', 'R') or str(row['pad']) not in tuple('12345678')):
            continue
        assigned.append((row['start'], row['hand'], int(row['pad'])))
    other = [[round(t, 4), hand, pad] for t, hand, pad in assigned if (hand == 'L') == (pad <= 4)]
    return dict(assignedOuterStarts=len(assigned), oppositeHalf=len(other), examples=other[:8],
                caveat='One possible assignment; [seconds,hand,pad]. No target. Excludes slide motion.')


def describe(markers, start, end, bpm):
    """Analyse existing MiaCode markers. Include held objects carried into the window."""
    if not (0 <= start < end and math.isfinite(end) and 0 < bpm <= 1000):
        raise ValueError('无效的乐句范围或拍速')
    step = 240 / bpm
    eps = 0.00002
    n = max(1, math.ceil((end - start - eps) / step))
    if n > 4096:
        raise ValueError('乐句范围过长')
    bins = [0] * n
    groups = defaultdict(list)
    busy = -1
    for m in markers:
        t = m['second']
        if t < start - eps:
            busy = max(busy, m['end_second'])
        elif t < end - eps:
            groups[round(t, 6)].append(m)
    pairs = split = paths = across = lone = holds = touches = 0
    times = []
    for t, group in sorted(groups.items()):
        heads = []
        for m in group:
            kind = m['type']
            if kind in ('slide', 'wifi'):
                paths += 1
                across += (m['lane'] <= 4) != (m['end_lane'] <= 4)
                if not m['has_head_star']:
                    continue
            heads.append(m)
            holds += kind in ('hold', 'touch_hold')
            touches += kind in ('touch', 'touch_hold')
        if heads:
            times.append(t)
            bins[max(0, min(n - 1, int((t - start + eps) / step)))] += 1
            lone += len(group) == 1 and heads[0]['type'] == 'tap' and busy <= t + eps
            if len(heads) == 2 and all(m['type'] in ('tap', 'hold', 'slide', 'wifi') for m in heads):
                pairs += 1
                split += (heads[0]['lane'] <= 4) != (heads[1]['lane'] <= 4)
        busy = max(busy, max(m['end_second'] for m in group))
    gaps = [b - a for a, b in zip(times, times[1:])]
    return dict(
        window=[round(start, 5), round(end, 5)], bars=bins, attacks=len(times),
        sameSidePairs=[pairs - split, pairs], oppositeEnds=[across, paths],
        soloTaps=lone, holds=holds, touches=touches,
        halfBeatIntervals=sum(abs(t * bpm / 60 - .5) < .005 for t in gaps),
    )


def evidence(markers, windows, bpm):
    return dict(guide=GUIDE, bpm=bpm, windows=[describe(markers, a, b, bpm) for a, b in windows])


def validate_arc(arc, duration):
    if not isinstance(arc, list) or not arc:
        raise ValueError('请先提交 arc，说明乐句、身体动作和舍弃的声部')
    for row in arc:
        if not (isinstance(row, dict) and 0 <= float(row.get('start', -1))
                < float(row.get('end', -1)) <= duration + .1
                and all(isinstance(row.get(k), str) and row[k].strip()
                        for k in ('cue', 'feeling', 'body', 'omit'))):
            raise ValueError('每段 arc 需有曲内 start、end 秒数及 cue、feeling、body、omit 四项文字')


def validate_plan(plan):
    parts = plan['segments']
    for i, part in enumerate(parts, 1):
        for field in ('motion', 'rhythm'):
            if not isinstance(part.get(field), str) or not part[field].strip():
                raise ValueError(f'第 {i} 段缺少 {field}，请补充双手动作和采音取舍')
        prior = part.get('returnOf')
        if prior is not None and not (
            type(prior) is int and 1 <= prior < i and str(part.get('variation') or '').strip()
        ):
            raise ValueError('returnOf 应指向本段之前的段号，且需给出 variation')
    pair = plan.get('pair')
    if len(parts) == 1 and pair is None:
        return
    if not (isinstance(pair, dict) and type(pair.get('a')) is int
            and type(pair.get('b')) is int and 1 <= pair['a'] < pair['b'] <= len(parts)
            and all(isinstance(pair.get(k), str) and pair[k].strip() for k in ('keep', 'develop'))):
        raise ValueError('请指定 pair 的 a、b 段号（从 1 开始，a < b）和 keep、develop')


def studies(plan, answer):
    if answer.get('action') != 'rehearse' or not str(answer.get('summary') or '').strip():
        raise ValueError('请返回 rehearse 及两个短句')
    result = dict(summary=str(answer['summary'])[:600])
    for name in ('a', 'b'):
        number = plan['pair'][name]
        part = plan['segments'][number - 1]
        study = answer[name]
        text, start = study['text'], float(study['start'])
        if not isinstance(text, str) or not 0 < len(text) <= 1600:
            raise ValueError('试写只需短句，请提供简短 Simai 文本')
        if not float(part['start']) - .001 <= start < float(part['end']):
            raise ValueError(f'{name} 起点需在第 {number} 段内')
        clock = chart.timing(text, start, final=False)
        if clock['errors'] or clock['end'] > float(part['end']) + .05:
            raise ValueError(f"{name} 段试写时间或语法需调整 {clock['errors'][:2]}，末尾 {clock['end']}")
        raw = chart.native_analysis(text, start, markers=True)
        if not raw['ok'] or raw['parse']['errors']:
            raise ValueError(f"{name} 试写解析错误 {raw['parse']['errors'][:2]}")
        result[name] = dict(section=number, start=start, text=text, exit=str(study['exit'])[:240],
                            observed=describe(raw['markers'], start, clock['end'], float(plan['bpm'])),
                            panelIssues=len(raw['visible_panel_entries']))
    return result
