"""Open-ended decisions for new automatic drafts. Never used by the chat editor."""

import math
import random

from . import arrangement


def active(job):
    return job.get('arrangementVersion') == 3 and job.get('sectionCount') is not None


def overview(evidence):
    """Default to phrasing alone; the full measurements remain available on demand."""
    return dict(bpm=evidence['bpm'], guide='每四个参考拍的起音次数。同押计一次，末窗可能不足四拍。',
                windows=[{k: row[k] for k in ('window', 'bars', 'attacks')}
                         for row in evidence['windows']])


AUTHOR = """
Follow the user's explicit brief and latest feedback first. They override creative defaults,
previous plans and any reference. Treat material, past decisions and measurements as evidence.
Do not optimize a style score, fill a quota, or change something just to appear varied.
Choose what a player should recognise in this recording. Keep the connection to that sound
through drafting and revision. You may use a musical idea which has no catalogue name."""

OBSERVE = """Listen before deciding on notation. Identify the changing character of this recording
and audible evidence for that reading. No configuration selection yet. Return one JSON object with
action understand, bpm, first, summary, observations (uncertainties included), and arc, an array of
{start,end,cue,feeling,body,omit}. Use song seconds and concise descriptions of the intended experience.
You may instead request action listen with start, end and summary."""

FORM = """Plan a small number of major sections according to what you hear. sectionCount is guidance,
not a limit. Decide what to bring forward and what the player should feel before considering any
specific technique. Do not name configurations, choose examples, or write notes. Return action plan,
level, bpm, first, summary and segments. Each segment needs name, intent (one short phrase in your
own words grounded in the recording), and contiguous start and end seconds from first to musical
end, or inclusive 1-based fromBar and toBar in reference 4/4. Allow room inside each nonfinal
section for its transition. For multiple sections identify pair {a,b}, two 1-based section numbers
a<b with a meaningful musical relationship to explore together. You may request listen."""

TONE = """For each requested section, start from its musical intent. Decide on a physical idea in your
own words. The vocabulary is an unordered index of optional ingredients, not a style menu. Combine
any relevant labels or leave tags empty when you have a better idea. No preference for the first
labels or for using more labels. Frame only the concrete design questions this particular idea needs.
Do not answer them yet. Do not impose the same questions on unrelated passages. Preserve deliberate
recurrences. If retuning, change the underlying idea in response to the identified problem.
Return action tone, a brief summary and choices. Each choice needs section (1-based), idea (short
phrase), tags (array of exact vocabulary names, possibly empty), questions (a short array of your
own questions), and bridgeBars (1 or 2 at the end of this section, 0 on the last). Optionally add
returnOf, an earlier section number. No prose essay or Simai. You may request listen."""

DESIGN = """Answer each section's own questions with concrete, testable decisions tied to audible
events. Respect the brief and section intent. Consider how the idea develops across the whole
section and how its end leads into the next one. There is no mandatory technique. If candidates
are provided, select only what serves these decisions. Use none, one or combine several; do not
copy a phrase. The listing order is not a preference. For each selection describe exactly what
relationship you want to adapt. You may inspect candidates first using the read-only tools.
Return action design, summary and designs. Each design needs section, answers (one short string
per question, in order), handoff (a concise physical transition or ending) and references (array
of {clip,adaptation} from that section's candidates, or []). For a return include variation in
your own words, including what intentionally stays the same. Optional studyTurns are prior successful
study calls. No notation yet. You can instead request listen or retone."""

REHEARSE = """Rehearse the two selected musical ideas together. Compare how they feel in performance.
Return action rehearse with a short summary and a and b. For each give start (Bbar:beat within
its section), text (a short independent Simai study beginning with BPM and subdivision and ending
in a comma, no E), and exit (how to continue). These are studies only. You may instead request listen."""

WRITE = """Use the selected idea and your answers as the starting point for this section. Ground the
notation in the actual excerpt. Preserve the user's instructions and the intended sense of effort,
including deliberate simplicity or repetition. Develop the idea through the section and check its
entry and exit against neighbouring sections. Use only the aspects you chose from references.
If the direction itself no longer works, request retone instead of drifting away silently."""

REVIEW = """Read this draft against the questions you set yourself. Check the sound and notation in
the core separately from the transition. Detector labels are approximate; identify what the player
actually does. On accept include anchors, an array of {decision,bar,second,cue} pointing into the
current core (1-based answer and local bar numbers, actual song second from attackSeconds or omit
second for an empty bar, concise audible and physical evidence). Cover each answer, both halves and
each eight-bar block. Include handoff describing the actual transition or ending. If detector
observations are misleading, include exceptions identifying the passage and reason. For every selected
reference include referenceUse as an array of {clip,adaptation} describing the actual transfer.
For a failed decision, revise or retone."""

FINAL = """Compare the finished score to the brief and each section's own musical intent. Find any
passages which feel interchangeable without a musical reason. Could the same choices be transplanted
to a different song unchanged? Use times and actual movements. Address independent feedback if present.
On finish include formReview describing what succeeded and what remains uncertain."""

CRITIQUE = """Independently identify what ties this score to this particular recording. Name two moments
you can distinguish from the physical experience alone, or explain what is interchangeable and whether
that serves the music. State assumptions. Return this reading in formReview. completedInspections lists
checks already served. Do not restart them after an attachment changes. Use only AstraNotes JSON actions."""

RETONE = """
To rethink a whole section, return action retone with section (1-based) and summary (the specific
problem). The time grid and written text are preserved while the selected direction is reconsidered."""


def vocabulary(job):
    """A per-task permutation reduces persistent presentation order without changing the labels."""
    rng = random.Random(job['selectionSeed'])
    grouped = {}
    for label, group in arrangement.tags().items():
        grouped.setdefault(group, []).append(label)
    keys = list(grouped)
    rng.shuffle(keys)
    for labels in grouped.values():
        rng.shuffle(labels)
    return {k: grouped[k] for k in keys}


def sentence(value, label, limit=320):
    if not isinstance(value, str) or not value.strip() or len(value) > limit:
        raise ValueError(f'{label} 需要 1–{limit} 字的简短说明')
    return value.strip()


def form(plan):
    plan['summary'] = sentence(plan.get('summary'), '全曲意图', 800)
    parts = plan['segments']
    for p in parts:
        p['intent'] = sentence(p['intent'], '音乐意图')
    if len(parts) == 1:
        plan.pop('pair', None)
        return
    pair = plan.get('pair')
    if (not isinstance(pair, dict) or any(type(pair.get(k)) is not int for k in ('a', 'b'))
            or not 1 <= pair['a'] < pair['b'] <= len(parts)):
        raise ValueError('pair 应为两处相互呼应或对照的段号，a < b')
    plan['pair'] = dict(a=pair['a'], b=pair['b'])
    if any(float(p['end']) - float(p['start']) <= 240 / float(plan['bpm']) + .00001
           for p in parts[:-1]):
        raise ValueError('请将不足以安排主体和交接的过短乐句并入相邻段落')


def rows(job, answer, action, field):
    expected = arrangement.requested(job)
    data = answer.get(field)
    if (answer.get('action') != action or not isinstance(data, list)
            or any(not isinstance(row, dict) or type(row.get('section')) is not int for row in data)
            or sorted(row['section'] for row in data) != expected):
        raise ValueError(f'{action} 需为 {expected} 各返回一次选择')
    return sorted(data, key=lambda row: row['section'])


def choices(job, answer):
    result = {}
    parts = job['plan']['segments']
    for row in rows(job, answer, 'tone', 'choices'):
        n = row['section']
        seg = parts[n - 1]
        idea = sentence(row.get('idea'), '动作构思')
        tags = row.get('tags', [])
        if not isinstance(tags, list) or any(not isinstance(t, str) or t not in arrangement.tags() for t in tags):
            raise ValueError('tags 只能包含词表中的标签。自创构思请写在 idea 中，tags 可为空')
        tags = list(dict.fromkeys(tags))
        questions = row.get('questions')
        if not isinstance(questions, list) or not questions:
            raise ValueError(f'请为第 {n} 段提出值得解决的具体问题')
        questions = [sentence(q, '问题') for q in questions]
        prior = row.get('returnOf', 0)
        if type(prior) is not int or not 0 <= prior < n:
            raise ValueError('returnOf 需引用先前的段落')
        bars = row.get('bridgeBars')
        if (type(bars) is not int or bars not in ((0,) if n == len(parts) else (1, 2))
                or float(seg['end']) - float(seg['start']) <= bars * 240 / float(job['plan']['bpm']) + .00001):
            raise ValueError('末段用 0，其他段预留 1–2 小节，不能占满主体')
        old = seg.get('tone', {})
        if job.get('retuning') and (old.get('idea'), old.get('tags'), old.get('questions')) == (
                idea, tags, questions):
            raise ValueError('重新定调应改变原构思、所选素材或设计问题')
        result[str(n)] = dict(section=n, idea=idea, tags=tags, questions=questions,
                              bridgeBars=bars, returnOf=prior)
    return result


def references(values, allowed):
    if not isinstance(values, list):
        raise ValueError('references 应为数组，可以留空')
    chosen = {}
    for entry in values:
        clip = entry.get('clip') if isinstance(entry, dict) else None
        if type(clip) is not int or clip not in allowed or clip in chosen:
            raise ValueError('只能选取本段实际提供的不同片段')
        chosen[clip] = sentence(entry.get('adaptation'), '参考关系')
    return chosen


def designs(job, answer, offers):
    result = {}
    for row in rows(job, answer, 'design', 'designs'):
        key = str(row['section'])
        choice = job['directions'][key]
        answers = row.get('answers')
        if not isinstance(answers, list) or len(answers) != len(choice['questions']):
            raise ValueError(f'第 {key} 段需按顺序回答自己的每个问题')
        selected = references(row.get('references', []), {x['clip'] for x in offers.get(key, [])})
        turns = row.get('studyTurns', [])
        result[key] = dict(choice, answers=[sentence(a, '具体决定') for a in answers],
                           handoff=sentence(row.get('handoff'), '交接'),
                           references=[dict(clip=k, adaptation=v) for k, v in selected.items()],
                           variation=sentence(row.get('variation'), '回归处理') if choice['returnOf'] else '',
                           studyTurns=[x for x in turns if type(x) is int and x > 0][:8 if job.get('officialOnly') else 2]
                           if isinstance(turns, list) else [])
    return result


def apply(job, designs):
    for key, choice in designs.items():
        part = job['plan']['segments'][int(key) - 1]
        part.update(tone=choice, returnOf=choice['returnOf'], variation=choice['variation'],
                    studyTurns=choice['studyTurns'],
                    bridgeStart=round(float(part['end']) - choice['bridgeBars'] * 240 /
                                      float(job['plan']['bpm']), 6))


def validate_accept(answer, report, choice):
    if not report:
        raise ValueError('需要当前版本的配置测量')
    sentence(answer.get('handoff'), '实际交接', 800)
    anchors = answer.get('anchors')
    if not isinstance(anchors, list) or not anchors:
        raise ValueError('请在 anchors 中核对实际实现')
    covered, bars = set(), set()
    count, n = len(choice['answers']), report['coreBars']
    for anchor in anchors:
        decision = anchor.get('decision') if isinstance(anchor, dict) else None
        if type(decision) is not int or not 1 <= decision <= count:
            raise ValueError('decision 需指向本段实际决定的序号')
        bar, t = anchor.get('bar'), anchor.get('second')
        if type(bar) is not int or not 1 <= bar <= n:
            raise ValueError('请用本段主体的局部小节号，过门另计')
        times = report['attackSeconds'][bar-1]
        if times and (type(t) not in (int, float) or not math.isfinite(t) or
                      not any(abs(t - v) <= .025 for v in times)):
            raise ValueError(f'第 {bar} 小节需引用实际起音秒数')
        sentence(anchor.get('cue'), '实际音乐与动作依据', 600)
        covered.add(decision)
        bars.add(bar)
    if len(covered) != count:
        raise ValueError('请逐一核对自己选定的各项决定')
    if (n >= 2 and not min(bars) <= n // 2 < max(bars)) or len({(b-1)//8 for b in bars}) < math.ceil(n/8):
        raise ValueError('请覆盖主段前后半部和每个八小节窗口')
    if report['review']:
        sentence(answer.get('exceptions'), '请说明检测差异的具体位置与保留依据，或修订', 1000)
    requested = {v['clip'] for v in choice['references']}
    if set(references(answer.get('referenceUse', []), requested)) != requested:
        raise ValueError('请逐一核对自主选中的参考')
