"""Music-led autonomous drafting. References inform choreography, never set a note budget."""

import math
from . import chart, learning, music_review, repertoire, segments, songform, transfer
from . import arranger, action_groups, budget
from .storage import required, write

PLAN = """Map the actual recording before looking at notation. Let the musical form determine the
sections. Prefer at least 16 bars where natural, with shorter passages for real changes or breaks.
There is no time quota or section count target. Keep a continuous phrase together. Separate actual
tempo or meter changes, count bars in the local meter. Identify repeated vocal lines even within a
section, entrances, accents, builds, cutoffs and decay. Check suggestedReturns against the audio.
Return JSON action plan, summary, level, bpm (quarter-note pulse), first (seconds), segments with
name, intent (sound, intended motion and effort), inclusive fromBar,toBar starting at 1, optional
bpm and meter (default 4/4). No source selection yet. Return returns as a list of
{firstBar,againBar,bars,cue} with actual phrase relationships. End after the musical release, omit
silence. No notation yet. You can request listen with start,end and summary."""

SEARCH = """Use the supplied catalogue facets, not a fixed design menu. Queries can combine tags,
genre (game category), version (chart edition or abbreviation), designer, artist, title, type,
difficulty, level, preferred bpm, optional tolerance in BPM, bars (source length, default up to 8),
sort, limit (default 8, maximum 12) and offset. Text filters can be arrays of alternatives.
An empty object browses near the local tempo. True old editions 真/超/檄 require eraReason within
the query, citing an explicit user request or the specific musical reason that warrants that era.
Use user-specified designers and other explicit preferences first. No target-song references."""

SELECT = """Compare the passages to the actual phrase map. Pick one or, when musically useful, two or
three complementary references. They need not span the section. Return action select, summary and
uses: an array of {pick, borrow, ranges}. Use an offered id, explain the physical relationship and
give one or more [startBar,endBar] inclusive ranges in the target song's global bar numbers.
Ranges may overlap, recur, or leave gaps. The music may call for silence or an original answer.
Use reviewAgain true only for one more comparison of this pool. To change search or page, use
action search with searches and summary. Listen with start,end,summary as needed."""

MARKS = """Place, move, add or remove EX, BREAK (including slide heads and traces) and touch fireworks
freely. Decide their weight, emphasis, emotional colour, forgiveness and difficulty on this song.
Do not inherit decorations merely because the source used them. Marking-only revisions are valid."""

COMPOSE = """Compose one playable section directly for the target music. Reuse the selected physical
relationships, rotate, reflect, combine, repeat smaller cells, change timing or simplify where the
recording thins. Follow the actual melody and rhythmic grouping above any borrowed notation.
For matching vocal phrases let the listener recognise the earlier rhythm and motion, with audible
reasons for variation. Sustain a build across internal subphrases. Do not add hits on empty decays.
Never let a long phrase collapse into mechanical mirrored ladders, parked halves or sparse filler.
Check moves at every phrase boundary. Read previous and returning material in scoreSoFar. On
revision start from currentText and protect previously fixed details. Return JSON action write,
summary, text (complete standalone Simai starting with the section BPM and subdivision), and
musicEvidence: [{bar,cue,decision}] using global target bar numbers. Explain meaningful decisions
including changes of accent and movement. Keep exact section duration. Commas advance cells.
If the material is wrong, use action reselect with searches and summary to replace it. Optional
listen with start,end,summary. All times in seconds refer to the target recording except source data."""

LAYOUT = """Before retrieving any chart, design the whole song at phrase resolution. Listen to the
recording and use the real measure timeline, not a regular time interval. Within each section mark
exact boundaries wherever musical behaviour changes. Describe each phrase's distinctive character
in your own words. Decide which line to follow and leave out, how both hands enter, develop and
release, how accents, physical effort and silence develop, and what to borrow, transform, repeat
or invent. Revisit the timing of any likely return, including two phrases in the same section.
For each L id give a short specific plan for their shared rhythmic/physical identity, how the
second differs and why, or dismiss the proposed link with audible evidence. Numerical hints are
uncertain, never mandatory design labels. No notation yet. Only after those decisions specify
searches for each section. Return action layout, summary, sections (one per planned section, in
order) with phrases [{fromBar,toBar,cue,character,approach}] and searches. Phrases use inclusive
global bar numbers and cover each section exactly once. relationships is an object keyed by L id.
Optional action listen with absolute start,end,summary."""

JOIN = """Check actual scoreSoFar on both sides of this section. Review outgoing gestures, motion
between hands and releases. Return action keep and summary, or write with full section text, summary
and changes only in editableBars (global numbers). For body edits use revisit with section and summary.
Set reselect true and supply searches on revisit to replace this section's sources and rewrite.
Preserve local BPM, meter, duration and the E convention. You may listen using start,end,summary."""

REVIEW = """Check musicAudit against real score, recording, stems when available and playback.
Review sampling, sustained motion, accents and progression across each indicated phrase. The
return comparison rows contain counts of attacks, outer pairs, traces, holds and touches. These
are listening prompts, never instructions to add notes. For each question id give issueReview
as an object keyed by id with the specific heard cue and decision. If it is a false alarm state why.
Use riskReview keyed by every applicable warning id with hand sequence and justification for retained
inner/outer or overlap warnings. MultiTouch and TapOnSlide must be repaired, even if simulated well.
Write or patch only editableBars. Use revisit for the body, section (1-based), summary giving the
musical/technical problem and proposed fix. Optional reselect true and searches on revisit will
exclude the attempted windows. Check all marked accents and forgiveness against local demands."""

FINAL = """Review form, repeated phrases, sampling, breathing, effort curve, decoration and Muri
across the entire song. Propose one or two concrete local improvements and use revisit for a
genuine weakness before finishing. When the first draft already resolves all concerns, you may
retain it after checking one or two actual alternatives via repairOptions [{section,proposal,
reasonToKeep}] with specific evidence. Do not manufacture an edit. Recheck changed material in context, retaining
prior fixes. Do not reopen settled aesthetic choices just for variety. On finish include formReview,
samplingReview and accentReview, each with actual moments and your verdict. Report residual risks.
Unresolved technical blockers always require repair."""

PEER = """Assess the current music and notation independently, especially melodic returns, builds,
weak or silent passages, mark placement and difficulty. Distinguish physical blockers from intentional
inner/outer timing. Give one or two prioritised, timed improvement proposals in findings if warranted.
Do not assume a fixed number of sections or fixed meter. Use the supplied actual measure timeline."""


def active(job):
    return job.get('arrangementVersion') in (5, 6, 7, 8, 9, 10)


def catalog(folder):
    return repertoire.menu(folder.parent / 'knowledge')


def init(folder, job):
    gen = max((x['generation'] for x in job.get('movements', [])), default=-1) + 1
    job.update(
        movements=[dict(generation=gen, attempted=[], rounds=0, attempts={}) for _ in job['parts']],
        stage='layout',
        accepted=[],
        whole=False,
        repairs=[],
    )
    for k in (
        'musicAudit',
        'peerReport',
        'peerNotes',
        'final',
        'revisionRequest',
        'repair',
        'preview',
        'layout',
    ):
        job.pop(k, None)


def set_layout(job, answer):
    doc = songform.layout(job['plan'], job['recording'], answer)
    if budget.enabled(job):
        job.pop('groupRepairs', None)
        for section, limits in zip(doc['sections'], arranger.allocate(job, answer)):
            section['allocation'] = limits
    for seg, entry in zip(job['plan']['segments'], doc['sections']):
        seg.update(entry)
    job.update(layout=doc, stage='select')


def layout_context(folder, job):
    rec = job['recording']
    return dict(
        **(
            dict(budget=job['budget'], allocationWindows=job['budget']['windows'])
            if budget.enabled(job)
            else {}
        ),
        understanding=job['analysis'],
        plan=job['plan'],
        catalog=catalog(folder),
        changes=rec['changes'],
        recordingBars=rec['bars'],
        links={f'L{i+1}': r for i, r in enumerate(rec['returns'])},
        guide='Each bar has 16 relative onset bins, energy and low/mid/high bands. '
        'Accents count strong bins. These are listening clues only, not required notes.',
        diagnostic=job.get('diagnostic'),
    )


def path(folder, job, i):
    p = folder / 'sessions' / job['id'] / 'composition' / f'{i+1:03}'
    p.mkdir(exist_ok=True, parents=True)
    return p


def sources(folder, job, i):
    item = job['movements'][i]
    return required(path(folder, job, i) / f"sources-{item['generation']}.json")


def pool(folder, job, i):
    item = job['movements'][i]
    file = path(folder, job, i) / f"pool-{item['generation']}.json"
    if file.is_file():
        return required(file)
    queries = item.get('queries', job['plan']['segments'][i]['searches'])
    batches = []
    item['searchProblems'] = []
    for q in queries:
        if budget.enabled(job) and q.get('bars')==1:
            item['searchProblems'].append('一个小节不能独立成组。已按两个小节提供上下文，请选完整两小节。')
            q=dict(q,bars=2)
        try:
            batches.append(repertoire.search(folder, job, i, q, item['attempted']))
        except ValueError as exc:
            if not str(exc).startswith('未知片段标签'):
                raise
            item['searchProblems'].append(str(exc))
    rows = []
    for n in range(max(map(len, batches), default=0)):
        for batch in batches:
            if n < len(batch) and not any(b['clip'] == batch[n]['clip'] for b in rows):
                rows.append(batch[n])
    if budget.enabled(job):
        rows = arranger.diversify(folder, job, i, rows, item)
    result = {f'R{k+1}': row for k, row in enumerate(rows[:12])}
    write(file, result)
    return result


def card(row):
    keys = (
        'clip',
        'title',
        'designer',
        'genre',
        'version',
        'edition',
        'early',
        'eraReason',
        'release',
        'bpm',
        'start',
        'end',
        'bars',
        'level',
        'difficulty',
        'matches',
        'pinned',
    )
    return dict(
        {k: row.get(k) for k in keys},
        sourceBars=transfer.source_grid(row) or row['cells'],
        **({'groups': row['groups']} if 'groups' in row else {}),
    )


def next_search(item, queries):
    if not isinstance(queries, list) or not 1 <= len(queries) <= 3:
        raise ValueError('请提供一至三组 searches')
    item.update(
        queries=[repertoire.validate(q) for q in queries], generation=item['generation'] + 1
    )
    item.pop('firstReview', None)


def select(folder, job, answer, offered):
    i = job['index']
    item = job['movements'][i]
    section = job['plan']['segments'][i]
    v6 = budget.enabled(job)
    if (
        v6
        and section['barCount'] == 1
        and answer.get('action') == 'transition'
        and str(answer.get('summary') or '').strip()
    ):
        write(path(folder, job, i) / f"sources-{item['generation']}.json", {})
        item.update(uses=[], groups=[], reason=answer['summary'])
        job['stage'] = 'compose'
        return
    if answer.get('action') == 'search':
        next_search(item, answer['searches'])
        return
    uses = answer.get('uses')
    if (
        answer.get('action') != 'select'
        or not isinstance(uses, list)
        or not 1 <= len(uses) <= 3
        or not str(answer.get('summary') or '').strip()
    ):
        raise ValueError('请选择 1–3 个片段，给出 uses 和选材依据。无合适片段可用 search 换条件')
    picked = {}
    selected = []
    blocked = learning.exclusions(folder, job)
    for use in uses:
        key = use['pick']
        if key not in offered or key in picked:
            raise ValueError('请从当前候选中选取不同片段，复用同一片段请合并 ranges')
        row = offered[key]
        if any(
            t['id'] == row['id']
            and (
                t['clip'] == row['clip']
                or (t['start'] < row['end'] - 0.001 and row['start'] < t['end'] - 0.001)
            )
            for t in item['attempted']
        ):
            raise ValueError('已尝试过的参考时间窗不能换编号再次选中，请更换片段')
        if segments.norm(row['title']) in blocked:
            raise ValueError('同曲参考不能使用')
        if row.get('early') and not row.get('eraReason', '').strip():
            raise ValueError('早期谱面需明确的用户要求或音乐依据')
        if not str(use.get('borrow') or '').strip() or not use.get('ranges'):
            raise ValueError('请说明借鉴的动作关系及目标小节')
        for a, b in use['ranges']:
            if not (
                type(a) is int
                and type(b) is int
                and section['fromBar'] <= a <= b <= section['toBar']
            ):
                raise ValueError('ranges 使用本段内的全曲小节编号')
        picked[key] = row
        selected.append(
            dict(
                pick=key,
                borrow=use['borrow'],
                ranges=use['ranges'],
                **{
                    k: row.get(k)
                    for k in (
                        'id',
                        'clip',
                        'title',
                        'designer',
                        'genre',
                        'version',
                        'eraReason',
                        'bpm',
                        'bars',
                        'start',
                        'end',
                    )
                },
            )
        )
    if v6:
        contracts = action_groups.group_plan(job, i, uses, offered)
        for use, raw in zip(selected, uses):
            use['source'] = raw['source']
    item['rounds'] += 1
    if item['rounds'] == 1 and answer.get('reviewAgain') is True:
        item['firstReview'] = dict(uses=selected, summary=answer['summary'])
        return
    write(path(folder, job, i) / f"sources-{item['generation']}.json", picked)
    if v6:
        item['groups'] = contracts
        write(path(folder, job, i) / f"groups-{item['generation']}.json", contracts)
    item.update(uses=selected, reason=answer['summary'])
    item['attempted'].extend(selected)
    job['stage'] = 'compose'


def edges(job, i):
    s = job['plan']['segments'][i]
    return [s['fromBar'] + n - 1 for n in transfer.edges(job, i)]


def body_outside(text, seg, allowed):
    return [
        (round(t, 5), cell)
        for t, _, cell in chart.timing(text, 0, text.strip().endswith('E'))['events']
        if seg['fromBar'] + math.floor(t / seg['barSeconds'] + 0.00001) not in allowed
    ]


def context(folder, job, phase):
    i = job['index']
    item = job['movements'][i]
    seg = job['plan']['segments'][i]
    data = dict(
        recordingBars=job['recording']['bars'][seg['fromBar'] - 1 : seg['toBar']],
        songReturns=job['layout']['links'],
        previousAttempt=item.get('rejected'),
        previousDecisions=job['repairs'],
        lastCheck=item.get('report'),
        sectionTiming=dict(
            bpm=seg['bpm'],
            meter=seg['meter'],
            barSeconds=seg['barSeconds'],
            targetBars=seg['barCount'],
            final=i == len(job['parts']) - 1,
        ),
    )
    if budget.enabled(job):
        arranger.enrich(job, i, data, phase)
    if phase == 'select':
        offered = pool(folder, job, i)
        data.update(
            catalog=catalog(folder),
            candidates={k: card(row) for k, row in offered.items()},
            queries=item.get('queries', seg['searches']),
            firstReview=item.get('firstReview'),
            searchProblems=item.get('searchProblems', []),
            excluded=item['attempted'],
            lastSelectionReview=item['rounds'] >= 1,
        )
        prompt = (arranger.SELECT if budget.enabled(job) else SELECT) + '\n' + SEARCH
        if budget.enabled(job) and seg['barCount'] == 1:
            return arranger.SELECT + ' Use transition for this single measure.', data, offered
        if not offered:
            prompt += ' No matches. Use search with revised filters. Never invent an id.'
        return prompt, data, offered
    refs = sources(folder, job, i)
    data.update(
        uses=item['uses'],
        sourceMaterial={k: card(r) for k, r in refs.items()},
        editableBars=edges(job, i) if phase == 'join' else None,
    )
    prompt = JOIN if phase == 'join' else COMPOSE
    if budget.enabled(job):
        prompt += '\n' + arranger.WRITE
    prompt += ' Follow the pre-planned phrases and relationships. Include your musical reason for any departure. Keep previously resolved edits intact.'
    if phase == 'compose':
        prompt += (
            ' Give actual musicEvidence for each changed phrase, with a bar where the score changed.'
            if job.get('repair') and not job['repair']['reselect']
            else ' Give at least one actual musicEvidence entry per planned phrase.'
        )
    prompt += (
        '\n' + MARKS + (' End with E.' if i == len(job['parts']) - 1 else ' No E in this section.')
    )
    return prompt, data, None


def choose_again(job, answer):
    item = job['movements'][job['index']]
    next_search(item, answer.get('searches', job['plan']['segments'][job['index']]['searches']))
    if job.get('repair'):
        job['repair']['reselect'] = True
    item.update(rounds=0)
    item.pop('groups', None)
    for k in ('uses', 'reason', 'report', 'rejected', 'draft', 'approved', 'musicEvidence'):
        item.pop(k, None)
    job.update(stage='select', whole=False)


def revisit(job, num, reason, answer=None):
    if job.get('arrangementVersion') in (7, 8, 9, 10):
        from . import v7
        return v7.revisit(job, num, reason, answer or {})
    if not 0 <= num < len(job['parts']) or not job['parts'][num] or not reason.strip():
        raise ValueError('请指定已有乐段和需要修正的音乐或手序问题')
    answer = answer or {}
    if answer.get('reselect'):
        for q in answer.get('searches', []):
            repertoire.validate(q)
        if 'searches' in answer and not 1 <= len(answer['searches']) <= 3:
            raise ValueError('请提供一至三组 searches')
    job['repair'] = dict(
        section=num + 1,
        reason=reason,
        whole=bool(job.get('whole')),
        previous=job['parts'][num],
        reselect=bool(answer.get('reselect')),
    )
    job.update(
        index=num,
        stage='compose',
        revisionRequest=reason,
        whole=False,
        accepted=[n for n in job.get('accepted', []) if abs(n - num - 1) > 1],
    )
    item = job['movements'][num]
    for key in ('approved', 'draft', 'rejected', 'review'):
        item.pop(key, None)
    if answer.get('reselect'):
        choose_again(job, answer)
    for k in ('peerReport', 'peerNotes', 'musicAudit', 'diagnostic', 'preview', 'window', 'final'):
        job.pop(k, None)


def gate(folder, job, answer, phase):
    if job.get('arrangementVersion') in (7, 8, 9, 10):
        from . import v7
        return v7.save_section(folder, job, answer, manual=True)
    i = job['index']
    seg = job['plan']['segments'][i]
    item = job['movements'][i]
    text = answer.get('text')
    if answer.get('action') != 'write' or not str(answer.get('summary') or '').strip():
        raise ValueError('请提交 write、完整段落和音乐依据')
    attempts = item['attempts']
    attempts[phase] = attempts.get(phase, 0) + 1
    file = path(folder, job, i) / f'{phase}-{attempts[phase]:03}.json'
    entry = dict(turn=len(job['actions']), proposal=answer, generation=item['generation'])
    try:
        r = music_review.excerpt(job, i, text)
        entry['audit'] = r
        item['report'] = r
        if r['failures']:
            raise ValueError(' / '.join(r['failures'][:10]))
        if phase == 'compose':
            evidence = answer.get('musicEvidence')
            if (
                not isinstance(evidence, list)
                or not evidence
                or any(
                    not isinstance(row, dict)
                    or type(row.get('bar')) is not int
                    or not seg['fromBar'] <= row['bar'] <= seg['toBar']
                    or not all(
                        isinstance(row.get(k), str) and row[k].strip() for k in ('cue', 'decision')
                    )
                    for row in evidence
                )
            ):
                raise ValueError('musicEvidence 请给出全曲小节号、音乐依据 cue 与实际处理 decision')
            changed = set(range(seg['fromBar'], seg['toBar'] + 1))
            if job.get('repair'):

                def by_bar(body):
                    grouped = {}
                    for t, token in body_outside(body, seg, []):
                        n = seg['fromBar'] + math.floor(t / seg['barSeconds'] + 0.00001)
                        grouped.setdefault(n, []).append((t, token))
                    return grouped

                old = by_bar(job['repair']['previous'])
                new = by_bar(text)
                modified = {n for n in changed if old.get(n) != new.get(n)}
                if budget.enabled(job):
                    arranger.repaired(job, i + 1, modified)
                if not modified:
                    raise ValueError('返修需要实际改动，重排空格和换行不算。标记位置也可以调整')
                if not job['repair']['reselect']:
                    changed = modified
                    evidence = evidence + [
                        x
                        for x in item.get('musicEvidence', [])
                        if x['bar'] not in changed
                        and not any(y['bar'] == x['bar'] for y in evidence)
                    ]
                job['repair']['changedBars'] = sorted(modified)
            for z in seg['phrases']:
                target = changed.intersection(range(z['fromBar'], z['toBar'] + 1))
                if target and not any(x['bar'] in target for x in evidence):
                    raise ValueError(f"请核对计划中第 {z['fromBar']}–{z['toBar']} 小节的音乐处理")
        elif body_outside(item['draft'], seg, edges(job, i)) != body_outside(
            text, seg, edges(job, i)
        ):
            raise ValueError('边界修订影响了段内正文，请用 revisit 返回段落改写')
    except ValueError as exc:
        item['rejected'] = text
        if entry.get('audit', {}).get('passed'):
            item['report'] = dict(entry['audit'], passed=False, failures=[str(exc)])
        write(file, dict(entry, passed=False, error=str(exc)))
        raise
    write(file, dict(entry, passed=True))
    item.pop('rejected', None)
    job.pop('diagnostic', None)
    if phase == 'compose':
        item.update(draft=text, musicEvidence=evidence)
        if job.get('repair'):
            repair = job.pop('repair')
            repair.pop('previous')
            job['repairs'].append(dict(repair, response=answer['summary']))
            if budget.enabled(job):
                job['groupRepairs'] = [
                    x for x in job.get('groupRepairs', []) if x['section'] != i + 1
                ]
        job.pop('revisionRequest', None)
        pending = [k for k, x in enumerate(job['movements']) if not x.get('draft')]
        if pending:
            job.update(stage='select', index=pending[0])
        else:
            job['parts'] = [x.get('approved', x['draft']) for x in job['movements']]
            job.update(
                stage='join',
                index=next(
                    n for n in range(len(job['parts'])) if n + 1 not in job.get('accepted', [])
                ),
            )
    else:
        item['approved'] = text


def review_context(job, final):
    i = job['index']
    item = job['movements'][i]
    seg = job['plan']['segments'][i]
    audit = job['musicAudit']

    def in_scope(start, end):
        return final or start <= seg['toBar'] and end >= seg['fromBar']

    findings = [
        dict(r, id=f'Q{k+1}') for k, r in enumerate(audit['questions']) if in_scope(*r['bars'])
    ]
    warnings = [
        w
        for w in audit['warnings']
        if final or seg['start'] - 0.001 <= w['second'] < seg['end'] + 0.001
    ]
    data = dict(
        musicAudit=dict(
            questions=findings,
            warnings=warnings,
            habits=audit['habits'],
            failures=audit['failures'],
            observed=[r for r in audit['observed'] if in_scope(r['bar'], r['bar'])],
            markings=[r for r in audit.get('markings', []) if in_scope(r['bar'], r['bar'])],
        ),
        revisionTrail=job['repairs'],
        editableBars=edges(job, i),
        selectedMaterial=item['uses'],
        songRelationships=job['layout']['links'],
        plannedPhrases=seg['phrases'],
        actualDecisions=item.get('musicEvidence', []),
        recordingBars=(
            job['recording']['bars']
            if final
            else job['recording']['bars'][seg['fromBar'] - 1 : seg['toBar']]
        ),
        earlierReviews=[m.get('review') for m in job['movements']] if final else [],
        fullRepairs=sum(bool(r['whole']) for r in job['repairs']),
    )
    if budget.enabled(job):
        data['commitmentAudit'] = audit.get('v6', {})
        data['peerRepairs'] = job.get('groupRepairs', [])
        data['activeContracts'] = [action_groups.visible(x) for x in item.get('groups', [])]
        data['pressureLimits'] = job['budget']['pressure']
    return data


def approve(job, answer, final, context):
    i = job['index']
    item = job['movements'][i]
    if item.get('approved') != job['parts'][i] or item.get('rejected') is not None:
        raise ValueError('当前段还有未通过的修改，请重交或重新编写')
    checked = context['musicAudit']
    music_review.check_risks(checked['warnings'], answer)
    if final:
        audit = job['musicAudit']
        if budget.enabled(job) and job.get('reviewer'):
            peer = arranger.peer_checks(job, job.get('peerReport') or {})
            blocked = [key for key, r in peer.items() if r['verdict'] == 'repair']
            if blocked:
                raise ValueError(
                    '独立审谱要求返修动作组 ' + ', '.join(blocked) + '，请 revisit 后重新审谱'
                )
        if not audit['passed'] or audit.get('revision') != job.get('revision'):
            raise ValueError('整曲复核未通过，请定位返修 ' + ' / '.join(audit['failures'][:10]))
        if not all(x.get('approved') == t for x, t in zip(job['movements'], job['parts'])) or (
            set(job.get('accepted', [])) != set(range(1, len(job['parts']) + 1))
        ):
            raise ValueError('尚有未复核的乐段')
        if not context['fullRepairs']:
            options = answer.get('repairOptions')
            if (
                not isinstance(options, list)
                or not 1 <= len(options) <= 2
                or any(
                    not isinstance(o, dict)
                    or type(o.get('section')) is not int
                    or not 1 <= o['section'] <= len(job['parts'])
                    or not all(
                        isinstance(o.get(k), str) and o[k].strip()
                        for k in ('proposal', 'reasonToKeep')
                    )
                    for o in options
                )
            ):
                raise ValueError(
                    '请用 revisit 处理实际不足。若确认当前稿更好，需给出一至两处具体返修备选和保留理由 repairOptions'
                )
        if not all(
            isinstance(answer.get(k), str) and answer[k].strip()
            for k in ('formReview', 'samplingReview', 'accentReview')
        ):
            raise ValueError('请分别核对全曲结构、采音取舍与 EX、BREAK、烟花及难度变化')
        if job.get('reviewer') and (job.get('peerReport') or {}).get('revision') != job['revision']:
            raise ValueError('请先取得当前整曲的独立审谱结果')
    replies = answer.get('issueReview', {})
    for q in checked['questions']:
        if (
            not isinstance(replies, dict)
            or not isinstance(replies.get(q['id']), str)
            or not replies[q['id']].strip()
        ):
            raise ValueError(
                '请逐项复听 musicAudit.questions 并以 issueReview 记录判断，缺少 ' + q['id']
            )
    if not final:
        item['review'] = dict(
            summary=answer['summary'], issues=replies, riskReview=answer.get('riskReview', {})
        )
