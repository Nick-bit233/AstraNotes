"""V6: independently adjustable expression, effort, and reference freedom."""

import math
from . import action_groups as groups, budget, repertoire

LAYOUT = """V6 plans action groups before notes. The timing and artistic decisions remain yours.
Each section in layout.sections also needs mixed (number of windows), lead (a subset count), and
effort (where each hand works, what to omit and where to recover). The supplied allocationWindows
are observation ranges, not phrase boundaries. Respect the song-wide minimum totals. Distribute
the required exposures in budget.exposures by putting focus in separate suitable sections of at
least two bars. Each exposure occurs at least once. Omit focus elsewhere. These are measurable
features, never a list of styles to copy. Plan rests between peaks and a specific exit from each
sustained run. Prefer useful source passages over isolated accents. Ask for 2–8 bar source windows."""

SELECT = """Select one to three complementary sources. Return action select, summary, uses. Each
use is {pick,source:[a,b],ranges:[[A,B],...],borrow}. Choose ONE offered groups.source range per
id. Source bars are local, target bars global and inclusive. Every occurrence must have exactly the
source range length. Repeat it in multiple non-overlapping places or combine several sources in
sequence. Cover at least requiredBars in total. Borrow the WHOLE group and name the carrier sound,
hand sequence, density, timing and exit, not an incidental subset. Include a group labelled with
the assigned focus when present. Never take just the sparse tail of a rich group or silently trade
quick gestures for a series of taps. Respect the section effort and style obligations. To refine
the search use action search with searches and summary. Optional reviewAgain for a second choice.
If a one-bar connecting section has no viable source, use action transition with summary."""

WRITE = """The measured commitments and local minima apply to every occurrence. Write the carrier
motions and handoffs first, then place supporting strikes only where needed. Preserve each group's
duration, consecutive density and signature relationships through revision. Never replace repeated
stars with token stars or ongoing pairs with single taps. Numbers are computed by the program.
Keep every slide at the default one-beat launch unless explicitly requested by the user. Check timing and playability.
When a diagnostic is returned repair the precise failure. Do not justify it away. If the material
is unworkable, explicitly reselect in composition, excluding previous windows. Do not pad a quiet
ending to meet the budget. Reserve genuine movement and rests while planning the song."""

GUIDE = """A mixed window needs >=2 distinct star times and a chain, branch, fan, simultaneous
or staggered slides, strike during travel or concurrent hold. Alternatively use >=3 star times
with >=2 having these or a waiting/launch accompaniment. Lead additionally needs >=3 star times,
>=2 involved times, and >=4 beats of actual movement (union, not sum of simultaneous tracks).
TAP pressure counts outer taps individually, including doubles, in rolling 4-second windows at
1-second hops. Low/median/high/burst are TAP counts, highMax/lightMin are percentages of windows,
continuousMax is seconds. These limits are song-wide. Do not spend recovery on extra busy slides.
fast means trace <=half beat. instant means BOTH wait <=0.24s and travel <=0.15s.
sparse means one or two purposeful trajectories across four bars, dense averages >=2 per bar
with >=1 distinct onset per bar, complex uses connections, branches, fans or staggered traces.
The exposure describes what to include in that passage, not its entire character."""

FREEDOM = {
    'low': 'Reconstruct the source order, rhythm, relative geometry and types closely. A global rotation or reflection is allowed. Ordered similarity must reach 75% per group.',
    'balanced': 'Recompose for the melody while keeping the actual group identity, sustained gesture density and meaningful interplay.',
    'high': 'Freely reinterpret paths, timing, traversal speeds, rhythm and supporting hands within the group. Its defining motion, sustained density and span still must survive.',
}

PEER = """Independently compare the anonymous planned movement evidence to the real Simai. For EVERY
group id return groupReview keyed by id, each {verdict:"pass" or "repair", evidence:"specific
bar-level comparison"}. Check both bars, sustained doubles, actual trajectories, layers, and
duration. Compare repeated occurrences separately. Reject major degradation, token motifs or
compression. Respect the declared freedom of interpretation. At high freedom do not demand
identical paths, speeds or accents. Identify fatigue or insufficient recovery and check actual
musical phrasing. The neutral brief contains no author verdict or chart identity."""


def exposures(job):
    controls = job['controls']
    n = sum(seg['barCount'] >= 2 for seg in job['plan']['segments'])
    if controls['style'] == 0:
        return []
    labels = ['fast', 'instant', 'sparse', 'complex', 'dense']
    if controls['style'] < 35:
        labels = ['sparse', 'fast']
    return labels[:n]


def allocate(job, answer):
    rows = budget.allocate(job, answer)
    required = job['budget']['exposures']
    for i, (values, entry) in enumerate(zip(rows, answer['sections'])):
        focus = entry.get('focus')
        if focus in ('', 'none', 'free', None):
            focus = None
        if focus and (focus not in required or job['plan']['segments'][i]['barCount'] < 2):
            raise ValueError(f'第 {i+1} 段的 focus 必须取自 exposures，至少两小节，其他段可留空')
        values['focus'] = focus
    missing = set(required) - {r['focus'] for r in rows}
    if missing:
        raise ValueError('还未分配的选材特征 ' + ', '.join(sorted(missing)))
    return rows


def briefing(job):
    ctrl = job['controls']
    return dict(
        controls=ctrl,
        freedom=FREEDOM[ctrl['autonomy']],
        principles=job['rhythmSkill'],
        metrics=GUIDE,
    )


def diversify(folder, job, i, raw, item):
    """Supply verified contrasts even when an author only asks for tapping examples."""
    seg = job['plan']['segments'][i]
    if seg['barCount'] == 1:
        return []
    focus = seg['allocation']['focus']
    pure = job['controls']['style'] == 0
    existing = set()
    rows = []

    def add(batch):
        for row in batch:
            if row['clip'] in existing:
                continue
            existing.add(row['clip'])
            row['groups'] = [
                g
                for g in groups.source_detail(row)
                if g['source'][1] - g['source'][0] + 1 <= seg['barCount']
                and (not pure or 'keys' in g['types'])
            ]
            if row['groups']:
                rows.append(row)

    qs = item.get('queries', seg['searches'])
    add(repertoire.contrasts(folder,job,i,qs,item['attempted']))
    add(raw)

    def contains(r, label):
        return any(label in g['types'] for g in r['groups'])

    channels = {
        'sparse': ['换手', 'HOLD 锁手'],
        'instant': ['秒划星星'],
        'dense': ['拍划', '双押星星阵列'],
        'fast': ['拍划', '换手启动星星'],
        'complex': ['FES 星星', '同头多轨星', '异时启动'],
        'keys': ['交互', '位移双押'],
    }
    requests = (
        ['keys']
        if pure
        else list(
            dict.fromkeys(
                ([focus] if focus else []) + ['sparse', 'fast', 'instant', 'dense', 'complex']
            )
        )
    )
    # Keep explicit cross-query designer/genre/edition filters on supplemental searches.
    common = {
        k: qs[0][k]
        for k in ('genre', 'version', 'designer', 'title', 'artist', 'type', 'eraReason')
        if k in qs[0] and all(q.get(k) == qs[0][k] for q in qs)
    }
    for label in requests:
        if any(contains(r, label) for r in rows):
            continue
        for width in (4, 2, 8):
            try:
                extra = repertoire.search(
                    folder,
                    job,
                    i,
                    dict(common, bars=width, tags=channels[label], limit=10),
                    item['attempted'],
                )
            except ValueError as exc:
                if not str(exc).startswith('未知片段标签'):
                    raise
                break
            add(extra)
            if any(contains(r, label) for r in rows) or label != focus:
                break
    kept = [r for r in rows if r.get('contrast')]
    for label in requests:
        match = next((r for r in rows if contains(r, label) and r not in kept), None)
        if match:
            kept.append(match)
    # Additional searches should add contrast without crowding out musical queries.
    for r in rows:
        if r not in raw and r not in kept and (not focus or not contains(r, focus)):
            continue
        if r not in kept and len(kept) < 12:
            kept.append(r)
    for r in rows:
        if len(kept) >= min(6, len(rows)):
            break
        if r not in kept:
            kept.append(r)
    # Present in query order. Do not turn the slot number into a style instruction.
    return [r for r in rows if r in kept]


def enrich(job, i, data, phase):
    seg = job['plan']['segments'][i]
    data.update(
        allocation=seg['allocation'],
        pressureLimits=job['budget']['pressure'],
        requiredBars=math.ceil(seg['barCount'] * groups.SCOPE[job['controls']['autonomy']]),
    )
    if phase != 'select':
        data['commitments'] = [groups.visible(g) for g in job['movements'][i]['groups']]
    data['peerRepairs'] = job.get('groupRepairs', [])


def audit(job, events, sections, whole):
    # Use actual song times for every assembled section; never trust the previous pass.
    reports = []
    fail = []
    style = []
    mode = job['controls']['autonomy']
    for seg in sections:
        i = job['plan']['segments'].index(seg)
        item = job['movements'][i]
        local = [e for e in events if seg['start'] - 0.00002 <= e['t'] < seg['end'] - 0.00002]
        measured = budget.check_style(local, seg, seg['allocation'], job['controls'])
        style.append(dict(section=i + 1, **measured))
        fail.extend(f"第 {i+1} 段 {msg}" for msg in measured['failures'])
        grid = groups.normalize(local, seg['start'], seg['barSeconds'])
        for group in item['groups']:
            start, end = group['target']
            block = groups.cut(grid, start - seg['fromBar'], end - seg['fromBar'] + 1)
            if group.get('retimed'):
                from . import sampling
                block,_=sampling.align(group['events'],block,allow_reduction=sampling.flexible(job))
            r = groups.verify(group, block, mode)
            reports.append(r)
            fail.extend(f"{r['id']} {msg}" for msg in r['failures'])
    pressure = budget.pressure(events, job['budget']['pressure'], whole)
    if job.get('arrangementVersion') in (9, 10) and pressure['failures']:
        pressure['failures']=[msg.split('，优先')[0]+'，可按完整节奏组舍音或减轻占手，保留乐句走向'
                              for msg in pressure['failures']]
    elif job.get('arrangementVersion')==8 and pressure['failures']:
        pressure['failures']=[msg.split('，优先')[0]+'，优先减轻峰前和重复段的伴手与位移，禁止高潮提前降速'
                              for msg in pressure['failures']]
    fail.extend(pressure['failures'])
    return dict(groups=reports, style=style, pressure=pressure, failures=fail)


def independent(job):
    report = job['musicAudit']['v6']
    facts = {r['id']: r for r in report['groups']}
    out = []
    for item in job['movements']:
        for g in item['groups']:
            r = facts[g['id']]
            out.append(
                dict(
                    id=g['id'],
                    bars=g['target'],
                    motion=g['intent'],
                    sourceByBar=g['sourceBars'],
                    actualByBar=r['perBar'],
                    sourceTimes=groups.durations(g['events']),
                    actualTimes=r['carrierTimes'],
                    required=g['minTotal'],
                    actual=r['actual'],
                    span=r['span'],
                    minSpan=g['minSpan'],
                )
            )
    return dict(
        groups=out,
        autonomy=job['controls']['autonomy'],
        effort=report['pressure'],
        handLoad=job['musicAudit'].get('handLoad'),
        budget=job['budget']['pressure'],
        guide=GUIDE,
    )


def peer_checks(job, answer):
    checks = answer.get('groupReview')
    for g in job['musicAudit']['v6']['groups']:
        key = g['id']
        value = checks.get(key) if isinstance(checks, dict) else None
        if (
            not isinstance(value, dict)
            or value.get('verdict') not in ('pass', 'repair')
            or not isinstance(value.get('evidence'), str)
            or not value['evidence'].strip()
        ):
            raise ValueError(f'请逐组核对，groupReview 缺少 {key} 的 verdict 和证据 evidence')
    return {g['id']: checks[g['id']] for g in job['musicAudit']['v6']['groups']}


def peer_repairs(job, checks):
    return [
        dict(section=i + 1, bars=g['target'], id=g['id'], finding=checks[g['id']]['evidence'])
        for i, item in enumerate(job['movements'])
        for g in item['groups']
        if checks[g['id']]['verdict'] == 'repair'
    ]


def repaired(job, section, changes):
    outstanding = [
        r['id']
        for r in job.get('groupRepairs', [])
        if r['section'] == section and not any(r['bars'][0] <= n <= r['bars'][1] for n in changes)
    ]
    if outstanding:
        raise ValueError('未修改独审退回的动作组 ' + ', '.join(outstanding))
