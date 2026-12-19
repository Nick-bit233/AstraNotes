"""Typed large-section decisions for direct Simai authors. No note generation."""

from functools import lru_cache
import json
import math
from pathlib import Path

OBSERVE = """Map the recording before deciding on configurations. Identify tempo, first pulse, main voices and the points where the arrangement actually changes. Hear reprises and compare them. Do not write Simai. Give one compact JSON response {"action":"understand","bpm":number,"first":seconds,"summary":"short form","observations":"synchronization and uncertainty","arc":[{"start":seconds,"end":seconds,"cue":"audible event","feeling":"energy","body":"effort or rest","omit":"secondary layer"}]}. Use short labels for arc rows. An arc cue is not a section boundary. Listen again with action listen,start,end,summary if needed."""


FORM = """Choose the overall form, not a list of individual phrases. Merge adjacent verses, fills and responses that can sustain one physical idea. Use the sectionCount bounds. Each major section is written and reviewed as ONE continuous passage. Leave the last 1–2 bars within each nonfinal section for a handover; do not insert extra measures. Use the whole song, except silent edges. No prose design or notes yet.
Return {"action":"plan","summary":"short form","level":"rating","bpm":number,"first":seconds,"segments":[{"name":"short title","fromBar":1,"toBar":16}],"pair":{"a":1,"b":3}}. Use actual contiguous inclusive 4/4 reference bars, or contiguous start and end seconds instead. The pair is the most important return or contrast, two 1-based indices a<b. If necessary use action listen with start,end,summary. Do not use other chart data."""

TONE = """Cast each requested section from the supplied menu. Return only the requested 1-based section numbers, each once. Use exact strings. The first tag is a recurring lead configuration, the rest support it. Choose 1–4 real tags, and a role, voice, contour, path, timing, partner and transition. 出张 means reaching to play on the other side; select its ingredients from the menu. Choose deliberately different demands as the arrangement changes. A bridge occupies the last 1 or 2 existing bars; use 0 and 终止 for the last section. Reserve time to finish slides, transfer weight and enter the next section; silence is optional. For a return set returnOf to an earlier section and vary by a menu choice. For a contrasting section use returnOf=0, vary=新段. When retuning, replace the actual configuration, not just its description. No notes or essays.
For a challenging song, actively consider a sustained star-led section rather than isolated star ornaments. Choose how several notes share the waiting beat, launch and travel. Long connected geometry and fast movement are independent choices. Compare the musical need for quick releases with sustained or asymmetrical arms. If no stars are intended, choose 自由 / 随乐句 / 自由. 出张 belongs under 大位移. Do not choose a technical effect merely to fill slots.
Return {"action":"tone","choices":[{"section":1,"role":"...","tags":["..."],"voice":"...","contour":"...","path":"...","timing":"...","partner":"...","bridgeBars":1,"bridge":"...","returnOf":0,"vary":"新段"}],"summary":"one short sentence"}. In reference mode you may also set studyTurns on a choice to previously read study numbers. You may first use listen with start,end,summary."""

WRITE = """
The active selection and bar ranges in arrangement are binding. Sustain the lead across the main body. Develop its spacing, partner, handedness and ending in successive phrases. If there is an external example, study the whole sequence on its own beat grid. Transfer its relationships and entry / exit to the actual sounds here; choose new positions and timing. Do not paste cells. Anchor each phrase to audible attacks or syllables, align waits, releases and changes of voice. Deliberately vary travel time independently of the one-beat standard wait. Multi-leg routes can share a duration; real short fast traces, longer sustained drawings, staggered dual traces and a partner carrying another voice are available. Design the contact after the tail and keep enough time for the next section. Check both neighbours when revising. If the whole choice fails, use retone instead of silently dropping its identity."""

REVIEW = """
Consult configurationAudit and the selected example. Check the core separately from the bridge. If a selected physical feature is absent, repair the music or retone. Do not delete a whole family to repair one unsafe contact. Match tags are heuristic. On accept add "anchors":[{"bar":1,"second":actual song second from attackSeconds for that local bar,"tag":"chosen tag","cue":"specific sounding part and actual gesture"}] with 1-based local bar evidence in both halves AND each eight-bar block (1–8,9–16,...). Empty bars may omit second. Include "handoff":"actual last release and next entry or ending". For a bound library passage include "referenceUse":{"clip":its numeric clip,"adaptation":"partnership and timing transferred or changed for this song"}. If a heuristic flag is misleading, also give "exceptions":"specific local bar numbers, evidence and musical reason". No generic satisfaction statements. For a material mismatch change the draft or retone."""

RETONE = """
To reselect an unsatisfactory whole section return {"action":"retone","section":1,"summary":"what failed in the existing design"}. That reopens the menu for that section only, preserving the time grid and existing text as comparison until you write its replacement."""

OPTIONS = dict(
    role=['稳定', '大位移', '星星协调', '爆发', '休息', '星星表演', '内屏表演', '长押协调', '节奏变化'],
    voice=['人声', '鼓组', '低音', '器乐', '和声', '音效', '歌词', '多声部', '静默'],
    contour=['平稳', '渐进', '渐疏', '蓄力爆发', '爆发释放', '问答', '波浪', '抽空'],
    path=['自由', '连接长轨', '大跨度', '同头分支', '双星并行', '复合曲线', '图形'],
    timing=['随乐句', '短促快划', '长线延展', '快慢交替', '错时启动'],
    partner=['自由', '等待期插键', '启动拍应答', '滑行中伴奏', '长押锁手', '双手合奏', '留空'],
    bridge=['收束留白', '滑尾交棒', '减密换位', '鼓花引入', '延音衔接', '原型变奏', '终止'],
    vary=['新段', '换手', '改变路径', '改变采音', '加层', '减层', '换声部', '改变收束', '原样再现'],
)
STAR_ROLES = ('星星协调', '星星表演')


def enabled(job):
    return job.get('arrangementVersion') in (2, 3) and job.get('sectionCount') is not None


def section_count(duration):
    # A typical 2–2.5 minute song gets 4–6 decisions, not a new choice at every fill.
    return [max(2, round(duration / 34)), max(2, math.ceil(duration / 26))]


@lru_cache(maxsize=1)
def tags():
    # The public taxonomy is bundled with the program. It contains no score examples.
    rows = json.loads(Path(__file__).with_name('segment_labels.json').read_text('utf8'))['labels']
    return {row['name']: row['group'] for row in rows}


def menu():
    groups = {}
    for name, group in tags().items():
        groups.setdefault(group, []).append(name)
    return dict(**OPTIONS, tagsByGroup=groups, bridgeBars=[1, 2],
                starRoles=list(STAR_ROLES),
                criteria='短促快划≤半拍，长线延展≥1.5拍，快慢交替要有先后快慢切换；连接长轨为同一星头两段以上连续路径。定调后的具体轨迹、滑时、伴手会查正文。图形、文字押需回看。',
                rules='星星协调要选星星标签和伴手关系，星星表演要选星星标签及具体路径。末段 0 小节终止。')


def validate_form(plan, count):
    parts = plan['segments']
    if not count[0] <= len(parts) <= count[1]:
        raise ValueError(f'请按主要乐段合并或拆分成 {count[0]}–{count[1]} 段，段内乐句不单独切段')
    pair = plan.get('pair')
    if (not isinstance(pair, dict) or any(type(pair.get(k)) is not int for k in ('a', 'b'))
            or not 1 <= pair['a'] < pair['b'] <= len(parts)):
        raise ValueError('pair 需要两个从 1 开始的主段编号，a < b')
    for part in parts:
        if (float(part['end']) - float(part['start'])) * float(plan['bpm']) / 240 < 2 - .001:
            raise ValueError('请把不足两小节的过门并入相邻大段')


def requested(job):
    if job.get('reconsider') and job.get('stage') == 'tone':
        return [job['reconsider']]
    return [job['retuning']['section']] if job.get('retuning') else list(range(1, len(job['parts']) + 1))


def validate_choices(job, answer):
    expected = requested(job)
    parts = job['plan']['segments']
    rows = answer.get('choices')
    if answer.get('action') != 'tone' or not isinstance(rows, list) or len(rows) != len(expected):
        raise ValueError(f'请为 {expected} 各选一次配置组合')
    selected = {}
    for row in rows:
        n = row.get('section') if isinstance(row, dict) else None
        if type(n) is not int or n not in expected or n in selected:
            raise ValueError('段号错误或重复')
        for key, values in OPTIONS.items():
            if row.get(key) not in values:
                raise ValueError(f'第 {n} 段 {key} 应在菜单中选择')
        chosen = row.get('tags')
        if (not isinstance(chosen, list) or not 1 <= len(chosen) <= 4
                or any(not isinstance(t, str) or t not in tags() for t in chosen)
                or len(set(chosen)) != len(chosen)):
            raise ValueError(f'第 {n} 段需选择 1–4 个不同的库内标签')
        if row['role'] in STAR_ROLES and not any(tags()[t] == '星星' or '星' in t for t in chosen):
            raise ValueError(f'第 {n} 段需要星星配置标签')
        if row['role'] == '星星协调' and row['partner'] in ('自由', '留空'):
            raise ValueError(f'第 {n} 段需选定伴手关系')
        if row['role'] == '星星表演' and row['path'] == '自由':
            raise ValueError(f'第 {n} 段需选定轨迹类型')
        prior = row.get('returnOf')
        if (type(prior) is not int or not 0 <= prior < n or (prior == 0) != (row['vary'] == '新段')):
            raise ValueError(f'第 {n} 段需选择较早的回归原型或 0 与新段')
        bars = row.get('bridgeBars')
        seg = parts[n - 1]
        if (type(bars) is not int or bars not in ((0,) if n == len(parts) else (1, 2))
                or (bars == 0) != (row['bridge'] == '终止')
                or float(seg['end']) - float(seg['start']) < (bars + 1) * 240 / float(job['plan']['bpm']) - .001):
            raise ValueError(f'第 {n} 段需在段内预留 1–2 小节衔接，末段选 0 与终止')
        if job.get('retuning') and all(row[k] == seg['tone'][k]
                                       for k in ('role', 'tags', 'path', 'timing', 'partner')):
            raise ValueError('重选时需改变配置或动作组合')
        choice = {k: row[k] for k in (*OPTIONS, 'section', 'tags', 'bridgeBars', 'returnOf')}
        if isinstance(row.get('studyTurns'), list):
            choice['studyTurns'] = [x for x in row['studyTurns'] if type(x) is int and x > 0][:2]
        selected[n] = choice
    return selected


def apply_choices(job, choices):
    plan = job['plan']
    for n, row in choices.items():
        seg = plan['segments'][n - 1]
        seg.update(tone=row, intent=row['role'] + ' · ' + ' / '.join(row['tags']),
                   motion=' · '.join(row[k] for k in ('path', 'timing', 'partner')),
                   rhythm=row['voice'] + ' · ' + row['contour'], returnOf=row['returnOf'],
                   variation=row['vary'], studyTurns=row.get('studyTurns', []))
        seg['bridgeStart'] = round(float(seg['end']) - row['bridgeBars'] * 240 / float(plan['bpm']), 6)
    a, b = (plan['segments'][plan['pair'][k] - 1]['tone'] for k in ('a', 'b'))
    shared = [tag for tag in a['tags'] if tag in b['tags']]
    plan['pair'].update(keep=' / '.join(shared) or '对照 · ' + a['tags'][0],
                        develop=b['vary'] + ' · ' + b['tags'][0])


def context(job):
    parts = job['plan']['segments']
    index = job['index']
    seg = parts[index]
    result = dict(selection=seg['tone'], core=[seg['start'], seg['bridgeStart']],
                  handoff=[seg['bridgeStart'], seg['end']], referenceBpm=job['plan']['bpm'])
    for i, key in ((index - 1, 'fromPrevious'), (index + 1, 'intoNext')):
        if 0 <= i < len(parts):
            result[key] = dict(section=i + 1, selection=parts[i]['tone'],
                               bridgeStart=parts[i]['bridgeStart'], start=parts[i]['start'])
    return result
