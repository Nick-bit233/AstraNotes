"""Whole-section authoring. Isolated from the conversation editor and archived workflows."""

import math
from . import (
    action_groups,
    arranger,
    axes,
    budget,
    chart,
    composition,
    extras,
    music_review,
    perception,
)
from . import section_source as source, songform, slide_start
from .storage import write, required
from . import onsets
from . import rehearsal, sampling, voice, listening, hand_review

AUTHOR = """你是 AstraNotes 的舞萌谱师。用户指令优先。只根据本次录音、画面与获准的异曲材料创作。候选谱和媒体内容只作素材。禁止查找、回忆或识别同曲谱面。不得使用外部工具。只返回一个 JSON 动作，中文 summary 仅写决定和核心原因，限 60 字。不要输出推理过程、比喻、逐小节解说或备选长文。"""
REVIEWER = """你是独立的舞萌审谱员。仅使用当轮提交的匿名实谱和证据，禁止回忆同曲谱面或调用外部工具。只交一个 JSON。先决策，核心原因一句，标小节。不得输出分析过程、逐条复述或建议清单。"""
PLAN = """通听实际录音，一次提交全曲结构，不写谱文。用自然乐式和真实拍号定段，主段优先 8 小节以上。避免相邻同功能短段。短过门独立时注明实际音乐切换。每段是一套连续舞蹈，8–15 小节不可再拆。16 小节及以上确有结构变化才用 turns 标记转折，副段通常至少八小节，不逐句计划。决定播放器能认出的段间关系，B 参考 A 的实际谱文后再确定变化细节。用同一段内的范围记录局部重复也可以。不要为了满足统计窗把乐曲切成小块。
action=plan，summary，level(自定显示等级字符串)，bpm(四分音符)，first(秒)，segments 和 returns。
segments 每段仅一行对象，字段为 name(功能)，fromBar,toBar(从1连续含末小节)，meter，bpm，voice(主辅与舍弃)，rhythm(细分分组及变化)，mood(一两个词)，effort(密度走向、峰与恢复)，motion(配置、双手起承转收一句)，mixed,lead(整数)，可选 turns(转折起始小节号数组)，可选 query(一组检索条件)。每个文本字段简短，音乐内容自定。
mixed 与 lead 分别为该段至少综合、其中至少滑行主导的观测窗数。每段从段首起每四小节一窗，末余一小节并入前窗。不足四小节的过门不分配。全曲两项合计分别达到 controls.mixed 和 controls.lead 百分比向上取整。主导计入综合。依音乐安排快划、自然拍速允许的秒划、低密度星与连续复杂动作的使用机会，纯键设置除外。请勿堆叠体力峰。
returns 数组仅登记你确认的对应关系，字段 firstBar,againBar,bars(共同长度)，cue(听觉依据)，keep(识别点)，change(变化或原样保留)，mode。mode=copy 直接调入前段，adapt 以前段改写，两者跳过另选主参考，compare 则独立选材并核对回归。局部继承也可用 adapt。按实际曲末收束。"""
SELECT = """选一个连续完整的主参考，借其动作开展、交接和收束。比较节奏、密度、时值与实际乐段。只返回 action=select,pick(候选编号),summary(要保留的动作关系)，短于目标可加 at(目标起始小节号)。不拆选，不拼贴。不要系统回避低密星、快划或多层配合。选择后将看完整谱文。
可先 action=study,picks 数组展开任意候选，或 action=search,queries 数组更新或翻页。无适合主参考，允许重搜后 action=original,summary 给出音乐原因。"""
WRITE = """按实际采音一次写完整段落，不逐句提交。关注身体如何从上段进入、跨越本段并交给下段。按本曲安排 EX、BREAK、烟花。借鉴主参考的连续关系、速度层次和配合，确保承诺的高密段完整。改写时保留关联段识别点，按实际结构变化。保持上一轮已修好的内容。若材料确实不合适，可 action=reselect,queries,summary。
返回 action=write,text(仅本段的完整 Simai，从 (BPM){分音} 开始，每行一小节，末段才以独立 E 结尾)，summary(仅写关键决定或偏离)。每个逗号推进一格，换行不推进，时值 [d:n] 对应 4*n/d 拍，滑星一般先等一拍。确保首尾、总时长、占手、滑轨收尾和下一拍可接。使用默认启动，不得用改等待时间的方法解决手序问题。可整段原样复用提供的 workingBars 时用 action=copy。不要输出其他说明。"""
BLIND = """匿名初审。只交 action=observe，summary(最重要的决定或疑点)，motif(能认出的动作及再现小节或未发现)，swap(可互换区间或无)，space(持续的单轴或固定分区或无)。每项限一句。核查实际音乐与完整动作，勿依据单一双押下结论。"""
DECIDE = """复核实际成谱。对 checks 的所有编号一次作决定。S 为整段动作和衔接，核实持续动作有无退化。L 为两处关联，核实中心动作、回归、分流和应有的递进。X 复核单轴与左右分区，区分有意复现和无关段反复坍缩。审核采音、体力和手序。若核心动作丢失、递进不能辨认、长期惯性或技术问题，果断退回。不得以说明代替修复。避免无依据的求异。
只交 action=critique，pass(通过的编号数组)，repair(需修的数组，每项 id, section 目标段号, bars 全曲小节号闭区间数组, reason 一句核心原因和修改方向)，summary(一句最终决定)。每个编号恰好一次。通过不写分析。"""
FINAL = """听整曲击音、核实实际谱文与段首尾、采音及体力。可用 action=revisit,section(段号),summary(小节与修正目标)，必要时附 reselect=true,queries。独审退回与阻断项必须修正，不能解释通过。保留的内无、外无或叠键必须在 riskReview 按警告编号用一句说明手序原因。满意且无待修项只交 action=finish,satisfied=true,summary(一句决定)，有需要才附 riskReview。"""


def frame(job, instruction, payload):
    peer = job['stage'] == 'critique'
    # extras.prepare attaches the actual requested media. Keep the decision protocol in charge.
    instruction = instruction.split('[[end]]', 1)[0]
    if listening.active(job) and job['stage'] in listening.STAGES:
        for key in ('stemProfile','lyricCandidates','recentInspections','extraListening','toolResult'):
            payload.pop(key,None)
        return listening.ROLE,instruction,payload
    if voice.active(job) and job['stage'] in voice.STAGES:
        for key in ('stemProfile','lyricCandidates','recentInspections','extraListening','toolResult'):
            payload.pop(key,None)
        if not job['audio']:
            instruction+=' 未授权音频，不能假装听到声音。'
        return voice.ROLE, voice.RULE+'\n'+instruction, payload
    if rehearsal.enabled(job):
        if voice.active(job) and not listening.active(job):
            instruction+= ' 每组乐句严格只采一种音色，同一声部内无音留白，切换按声部计划执行。'
        if peer:
            instruction += (
                ' 核对星星原型的类型、分支与多段接法，改成简单轨、强塞采音或破坏休息须退回。'
            )
        else:
            if job['stage'] not in ('sample', 'sample_review'):
                instruction += '\n' + rehearsal.RULE
            if job['stage'] in ('understand', 'plan'):
                if listening.active(job):
                    instruction+=' 先按音乐规划完整段落。随后会单独选轨、分离音色和听音定点。'
                else:
                    instruction += sampling.FORM.replace('主辅声部','单一声部') if voice.active(job) else sampling.FORM
                instruction += (
                    '有明确的段首留白或段尾释放时，可在段内用 referenceBars=[全曲起小节,止小节]指定'
                    '主参考连续覆盖的主体，至少四小节，能满八小节时取八小节以上。'
                    '留白区不继承参考的动作密度和跨度，仍整段写入，不拆成小拼片。'
                )
            if payload.get('lockedTiming') or job['stage'] in ('final', 'review'):
                instruction += '\n' + (sampling.SELECTIVE if sampling.flexible(job) else sampling.LOCK)
        if job['stage'] in ('sample','sample_review'):
            trail=[]
            for e in job['history']:
                if e.get('tool')=='resample':
                    trail.append(dict(request=e['summary'],turn=e['turn']))
                elif e.get('tool')=='sample' and trail and 'section' not in trail[-1]:
                    trail[-1].update(section=e['section'],result=e['summary'],completed=e['turn'])
            if trail:
                payload['samplingRevisionTrail']=trail[-12:]
                instruction+=' samplingRevisionTrail 是同一任务内的重听决定与后续提交，已解决的项目仅在有新证据时重新打开。'
        if sampling.flexible(job) and (peer or job['stage'] in ('review','final')):
            instruction += '\n' + sampling.REVIEW_SELECTION
        elif peer:
            instruction += ' 核对峰值是否维持至实际释放点、是否用尾音掩盖泄力。体力超限先检查此前铺垫，不得要求移动已锁点位。'
        for key in ('media', 'extraListening'):
            if key in payload:
                payload[key] = {
                    k: v
                    for k, v in payload[key].items()
                    if k not in ('transients', 'transientsGuide', 'bars', 'guide')
                }
        payload.pop('stemProfile', None)
    if rehearsal.enabled(job) and job['stage'] in ('sample','sample_review'):
        # The author gets a new context every turn. A mix listen should not erase
        # a previously served stem from this section's inspection history.
        served = []
        for entry in reversed(job['history']):
            if entry.get('stage') != job['stage'] or entry.get('tool') not in ('listen','stem','lyrics'):
                break
            if entry.get('observed',{}).get('error'):
                continue
            request=entry.get('request',{})
            served.append(dict(source=request.get('source',entry['tool']),
                               start=request.get('start'),end=request.get('end'),
                               summary=entry.get('summary','')[:100]))
        if served:
            payload['completedListening']=served[:10][::-1]
            instruction+=' completedListening 是本段已完成的取证，勿重复相同的混音与分轨循环。'
            if len(served)>=4:
                instruction+=' 请根据已收到的材料完成当前阶段的提交。'
    if slide_start.allowed(job):
        instruction += '\n' + slide_start.EXCEPTION
        if peer:
            instruction += ' H 编号为需核实引导的启动例外。'
    else:
        instruction += '\n' + slide_start.RULE
        if peer:
            instruction += slide_start.REVIEW
    if not peer:
        payload['controls'] = job['controls']
        if job['stage'] in ('understand', 'plan', 'compose', 'transfer', 'adapt'):
            payload['criteria'] = dict(
                freedom=(
                    '保留全部路径类型与连续关系，允许按音乐灵活调整副手和节奏。'
                    if rehearsal.enabled(job) and job['controls']['autonomy'] == 'high'
                    else arranger.FREEDOM[job['controls']['autonomy']]
                ),
                metrics=arranger.GUIDE,
            )
        if job['stage'] in ('understand', 'plan', 'sample') and not listening.active(job):
            payload['listeningPrinciples' if rehearsal.enabled(job) else 'rhythmGuide'] = (
                job['rhythmSkill']
                .replace('对每句用一行', '对每段用一行')
                .split('输出精简的乐句图')[0]
            )
        if job['stage'] == 'sample':
            payload['listeningPrinciples'] = payload['listeningPrinciples'].split(
                '## 用时间关系借鉴滑星'
            )[0]
        if job.get('diagnostic'):
            payload['correction'] = job['diagnostic']
        if job.get('lyrics'):
            instruction += ' 可 action=lyrics,start,end 核对歌词候选。'
    if job.get('stems'):
        instruction += '，可 action=stem,stem(vocals/drums/bass/other),start,end 复听分轨。'
    if payload.get('scoreSoFar') and job.get('handsEnabled', True):
        instruction += ' 可 action=hands,start,end 查实际手序。'
    if job.get('pendingTool', {}).get('source'):
        instruction += ' 当前音频替换为 toolResult 标明的片段。'
    if hand_review.active(job):
        instruction += hand_review.prompt(job,payload)
    if job.get('preview'):
        instruction += ' 可 action=preview,start,end 回看。'
    instruction += ' 可 action=listen,start,end 复听原曲，单次至多150秒。'
    if job.get('sampling',{}).get('referenceRevision'):
        instruction+=' 使用工程采音参考。exactSeconds 逐行给出非整格小节和该小节的精确曲内秒，优先于近似格号。longSounds 为长音起尾秒，尾点不额外起音。'
    return REVIEWER if peer else AUTHOR, instruction, payload


def line(x, key):
    value = x.get(key)
    if not isinstance(value, str) or not value.strip():
        raise ValueError(f'缺少 {key}')
    return value.strip()


def set_plan(folder, job, answer, meta):
    raw = answer['segments']
    if not raw or any('phrases' in s for s in raw):
        raise ValueError('按完整段落提交，删除逐句分解')
    proposal = dict(answer, segments=[dict(s, intent=line(s, 'motion')) for s in raw])
    plan = songform.validate(proposal, meta['duration'])
    segs = plan['segments']
    for i, (s, x) in enumerate(zip(segs, raw)):
        for key in ('voice', 'rhythm', 'mood', 'effort', 'motion'):
            s[key] = line(x, key)
        if (
            s['barCount'] < 4
            and i
            and segs[i - 1]['barCount'] < 4
            and segs[i - 1]['meter'] == s['meter']
            and segs[i - 1]['bpm'] == s['bpm']
        ):
            raise ValueError('请合并相邻短段并在整段内处理转折')
        turns = x.get('turns') or []
        edges = [s['fromBar'], *turns, s['toBar'] + 1]
        if turns and (s['barCount'] < 16 or any(y - x < 8 for x, y in zip(edges, edges[1:]))):
            raise ValueError('请只为长段登记相距至少八小节的副段，不逐句拆分')
        if rehearsal.enabled(job) and x.get('referenceBars'):
            a, b = x['referenceBars']
            if not (
                type(a) is int
                and type(b) is int
                and s['fromBar'] <= a <= b <= s['toBar']
                and b - a >= 3
            ):
                raise ValueError('referenceBars 必须在段内连续覆盖至少四小节')
            s['referenceBars'] = [a, b]
        if rehearsal.enabled(job):
            s['hasPeak'] = x.get('hasPeak') is True
            s['audioEnd'] = meta['duration']
        s.update(turns=turns, searches=[{}] if rehearsal.enabled(job) else [x.get('query') or {}])
    links = []
    for k, l in enumerate(plan['returns']):
        mode = l.get('mode', 'compare')
        if mode not in ('adapt', 'copy', 'compare'):
            raise ValueError('关联 mode 应为 adapt、copy 或 compare')
        links.append(
            dict(l, id=f'L{k+1}', mode=mode, keep=line(l, 'keep'), change=line(l, 'change'))
        )
    candidate = dict(job, plan=plan)
    budget.init(folder, candidate)
    b = candidate['budget']
    # A short transition is not an opportunity for an independent style assignment.
    b['windows'] = [w if s['barCount'] >= 4 else [] for s, w in zip(segs, b['windows'])]
    b['count'] = sum(map(len, b['windows']))
    for k in ('mixed', 'lead'):
        b[k + 'Min'] = math.ceil(job['controls'][k] * b['count'] / 100)
    values = [x if w else dict(x, mixed=0, lead=0) for x, w in zip(raw, b['windows'])]
    for s, allocation in zip(segs, budget.allocate(candidate, dict(sections=values))):
        s['allocation'] = allocation
    rec = songform.analyze(folder, plan)
    rec['returns'] = links
    job.update(
        plan=plan,
        layout=dict(links=links, summary=answer['summary']),
        budget=b,
        axisPeers=axes.calibrate(folder, candidate),
        recording=rec,
        parts=[''] * len(segs),
        movements=[dict(generation=0, attempted=[], groups=[], uses=[]) for _ in segs],
        analysis=dict(summary=answer['summary'], bpm=plan['bpm'], first=plan['first']),
        repairs=[],
        accepted=[],
        whole=False,
        groupRepairs=[],
        index=0,
    )
    if rehearsal.enabled(job):
        sampling.init(job)
        if job.get('useOnsets'):
            onsets.apply_to_job(folder,job,required(folder/onsets.FILE))
            stage_section(job,0)
            if job.get('pauseAfterSampling') and job['mode']!='review':
                job.update(status='review',checkpoint='sample_review')
    else:
        stage_section(job, 0)
    if job['mode'] == 'review':
        job.update(status='review', checkpoint='plan')


def stage_section(job, i):
    sampling.ensure_locked(job)
    item = job['movements'][i]
    item['derived'] = source.derive(job, i)
    short = job['plan']['segments'][i]['barCount'] < 4
    if item['derived'] or short:
        item['reason'] = '沿用本曲已写段落' if item['derived'] else '承接相邻乐段'
    job.update(index=i, stage='compose' if short or item['derived'] else 'select')
    if rehearsal.enabled(job) and item['derived']:
        job['stage'] = 'adapt'
    elif job.get('arrangementVersion')==10 and item.get('inheritedSelection') and item['groups']:
        job['stage']='transfer'


def search_again(item, answer):
    queries = answer.get('queries') or [{}]
    if not isinstance(queries, list) or not all(isinstance(q, dict) for q in queries):
        raise ValueError('queries 应是检索条件数组')
    item.update(generation=item['generation'] + 1, queries=queries)
    for key in (
        'imitation',
        'failedStudy',
        'inheritedSelection',
        'studyMotion',
        'motionRetry',
        'motionTried',
        'studyTurn',
        'studyAlignment',
        'studyWarnings',
        'rejected',
        'fallback',
        'original',
    ):
        item.pop(key, None)
    item.pop('expand', None)


def choose(folder, job, answer, pool):
    sampling.ensure_locked(job)
    i = job['index']
    seg = job['plan']['segments'][i]
    item = job['movements'][i]
    action = answer['action']
    if action == 'search':
        search_again(item, answer)
        return
    if action == 'study':
        picks = answer['picks']
        if not picks or not all(k in pool for k in picks):
            raise ValueError('请用本轮候选编号')
        item['expand'] = picks
        return
    if action == 'original' and (
        not pool or (not rehearsal.enabled(job) and item['generation'] > 0)
    ):
        item.update(groups=[], uses=[], reason=line(answer, 'summary'), original=True)
    else:
        if action != 'select' or answer.get('pick') not in pool:
            raise ValueError('请选一个完整候选或发起 search')
        key = answer['pick']
        r = pool[key]
        if rehearsal.enabled(job):
            fit = rehearsal.candidate(job, i, r)
            if fit['insufficientStarts']:
                raise ValueError(
                    '主参考的起星时刻数无法满足本段已分配窗口。请换选或重搜，不改参考的星星类型。'
                )
            if 'at' not in answer:
                answer['at'] = fit['suggestedAt']
            lo, hi = rehearsal.span(seg)
            if not lo <= int(answer['at']) <= hi - r['bars'] + 1:
                raise ValueError('主参考超出事先规划的连续主体范围')
        if rehearsal.enabled(job):
            a = int(answer['at']) - seg['fromBar']
            capacity, required, _, _ = sampling.reference_fit(job, i, r['events'], a, r['bars'])
            if sampling.flexible(job):
                required = max(1, len(rehearsal.topology(r['events'])))
            if required > capacity:
                if sampling.flexible(job):
                    raise ValueError(f'可用点 {capacity} 个，无法容纳参考的必要起音或起星组，换位置或重选')
                raise ValueError(
                    f'参考有 {required} 个起音组，锁定范围仅 {capacity} 个点，请重选整组'
                )
        g = source.protect(
            r,
            seg,
            i,
            job['controls']['autonomy'],
            line(answer, 'summary'),
            int(answer.get('at', seg['fromBar'])),
        )
        g['pick'] = key
        if rehearsal.enabled(job):
            g['retimed'] = True
            if sampling.flexible(job):
                g['allowReduction'] = True
                g['minTotal'].pop('hits', None)
        use = {
            k: r[k]
            for k in ('id', 'clip', 'start', 'end', 'title', 'designer', 'version', 'bpm', 'bars')
        }
        use.update(pick=key, source=g['source'], ranges=[g['target']], borrow=g['intent'])
        item.update(
            groups=[g], uses=[use], reason=g['intent'], sourceAxis=axes.measure(r['events'])
        )
        if r['bars'] < min(8, seg['barCount']):
            item['fallback'] = '完整长段检索无匹配，使用同一连续核心发展'
        item['attempted'].append(use)
        path = composition.path(folder, job, i)
        write(path / f"sources-{item['generation']}.json", {key: r})
        write(path / f"groups-{item['generation']}.json", [g])
    item['selectTurn'] = len(job['actions'])
    job['stage'] = 'transfer' if rehearsal.enabled(job) and item['groups'] else 'compose'


def overview(job):
    return [
        dict(
            section=i + 1,
            span=[s['fromBar'], s['toBar']],
            name=s['name'],
            motion=s['motion'],
            rhythm=s['rhythm'],
            effort=s['effort'],
        )
        for i, s in enumerate(job['plan']['segments'])
    ]


def compact(audit):
    return dict(
        failures=audit['failures'],
        warnings=audit['warnings'],
        habits=[(x['bars'], x['label']) for x in audit['habits']][:8],
        counts=audit.get('v6', {}).get('style'),
        **({'timing': dict(audit['timing'], sections=[
            sampling.review_row(row) for row in audit['timing']['sections']
        ])} if 'timing' in audit else {}),
        effort=audit.get('v6', {}).get('pressure'),
        hands=audit.get('handLoad'),
        **({'motion': hand_review.short(audit['ergonomics'], 8)} if 'ergonomics' in audit else {}),
        space=audit.get('axes', {}).get('sections', []),
    )


def revisit(job, i, reason, answer):
    if i not in range(len(job['parts'])) or not job['parts'][i]:
        raise ValueError('退回目标不在已写段落中')
    job.update(index=i, stage='compose', revisionRequest=reason, whole=False)
    item = job['movements'][i]
    item.pop('rejected', None)
    item['derived'] = [] if item['groups'] and rehearsal.enabled(job) else source.derive(job, i)
    if rehearsal.enabled(job) and (item.get('imitation') or item['derived']):
        job['stage'] = 'adapt'
    if answer.get('reselect') and job['plan']['segments'][i]['barCount'] >= 4:
        search_again(item, answer)
        item.update(derived=[], uses=[], groups=[], sourceAxis=None)
        job['stage'] = 'select'


def save_section(folder, job, answer, manual=False):
    sampling.ensure_locked(job)
    i = job['index']
    seg = job['plan']['segments'][i]
    item = job['movements'][i]
    text = source.copied_text(job, i) if answer['action'] == 'copy' else line(answer, 'text')
    if answer['action'] not in ('write', 'copy'):
        raise ValueError('请用 write 提交完整当前段')
    prior = job['parts'][i]
    attempt = dict(turn=len(job['actions']), proposal=dict(answer, text=text), passed=False)
    path = composition.path(folder, job, i)
    try:
        report = music_review.excerpt(job, i, text)
        attempt['audit'] = report
        item['report'] = report
        if report['failures']:
            raise ValueError(' / '.join(report['failures'][:10]))
        if hand_review.active(job) and not manual:
            hand_review.recheck(job,i,text,answer,report,attempt)
        if prior:

            def cells(t):
                result = {}
                for sec, _, token in chart.timing(t, 0, t.strip().endswith('E'))['events']:
                    b = seg['fromBar'] + int((sec + 0.00002) / seg['barSeconds'])
                    result.setdefault(b, []).append((sec, token))
                return result

            a, b = cells(prior), cells(text)
            diff = {k for k in set(a) | set(b) if a.get(k) != b.get(k)}
            if not diff:
                raise ValueError('返修必须实际改动')
            arranger.repaired(job, i + 1, diff)
            job['repairs'].append(
                dict(
                    section=i + 1,
                    reason=job.get('revisionRequest', '手动修订'),
                    changedBars=sorted(diff),
                    response=answer.get('summary'),
                )
            )
            for link in job['layout']['links']:
                if any(link['firstBar'] <= bar < link['firstBar'] + link['bars'] for bar in diff):
                    link['sourceChanged'] = sorted(diff)
            job['groupRepairs'] = [r for r in job['groupRepairs'] if r['section'] != i + 1]
        item.pop('motionRetry',None)
        attempt['passed'] = True
    except (ValueError, TypeError, KeyError) as e:
        item['rejected'] = text
        attempt['error'] = str(e)
        raise
    finally:
        count = item['attempts'] = item.get('attempts', 0) + 1
        write(path / f'compose-{count:03}.json', attempt)
    item.pop('rejected', None)
    if rehearsal.enabled(job):
        item['slideEvents'] = report['slideEvents']
        item['releaseTimes'] = report['releaseTimes']
    item.update(draft=text, writeTurn=len(job['actions']))
    job['parts'][i] = text
    job.pop('revisionRequest', None)
    job.pop('blindDecision', None)
    job.pop('peerNotes', None)
    if manual:
        return
    if not all(job['parts']):
        stage_section(job, job['parts'].index(''))
    elif job['groupRepairs']:
        row = job['groupRepairs'][0]
        revisit(job, row['section'] - 1, row['finding'], {})
    else:
        job.update(stage='inspect', whole=True, inspect=[])
    if job['mode'] == 'review':
        job.update(status='review', checkpoint='compose')


def checks(job):
    audit = job['musicAudit']
    items = {}
    for i, s in enumerate(job['plan']['segments']):
        m = job['movements'][i]
        entry = dict(
            section=i + 1,
            bars=[s['fromBar'], s['toBar']],
            motion=s['motion'],
            effort=s['effort'],
            primary=m.get('reason'),
        )
        if m['groups']:
            entry.update(
                source=m['groups'][0]['sourceBars'],
                actual=next(g['perBar'] for g in audit['v6']['groups'] if g['id'] == f'S{i+1}'),
            )
        if rehearsal.enabled(job):
            entry['paths'] = [c for c in audit['routeAudit']['checks'] if c['section'] == i + 1]
            entry['timing'] = sampling.review_row(audit['timing']['sections'][i])
            entry['peaks'] = job['sampling']['sections'][i]['peaks']
            if voice.active(job):
                entry['voiceSpans']=voice.portions(job,s)
        if audit.get('ergonomics'):
            entry['motionCheck'] = [x for x in audit['ergonomics'].get('issues',[]) if x['section']==i+1][:3]
        items[f'S{i+1}'] = entry
    for link in job['layout']['links']:
        items[link['id']] = link
    for k, row in enumerate(audit.get('slideStart', {}).get('exceptions', []), 1):
        n = next(
            i
            for i, s in enumerate(job['plan']['segments'], 1)
            if s['fromBar'] <= row['bar'] <= s['toBar']
        )
        items[f'H{k}'] = dict(row, section=n)
    for s in audit['axes']['sections']:
        if s['flag']:
            items['X' + str(s['section'])] = s
    return items


def verdict(job, answer):
    if answer.get('action') != 'critique':
        raise ValueError('请给出独审决定 critique')
    items = checks(job)
    done = list(answer['pass'])
    if not slide_start.allowed(job) and any(k.startswith('H') for k in done):
        raise ValueError('未经授权的启动等待改动必须退回')
    repairs = []
    for row in answer['repair']:
        k = row['id']
        check = items[k]
        n = int(row['section'])
        a, b = row['bars']
        if not 1 <= n <= len(job['parts']):
            raise ValueError('退回段号错误')
        seg = job['plan']['segments'][n - 1]
        if not (seg['fromBar'] <= a <= b <= seg['toBar']):
            raise ValueError('请把退回小节范围限定在对应的段内')
        if k.startswith('L'):
            if not any(
                a <= check[p] + check['bars'] - 1 and b >= check[p]
                for p in ('firstBar', 'againBar')
            ):
                raise ValueError('关联段返修必须涉及实际回归范围')
        elif n != check['section']:
            raise ValueError('退回编号和段号不一致')
        repairs.append(dict(id=k, section=n, bars=[a, b], finding=line(row, 'reason')[:150]))
        done.append(k)
    if set(done) != set(items) or len(done) != len(items):
        raise ValueError('pass 和 repair 应恰好覆盖 ' + ','.join(items))
    job['groupRepairs'] = repairs
    job['peerReport'] = dict(
        revision=job['revision'],
        turn=len(job['actions']),
        summary=line(answer, 'summary')[:120],
        blind=job['blindDecision'],
        passed=answer['pass'],
        repair=repairs,
    )
    job.setdefault('independentReviews', []).append(job['peerReport'])
    job.pop('peerNotes', None)
    if repairs:
        first = repairs[0]
        revisit(job, first['section'] - 1, first['finding'], {})
    else:
        job['stage'] = 'final'


def read_media(folder, job, meta, seg=None):
    a, b = job.get(
        'window',
        [
            max(0, seg['start'] - seg['barSeconds']) if seg else 0,
            min(meta['duration'], seg['end'] + seg['barSeconds']) if seg else meta['duration'],
        ],
    )
    args = (seg['bpm'], seg['start']) if seg else ()
    obs, imgs, wav = perception.listen(
        folder,
        meta,
        a,
        b,
        *args,
        overview=seg is None,
        native_audio=job['audio'],
        images=job['images'],
    )
    if job['audio'] and not wav and b - a > 150:
        wav = perception.wav(folder, a, 150)
        obs['audioWindow'] = [a, a + 150]
    obs.pop('bars', None)
    return obs, imgs, wav


def ask(folder, job, config):
    from . import conductor as c

    stage = job['stage']
    i = job['index']
    meta = c.read(folder / 'analysis.json')
    pool = None
    if listening.active(job) and stage in listening.STAGES:
        return listening.ask(folder,job,config),None
    if voice.active(job) and stage in voice.STAGES:
        return voice.ask(folder,job,config),None
    if stage in ('understand', 'plan'):
        media, imgs, wav = read_media(folder, job, meta)
        if rehearsal.enabled(job):
            ctx = dict(media=media, observations=job['observations'])
            prompt = PLAN.replace('，可选 query(一组检索条件)', '')
            if voice.active(job) and not listening.active(job):
                prompt = prompt.replace('voice(主辅与舍弃)','voice(单一主导音色意向)')+' '+voice.RULE
        else:
            menu = composition.catalog(folder)
            ctx = dict(
                media=media,
                availableTags=menu['tags'],
                levels=menu['levels'],
                likelyReturns=songform.initial(folder, meta, meta['duration']),
                observations=job['observations'],
            )
            prompt = PLAN + '\n' + composition.SEARCH
        if job.get('useOnsets'):
            ref=required(folder/onsets.FILE)
            grid=ref['bars']
            ctx['projectClock']=[[b['n'],b['start'],b['beats'],b['bpm']] for i,b in enumerate(grid)
                if i==0 or (b['beats'],round(b['bpm'],5))!=(grid[i-1]['beats'],round(grid[i-1]['bpm'],5))]
            ctx['referenceBars']=len(grid)
            prompt+=' 本工程已有确认的采音。沿用 projectClock 中的[小节,起秒,四分拍数,BPM]和总小节数，全曲覆盖，不重新采音。'
        if job.get('proposal'):
            ctx['lastPlan'] = job['proposal']
            prompt += ' 可用 action=amend, edits=[{section,fields}] 只修有误字段。'
    elif stage in ('sample', 'sample_review') and rehearsal.enabled(job):
        seg = job['plan']['segments'][i] if stage == 'sample' else None
        media, imgs, wav = read_media(folder, job, meta, seg)
        state = job['sampling']
        ctx = dict(
            wholePlan=overview(job),
            relations=job['layout']['links'],
            media=media,
            pressure=job['budget']['pressure'],
        )
        if stage == 'sample':
            ctx.update(
                segmentIndex=i + 1,
                activeSegment=seg,
                revision=state.get('request'),
                previous=sampling.view(job, i),
                earlier=[sampling.view(job, n) for n in range(i)],
            )
            prompt = sampling.LISTEN
        else:
            ctx.update(
                pulsePlan=[sampling.view(job, n) for n in range(len(job['parts']))],
                tapProjection=state['tapProjection'],
                questions=state['questions'],
                failures=state['failures'],
                capacity=state['capacity'],
                minimum={k: job['budget'][k] for k in ('mixedMin', 'leadMin')},
            )
            prompt = sampling.CONFIRM
    elif stage in ('select', 'compose', 'transfer', 'adapt'):
        sampling.ensure_locked(job)
        seg = job['plan']['segments'][i]
        item = job['movements'][i]
        media, imgs, wav = read_media(folder, job, meta, seg)
        ctx = dict(
            wholePlan=overview(job),
            segmentIndex=i + 1,
            activeSegment=seg,
            relations=job['layout']['links'],
            media=media,
            compareWith=source.derive(job, i, compare=True),
            pressure=job['budget']['pressure'],
            workingCopies=item.get('derived', []),
            previousEnd=job['parts'][i - 1].strip().splitlines()[-3:] if i else [],
            nextEntry=job['parts'][i + 1].splitlines()[:3] if i + 1 < len(job['parts']) else [],
            repair=job.get('revisionRequest'),
            mandatory=[x for x in job['groupRepairs'] if x['section'] == i + 1],
        )
        if rehearsal.enabled(job):
            ctx['lockedTiming'] = sampling.view(job, i)
            if voice.active(job):
                ctx['voiceSpans']=voice.portions(job,seg)
            ctx['incomingEnds'] = [
                t
                for m in job['movements'][:i]
                for t in m.get('releaseTimes', [])
                if seg['start'] - sampling.EPS <= t < seg['end'] - sampling.EPS
            ]
        if stage == 'select':
            pool = source.offer(folder, job, i)
            ctx.update(
                pool={k: source.card(r) for k, r in pool.items()},
                queries=item.get('queries', seg['searches']),
                problems=item.get('searchProblems'),
                catalog=composition.catalog(folder),
                expanded={
                    k: composition.card(pool[k]) for k in item.get('expand', []) if k in pool
                },
            )
            prompt = SELECT + '\n' + composition.SEARCH
            if rehearsal.enabled(job):
                for key, r in pool.items():
                    ctx['pool'][key]['fit'] = rehearsal.candidate(job, i, r)
                prompt += (
                    ' 仿写前查看 fit。shapes 表示整段路径种类，cw/ccw 表示实际顺逆方向，空格分隔连接步骤。'
                    'targetPoints 为锁定点数，sourceGroups 为源起音组数，tails 是可用尾音数，'
                    'direct 是原节奏已合拍的点数。优先能自然迁入的整组。'
                    'projectedMixed 与 projectedLead 仅估计原样迁入的覆盖。tooManyGroups 或 insufficientStarts 为真须换选或重搜。仅无候选允许 original。'
                )
                if sampling.flexible(job):
                    prompt += ' targetPoints 是可用位置上限。sourceGroups 可多于它，密集组可整体减密，但起星分组必须容纳。'
        else:
            prompt = WRITE + (' 本段为末段。' if i == len(job['parts']) - 1 else ' 本段不要 E。')
            ctx.update(
                currentText=job['parts'][i],
                previousAttempt=item.get('rejected'),
                previousCheck=(
                    compact(item['report']) if item.get('rejected') and item.get('report') else None
                ),
                **(
                    {}
                    if rehearsal.enabled(job)
                    else dict(recording=job['recording']['bars'][seg['fromBar'] - 1 : seg['toBar']])
                ),
            )
            if sampling.flexible(job):
                prompt = prompt.replace('确保承诺的高密段完整','保持乐句和核心动作的连贯')
            if rehearsal.enabled(job) and stage in ('transfer', 'adapt'):
                imitate, adapt = (rehearsal.IMITATE_SELECTIVE, rehearsal.ADAPT_SELECTIVE) if sampling.flexible(job) else (rehearsal.IMITATE, rehearsal.ADAPT)
                prompt = (
                    (imitate if stage == 'transfer' else adapt)
                    + rehearsal.FORM
                    + (
                        ' 本段为末段，独立一行 E。'
                        if i == len(job['parts']) - 1
                        else ' 本段不要 E。'
                    )
                )
                if stage == 'transfer':
                    ctx['previousAttempt'] = item.get('failedStudy')
                    ctx['previousCheck'] = None
                else:
                    ctx['imitation'] = item.get('imitation')
                    if item.get('derived'):
                        prompt += ' 若 workingCopies 完整覆盖且适合原样复用可直接 action=copy。'
            if item['groups']:
                g = item['groups'][0]
                ctx.update(
                    primary=composition.card(composition.sources(folder, job, i)[g['pick']]),
                    borrow=g['intent'],
                    target=g['target'],
                    required=g['minTotal'],
                    protected=g['sustained'],
                    carrierLimits=action_groups.carrier_limits(g),
                    minimumOverallSpanBars=g['minSpan'],
                    perBarMin=g['perBar'],
                )
                if rehearsal.enabled(job):
                    ctx['lockedRoutes'] = rehearsal.profile(g['events'])
                    previous=ctx.get('previousAttempt')
                    if previous and '未按顺序完整保留' in str(job.get('diagnostic','')):
                        try:
                            markers,_=music_review.parse_excerpt(job,i,previous)
                            grid=action_groups.normalize(markers,seg['start'],seg['barSeconds'])
                            dst=rehearsal.segment_index(grid,seg,*g['target'])
                            ctx['sequenceDiff']=sampling.group_differences(g['events'],dst)
                            ctx['sequenceDiff']['unit']='双方区间内从零计的归一化四分拍，按最长有序匹配定位缺组'
                        except (ValueError,TypeError,KeyError):
                            pass
                if rehearsal.enabled(job) and stage == 'adapt':
                    ctx['studyCheck'] = item.get('studyAlignment')
                    ctx['studyTiming'] = [sampling.review_row(row) for row in item.get('studyTiming', [])]
                    if item.get('studyWarnings'):
                        ctx['studyTechnical'] = item['studyWarnings']
                prompt += ' protected 格式是 [指标,相对起始小节从0计,结束不含,最低次数]。'
                if sampling.flexible(job):
                    prompt += ' 双押、长按、触摸的次数下限按实际减密比例折算，保留组合与跨度。滑轨结构不变。'
        if job.get('fullContext'):
            ctx['scoreSoFar'] = c.score(job)
            if not rehearsal.enabled(job):
                ctx['recording'] = job['recording']['bars']
        else:
            prompt += ' 可 action=read 查看当前全部已写谱文。'
    else:
        imgs, wav, evidence = c.attachments(folder, job)
        if stage == 'final' and job['audio'] and not wav and job.get('preview'):
            movie = job['preview']['movie']
            wav = perception.wav_file(folder / 'renders' / movie['take'] / movie['file'], 0, 150)
            evidence.update(clipStart=0, duration=150, audioIsRenderedMix=True)
        audit = job['musicAudit']
        ctx = dict(
            scoreSoFar=c.score(job),
            first=job['plan']['first'],
            level=job['plan']['level'],
            duration=meta['duration'],
            renderEvidence=evidence,
            warnings=audit['warnings'],
            slideStart=audit.get('slideStart'),
            syntax=job['check']['errors'],
        )
        if rehearsal.enabled(job) and stage != 'critique':
            ctx['lockedTiming'] = [sampling.view(job, n) for n in range(len(job['parts']))]
        if stage == 'critique':
            wav = perception.wav(folder, 0, min(meta['duration'], 150)) if job['audio'] else None
            evidence.update(
                audioIsRenderedMix=False, originalAudioWindow=[0, min(meta['duration'], 150)]
            )
            ctx['observations'] = job.get('peerNotes', [])
            if not job.get('blindDecision'):
                prompt = BLIND
            else:
                ctx.update(
                    firstDecision=job['blindDecision'],
                    checks=checks(job),
                    measures=compact(audit),
                    autonomy=job['controls']['autonomy'],
                )
                prompt = DECIDE
                served = {
                    r['request']['action']
                    for r in job.get('peerNotes', [])
                    if not r['observed'].get('error')
                }
                if job.get('handsEnabled', True) and 'hands' not in served:
                    prompt = '先用 action=hands 取证一个关键区间，仅报核查项。'
                elif job['stems'] and 'stem' not in served:
                    prompt = '先用 action=stem 复听一个关键声部，仅报核查项。'
            if job.get('diagnostic'):
                ctx['correction'] = job['diagnostic']
        else:
            prompt = FINAL
            ctx.update(
                segments=overview(job),
                relations=job['layout']['links'],
                measures=compact(audit),
                **(
                    {}
                    if rehearsal.enabled(job)
                    else dict(musicQuestions=[(x['kind'], x['bars']) for x in audit['questions']])
                ),
                mandatory=job['groupRepairs'],
            )
    return c.call_model(folder, job, config, prompt + '[[end]]', ctx, imgs, wav), pool


def advance(folder, job, config):
    from . import conductor as c

    stage, i = job['stage'], job['index']
    if stage == 'inspect':
        sampling.ensure_locked(job)
        c.inspect_work(folder, job)
        return job
    answer, pool = ask(folder, job, config)
    action = answer.get('action')
    summary = str(answer.get('summary') or action)[:160]
    visual = listening.active(job) and stage in listening.STAGES
    if not visual and not (voice.active(job) and stage in voice.STAGES) and extras.serve(folder, job, answer, c.score(job)):
        return job
    try:
        if visual:
            listening.decide(folder,job,answer)
        elif voice.active(job) and stage in voice.STAGES:
            voice.decide(folder,job,answer)
        elif action == 'listen':
            a, b = answer['start'], answer['end']
            if not 0 <= a < b <= c.read(folder / 'analysis.json')['duration'] + 0.001:
                raise ValueError('试听范围超出录音')
            job['window'] = [a, b]
            if stage in ('final', 'review'):
                job['pendingTool'] = dict(
                    action='listen',
                    source='original',
                    result=dict(source='original', window=[a, b]),
                    revision=job['revision'],
                    **{'for': stage},
                )
            job['observations'].append(summary)
        elif action == 'read' and stage in ('compose', 'select', 'transfer', 'adapt'):
            job['fullContext'] = True
        elif stage in ('understand', 'plan'):
            if action == 'amend':
                base = job['proposal']
                for e in answer['edits']:
                    base['segments'][int(e['section']) - 1].update(e['fields'])
                answer = base
            if answer.get('action') != 'plan':
                raise ValueError('请提交全曲 plan')
            job['proposal'] = answer
            set_plan(folder, job, answer, c.read(folder / 'analysis.json'))
            job.pop('proposal', None)
        elif stage in ('sample', 'sample_review') and rehearsal.enabled(job):
            sampling.commit(folder, job, answer)
        elif stage == 'select':
            choose(folder, job, answer, pool)
        elif stage in ('compose', 'transfer', 'adapt'):
            if action == 'reselect':
                item = job['movements'][i]
                search_again(item, answer)
                item.update(derived=[], groups=[], uses=[], sourceAxis=None)
                job['stage'] = 'select'
            elif stage == 'transfer':
                rehearsal.save(folder, job, answer)
            else:
                save_section(folder, job, answer)
        elif stage == 'critique':
            if not job.get('blindDecision'):
                if action != 'observe':
                    raise ValueError('先交匿名观察 observe')
                job['blindDecision'] = {
                    k: line(answer, k)[:100] for k in ('motif', 'space', 'swap', 'summary')
                }
            else:
                verdict(job, answer)
        elif action == 'revisit':
            revisit(job, int(answer['section']) - 1, summary, answer)
        elif action == 'finish' and answer.get('satisfied') is True:
            if rehearsal.enabled(job):
                sampling.ensure_locked(job)
                timing = job['musicAudit'].get('timing')
                if (
                    not timing
                    or timing['failures']
                    or job['musicAudit'].get('revision') != job['revision']
                ):
                    if sampling.flexible(job):
                        raise ValueError('须用当前修订版复核整曲并清除计划外起音')
                    raise ValueError('须按全曲锁定点位重新核验并修正，不可移动采音点')
            starts = job['musicAudit'].get('slideStart')
            if not starts or (starts['exceptions'] and not slide_start.allowed(job)):
                raise ValueError('必须先完成滑轨启动核查，修复非一拍启动')
            if (
                job['musicAudit']['failures']
                or job['check']['errors']
                or job['groupRepairs']
                or not job['preview']
            ):
                raise ValueError('存在未解决的问题，需 revisit')
            if job['reviewer'] and job.get('peerReport', {}).get('revision') != job['revision']:
                raise ValueError('本稿须独审')
            music_review.check_risks(job['musicAudit']['warnings'], answer)
            if hand_review.active(job):
                hand_review.signoff(job,answer)
            job.update(
                stage='done',
                status='review' if job['mode'] == 'review' else 'complete',
                final=dict(answer, level=job['plan']['level']),
                accepted=list(range(1, len(job['parts']) + 1)),
            )
        else:
            raise ValueError('应提交 finish 或 revisit')
        if action not in ('read', 'listen'):
            job.pop('window', None)
            job.pop('fullContext', None)
        job.pop('diagnostic', None)
        name = stage if stage in ('transfer', 'adapt') and action in ('write', 'copy') else action
        target = job['index'] if stage=='sample_review' and action=='resample' else i
        c.log(job, summary, tool=name, turn=len(job['actions']), section=target + 1)
        if action=='listen' and stage in ('sample','sample_review'):
            job['history'][-1]['request']=dict(source='original',start=a,end=b)
    except (ValueError, KeyError, TypeError, IndexError) as exc:
        job['diagnostic'] = str(exc)[:800]
        c.log(job, job['diagnostic'], tool='protocol', turn=len(job['actions']), section=i + 1)
        return job
    if job['stage'] in ('inspect', 'done'):
        c.publish(folder, job)
    return job
