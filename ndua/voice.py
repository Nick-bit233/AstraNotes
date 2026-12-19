"""One perceived source per musical phrase. Decisions come from listening, never peak picking."""
import base64
import io
import math
import re
import wave
from bisect import bisect_right

import numpy as np
from scipy.signal import resample_poly

from . import stems


ROLE = """你是舞萌采音谱师。仅使用当前录音与给定时间网格，只交一个 JSON，不输出推理过程。不查找、回忆或识别已有谱面，不用外部工具。只确定听觉事件，不考虑键位、配置、配额或等级填充。"""
STAGES = ('drum_listen','voice_plan','voice_route','sample','voice_check','sample_review')
RULE = """全程一组乐句只跟一种实际音色，鼓也只跟一种。以完整可辨的节奏型为先。轻音与重音同样可以承载节奏，保留连续音、同音再奏、弱起、切分、反拍、抢拍和跨小节的接句。切分若延过正拍，只取实际起音；休止、持续音、串音、残响不添点。不用其他声部补洞。以整句为单位随音乐结构、情绪和张力变化调节疏密。保留能听出同一句的节奏关系，不能逐音按响度筛选，也不无差别铺满。"""
DRUMS = """单听鼓组分轨。按 form 顺序每段给一句简明的鼓部观察，辨认能独立承担整句律动的单件鼓音，说明其节奏、休止、过门或推进的变化和所在小节。辨清伴随细分和承担节奏的音色。若没有合适鼓音如实写明。这里只作候选，尚未听原混，不决定声部，不列具体点位。仅交 action=drum_listen、summary、drums（与 form 等长的字符串数组）。"""
PLAN = """通听原混，比较旋律和鼓的乐句。在主唱或主奏转弱、休止、间奏和段落连接处，优先判断鼓的稳定律动、切分或过门能否独立接管一组乐句。若鼓更能表现这一段就完整交给它，鼓也退场则允许留白。避免跟随伴奏细分掩盖旋律。不能为了填单个空隙而切换，也不预设鼓的占比。
仅交 action=voice_plan、summary、changes 数组。只记首次选定和真正切换处，跨段不换源就不重记。每项 {bar,beat,stem,name,reason}。bar 是全曲小节号，beat 是从 1 起的四分拍数字，首项从第1小节第1拍开始。stem 是最适合单听该音色的物理分轨，取 vocals、drums、bass、other 之一。name 是精确的单一中文音色名。drums 须指明具体一种鼓或镲，不允许笼统鼓组、多个鼓音拼合。other 内也只能跟一件具体乐器或一种具体合成音色。不同音色同属一个分轨也要登记切换。相同音色沿用同一个名字。
优先覆盖完整长乐句，通常至少四小节，绝不逐小节换轨。只有音乐主导权发生可听变化时才切换。reason 需明确原声部如何退让、新声部如何接管。常规从小节第一拍切换。极端情况下允许在小节内精确换轨，但必须另给 exception 说明为什么不能等到下个小节。不要输出音符或点位。"""
SHAPE = """ 还需提交 phrasing（与 form 等长的字符串数组），依次每段一句，写明原混中选用或放弃鼓音的听觉依据、情绪走势与计划保留的节奏型和疏密。drums 是该段的独立听鼓记录，按实际主导权决定。"""
ROUTE = """比较指定音色在哪条物理分轨里最完整。clips 是同一乐句依次播放的 mix 原混、other 和 vocals 三版的起秒；有些乐器或合成主音会落入 vocals。不得改动音色与乐句范围。仅在另一通道更完整时整组改派，不混合。只交 action=route，summary 和 changes 数组（仅列改派项 {id,stem,reason}，stem 仅 vocals 或 other，写实际依据）。无需改派则 []。"""
LISTEN = """附件按 voiceSpans 路由。按 name 逐句听，window 给出原曲的窗口起点，注意段首偏移。先在心里跟唱或敲出完整节奏，找重复动机及其变化，按实际音长和分组一次写完整段。连读中可辨的新音节、轻奏、主句的过渡音也要保持连续。速度快时选择能表现整句的节奏层级，必要时只在有音乐依据的整组作减法。起伏来自真实的乐句推进、密集与舒展、呼吸和切断。检查与前后句衔接，不补虚音。
只交 action=sample、summary(一句)、rhythm(节奏及变化一句)、bars、peaks。bars 每个小节一行 [D,格号,...]，D 为全音符分母，格号从0起严格递增，小节格数=beats*D/4。精确表示原有切分和连音，空小节只交 [D]。peaks 仅在该声部有持续峰值时标 {start:[全曲小节号,格号],release:[全曲小节号,格号]} 的数组，否则 []。释放点不含在峰值区间内，支持下一小节第0格。不要请求工具。"""
VERIFY = """独立复听该声部。通常前一遍为所选分轨，短暂停顿后第二遍为同一段加提示音，window 是原曲偏移。跟唱或敲出整句，再逐组核对提示音是否保留同样的长短、连贯性、起伏和停顿。双向检查漏音与多音。补回可听出却被漏掉的弱起、切分、同音再奏、过渡音或成组连续音，不能因弱或快就删除。删掉明确无起音、借其他声部、把延音重复点按的误点。所有改动必须来自 voiceSpans 指定的唯一音色。返回 action=voice_check，add 和 remove 数组（均为 [全曲小节号,该小节原分音的零起格号] 的列表，没有则 []），summary 一句写听觉依据。改拍同时删旧加新。整组偏差、原网格表达不了或分轨有误时返回 action=resample,summary 指明小节与要重定的节奏型。"""
CONFIRM = """对照全曲和点位，核实每次声部交接、重复乐句的节奏关系和情绪起伏。确认旋律有没有被采碎，切分是否回到了正拍，有无过度细分、串音或提前泄力。弱起与过渡音不必有重音才能成立。仅凭格子空或密不改点。确有问题只交 action=resample,section,summary，给出段号、具体小节与修订目标。通过交 action=lock,summary,keep，keep 是 questions 中每个编号的实际音色与节奏依据。不得跨声部补音，不检索、不写谱、不请求工具。"""


def active(job):
    return job.get('singleVoice') is True and job.get('arrangementVersion') in (8, 9, 10)


def timeline(segments):
    return [dict(bar=k,start=round(s['start']+(k-s['fromBar'])*s['barSeconds'],7),
                 seconds=s['barSeconds'],beats=s['beats'],bpm=s['bpm'])
            for s in segments for k in range(s['fromBar'],s['toBar']+1)]


def validate(segments,changes):
    rows=timeline(segments)
    if not isinstance(changes,list) or not changes:
        raise ValueError('请给出从第一小节开始的采音声部')
    if len(changes)>max(1,math.ceil(len(rows)/4)):
        raise ValueError('切换过密，每四小节平均最多一个连续声部区间')
    spans=[]
    inside=[]
    for x in changes:
        if not isinstance(x,dict):
            raise ValueError('声部区间需要对象')
        b=x.get('bar')
        beat=x.get('beat',1)
        if type(b) is not int or not 1<=b<=len(rows) or type(beat) not in (int,float) or not 1<=beat<rows[b-1]['beats']+1:
            raise ValueError('请使用范围内的全曲小节号与从1起的四分拍')
        if not spans and (b!=1 or beat!=1):
            raise ValueError('首次选定从 B1:1 开始，未响时留空')
        stem=x.get('stem')
        name=str(x.get('name') or '').strip()
        if stem not in ('vocals','drums','bass','other') or not name or len(name)>20:
            raise ValueError('需要物理分轨和一个明确的音色名')
        if re.search(r'[+＋&＆/／、,，|｜;；与及或兼混叠]|和(?!声|弦)|加上|搭配',name) or name in ('鼓组','架子鼓','鼓点','鼓','鼓轨','电子鼓组','其他','伴奏','其他配器','电子音','主旋律','乐器','other','乐队','综合','全奏'):
            raise ValueError(f'B{b} {name} 不是单一具体的采音声部')
        reason=str(x.get('reason') or '').strip()
        if len(reason)<(10 if spans else 4):
            raise ValueError(f'B{b} 需要具体听觉依据，说明主导权的交接')
        exception=str(x.get('exception') or '').strip()
        if beat!=1:
            if len(exception)<10 or (inside and b-inside[-1]<8):
                raise ValueError('小节内切换只限极少数情形，必须说明为何不可等到小节线，八小节内不允许再次切入')
            inside.append(b)
        row=rows[b-1]
        when=round(row['start']+(beat-1)*60/row['bpm'],7)
        pos=b+(beat-1)/row['beats']
        if spans:
            prev=spans[-1]
            if name==prev['name'] or (stem==prev['stem'] and stem not in ('other','drums')):
                raise ValueError(f'B{b} 同一音轨请跨段连续使用，不改名重复登记')
            if pos-prev['position'] < 2-1e-7:
                raise ValueError(f'B{b} 切换过近，至少保留两小节完整乐句')
            prev['end']=when
        spans.append(dict(bar=b,beat=beat,start=when,position=pos,stem=stem,name=name,reason=reason,exception=exception))
    if len(spans)>1 and len(rows)+1-spans[-1]['position']<2-1e-7:
        raise ValueError('最后一组不足两小节，勿临结束频繁切换')
    spans[-1]['end']=segments[-1]['end']
    return spans


def portions(job,seg):
    return [p for p in job['voicePlan'] if p['start']<seg['end']-.00001 and p['end']>seg['start']+.00001]


def at(spans,t):
    return spans[max(0,bisect_right([p['start'] for p in spans],t+.00001)-1)]


def render(folder,spans,a,b,rate=16000):
    mono=np.zeros(round((b-a)*rate),dtype=np.float32)
    for p in spans:
        begin=max(a,p['start'])
        end=min(b,p['end'])
        if end<=begin:
            continue
        with wave.open(str(stems.track(folder,p['stem'])),'rb') as f:
            sr=f.getframerate()
            loc=max(0,round(begin*sr))
            if loc>=f.getnframes():
                continue
            f.setpos(loc)
            data=f.readframes(max(1,round(end*sr)-loc))
            chunk=np.frombuffer(data,dtype='<i2').astype(np.float32).reshape(-1,f.getnchannels()).mean(axis=1)/32768
        if not len(chunk):
            continue
        if sr!=rate:
            g=math.gcd(sr,rate)
            chunk=resample_poly(chunk,rate//g,sr//g)
        start=round((begin-a)*rate)
        stop=min(len(mono),round((end-a)*rate),start+len(chunk))
        if stop<=start:
            continue
        track=chunk[:stop-start].copy()
        fade=min(len(track)//2,round(rate*.002))
        if fade:
            track[:fade]*=np.linspace(0,1,fade)
            track[-fade:]*=np.linspace(1,0,fade)
        mono[start:stop]=track
    return mono


def to_wav(mono,rate=16000):
    buf=io.BytesIO()
    with wave.open(buf,'wb') as f:
        f.setparams((1,2,rate,0,'NONE',''))
        f.writeframes(np.rint(np.clip(mono,-1,1)*32767).astype('<i2').tobytes())
    return 'data:audio/wav;base64,'+base64.b64encode(buf.getvalue()).decode('ascii')


def audio(folder,job,seg,review=None):
    a=max(0,seg['start']-.25)
    b=min(seg['audioEnd'],seg['end']+.2)
    x=render(folder,job['voicePlan'],a,b)
    x*=min(3,.78/max(.01,float(np.max(np.abs(x)))))
    ctx=dict(window=[a,b],voiceSpans=portions(job,seg))
    if review is not None:
        heard=x.copy()
        n=np.arange(440)
        tick=.22*np.sin(n*2*np.pi*1250/16000)*np.exp(-n/108)
        for t in review['points']:
            i=round((t-a)*16000)
            if 0<=i<len(x):
                heard[i:i+len(tick)]+=tick[:len(heard[i:i+len(tick)])]
        if len(x)<74*16000:
            ctx['repeatAt']=len(x)/16000+.5
            x=np.concatenate([x,np.zeros(8000),heard])
        else:
            x=heard
            ctx['clicksOnlyPass']=True
    return ctx,to_wav(x)


def silence(folder,job,seg,section):
    """Veto only near-silent neighborhoods on the chosen stem. Never propose positions."""
    if not job['stems']:
        return []
    out=[]
    for n,row in enumerate(section['bars'],seg['fromBar']):
        for k in row[1:]:
            from .sampling import slot
            t=slot(seg,n,row[0],k)
            lane=at(job['voicePlan'],t)
            with wave.open(str(stems.track(folder,lane['stem'])),'rb') as f:
                sr=f.getframerate()
                start=max(0,round(max(t,lane['start'])*sr))
                end=min(f.getnframes(),round(min(t+.064,lane['end'])*sr))
                if end<=start:
                    out.append([n,k])
                    continue
                f.setpos(start)
                y=np.frombuffer(f.readframes(end-start),dtype='<i2').astype(np.float32)
            if float(np.max(np.abs(y),initial=0))<105 or float(np.sqrt(np.mean(y*y)))<17:
                out.append([n,k])
    return out


def ask(folder, job, config):
    from . import conductor as c, perception, sampling
    stage=job['stage']
    meta=c.read(folder/'analysis.json')
    sections=job['plan']['segments']
    brief=[{k:s[k] for k in ('fromBar','toBar','start','end','meter','bpm')} for s in sections]
    if stage=='drum_listen':
        b=min(meta['duration'],150)
        wav=perception.wav_file(stems.track(folder,'drums'),0,b)
        ctx=dict(form=brief,window=[0,b],duration=meta['duration'],audioSource='drums')
        prompt=DRUMS
    elif stage=='voice_route':
        clips,wav=routing_test(folder,job)
        ctx=dict(clips=clips,existing=job['voicePlan'])
        prompt=ROUTE
    elif stage in ('voice_plan','sample_review'):
        a,b=0,min(150,meta['duration'])
        wav=perception.wav(folder,a,b) if job['audio'] else None
        ctx=dict(form=brief,window=[a,b],duration=meta['duration'])
        if stage=='voice_plan':
            prompt=PLAN
            if job.get('drumNotes'):
                ctx['drums']=job['drumNotes']
                prompt+=SHAPE
        else:
            state=job['sampling']
            if job['stems'] and job['audio'] and any(e['tool']=='resample' for e in job['history']):
                wav=to_wav(render(folder,job['voicePlan'],a,b))
                ctx['audioSource']='本轮按已选声部路由的分轨，核实疑点时以该声部独立音头为准'
            ctx.update(voiceSpans=job['voicePlan'],pulsePlan=[sampling.view(job,n) for n in range(len(sections))],
                       questions=state['questions'],failures=state['failures'],
                       revisionHistory=[e['summary']for e in job['history'] if e['tool']=='resample'][-10:])
            ctx['stemChecks']=[dict(section=n+1,review=r['review'],removed=r['removed'],added=r.get('added',[]))
                               for n,r in enumerate(state['sections'])]
            prompt=CONFIRM+' 已复听过的整段只有在出现新的明确听觉证据时才再次退回。'
            if job.get('phrasePlan'):
                ctx['phrasing']=job['phrasePlan']
            if not job.get('timingOnly'):
                ctx.update(capacity=state['capacity'],tapProjection=state['tapProjection'],
                           minimum={k:job['budget'][k] for k in ('mixedMin','leadMin')})
                prompt+='\n'+sampling.CONFIRM
    else:
        i=job['index']
        seg=sections[i]
        check=stage=='voice_check'
        draft=job.get('voiceDraft') if check else None
        if job['stems'] and job['audio']:
            ctx,wav=audio(folder,job,seg,draft)
        else:
            a,b=seg['start'],min(meta['duration'],seg['end'])
            ctx=dict(window=[a,b],voiceSpans=portions(job,seg),mixOnly=True)
            wav=perception.wav(folder,a,min(b-a,150)) if job['audio'] else None
        ctx.update(segmentIndex=i+1,segment=brief[i],beats=seg['beats'],barCount=seg['barCount'])
        if job.get('phrasePlan'):
            ctx['phrasing']=job['phrasePlan'][i]
        if check:
            ctx.update(bars=draft['bars'],silent=job['silentPoints'],
                       revision=job['sampling'].get('request'))
            prompt=VERIFY+' silent 中列出的无声点须全部删除，不能用其他音轨解释。'
            if ctx.get('mixOnly') or ctx.get('clicksOnlyPass'):
                prompt+=' 本次只有一遍，请按实际附件核查，不声称听过未附加的音轨。'
        else:
            ctx.update(request=job['sampling'].get('request'),hasPeak=seg.get('hasPeak',False))
            prompt=LISTEN
            if ctx['hasPeak']:
                prompt+=' 本段已登记有峰值，请标明。'
            if ctx.get('mixOnly'):
                prompt+=' 本次为原混，仍只准选取指定声部。'
    if job.get('diagnostic'):
        ctx['correction']=job['diagnostic']
    return c.call_model(folder,job,config,prompt+'[[end]]',ctx,[],wav)


def decide(folder,job,answer):
    from . import sampling
    stage=job['stage']
    action=answer['action']
    size=len(job['plan']['segments'])
    def observations(key):
        rows=answer.get(key)
        if not isinstance(rows,list) or len(rows)!=size or not all(isinstance(x,str) and x.strip() for x in rows):
            raise ValueError(f'{key} 须与 form 一一对应，给出 {size} 句简短的听觉判断')
        return rows
    if stage=='drum_listen':
        if action!='drum_listen':
            raise ValueError('需交 drum_listen 和 drums')
        job.update(drumNotes=observations('drums'),stage='voice_plan')
        return
    if stage=='voice_route':
        if action!='route' or not isinstance(answer.get('changes'),list):
            raise ValueError('请交 route 和 changes 列表')
        spans=[dict(r) for r in job['voicePlan']]
        changed=set()
        for change in answer['changes']:
            n=change['id']
            if type(n) is not int or n in changed or not 1<=n<=len(spans):
                raise ValueError('只能改派 clips 中的声部且不得重复')
            changed.add(n)
            row=spans[n-1]
            if row['stem'] not in ('other','vocals') or change['stem'] not in ('other','vocals') or not change['reason']:
                raise ValueError('只能依据实听改派 other 或 vocals')
            if change['stem']!=row['stem']:
                row.update(stem=change['stem'],routingReason=change['reason'])
        job.update(voicePlan=spans,stage='sample')
        job['sampling']['voices']=spans
        return
    if stage=='voice_plan':
        if action!='voice_plan':
            raise ValueError('请提交 voice_plan 和 changes')
        spans=validate(job['plan']['segments'],answer.get('changes'))
        route=False
        if job.get('drumNotes'):
            job['phrasePlan']=observations('phrasing')
            job['sampling'].update(phrasing=job['phrasePlan'],drums=job['drumNotes'])
            route=any(r['stem'] in ('other','vocals') for r in spans)
        job.update(voicePlan=spans,stage='voice_route' if route else 'sample',index=0)
        job['sampling']['voices']=spans
        return
    if stage=='sample_review':
        return sampling.commit(folder,job,answer)
    i=job['index']
    seg=job['plan']['segments'][i]
    if stage=='sample':
        if action!='sample':
            raise ValueError('请只提交 sample')
        draft=sampling.decode(seg,answer)
        job['voiceDraft']=draft
        job['voiceTurn']=len(job['actions'])
        job['silentPoints']=silence(folder,job,seg,draft)
        job['stage']='voice_check'
        return
    if action=='resample':
        job['sampling']['request']=answer['summary']
        job['stage']='sample'
        return
    if action!='voice_check' or not isinstance(answer.get('remove'),list):
        raise ValueError('请交 voice_check 和 remove 数组')
    draft=job['voiceDraft']
    rows=[r.copy() for r in draft['bars']]
    removed=[]
    for pair in answer['remove']:
        if not isinstance(pair,list) or len(pair)!=2 or any(type(v) is not int for v in pair):
            raise ValueError('删除项必须是[全曲小节号,格号]，请用当前原始分音')
        n,k=pair
        if not seg['fromBar']<=n<=seg['toBar'] or k not in rows[n-seg['fromBar']][1:]:
            raise ValueError(f'{pair} 必须是已经提交的原始点位')
        row=rows[n-seg['fromBar']]
        row.pop(row.index(k,1))
        removed.append(pair)
    if any(pair not in removed for pair in job['silentPoints']):
        raise ValueError('仍有无声点未删除，请检查 silent')
    added=answer.get('add',[])
    if not isinstance(added,list):
        raise ValueError('补点须提交 add 数组')
    for pair in added:
        if not isinstance(pair,list) or len(pair)!=2 or any(type(v) is not int for v in pair):
            raise ValueError('补点项必须是[全曲小节号,格号]')
        n,k=pair
        if not seg['fromBar']<=n<=seg['toBar']:
            raise ValueError('补点不得超出本段')
        row=rows[n-seg['fromBar']]
        if k in row[1:] or pair in removed or not 0<=k<row[0]*seg['beats']/4:
            raise ValueError(f'{pair} 重复或不在本小节网格中，需要换分音时整段 resample')
        row[1:]=sorted(row[1:]+[k])
    if added and silence(folder,job,seg,dict(bars=rows)):
        raise ValueError('补点落在所选分轨的无声位置，请复核补点')
    proposal=dict(action='sample',summary=draft['summary'],rhythm=draft['rhythm'],bars=rows,
                  peaks=[dict(start=p['start'],release=p['release']) for p in draft['peaks']])
    try:
        sampling.commit(folder,job,proposal)
    except ValueError as e:
        job['stage']='sample'
        job['sampling']['request']=str(e)
        raise
    section=job['sampling']['sections'][i]
    section.update(voiceTurn=job['voiceTurn'],removed=removed,added=added,review=answer['summary'],
                   voiceSpans=portions(job,seg))
    for key in ('voiceDraft','voiceTurn','silentPoints'):
        job.pop(key,None)


def routing_test(folder,job):
    """Compare physical channels separately. Never sum stems or change the selected timbre."""
    spans=job['voicePlan']
    chunks=[]
    windows=[]
    rate=16000
    cursor=0
    duration=max(p['end'] for p in spans)
    # Give extra coverage to a passage for which mixed and stem judgments disagree.
    issues={n['section'] for n in job['history'] if n.get('tool')=='voice_check'
            and sum(x.get('tool')=='voice_check' and x.get('section')==n['section'] for x in job['history'])>=3}
    uncertain=[s for i,s in enumerate(job['plan']['segments'],1) if i in issues]
    amount=sum(min(s['end']-s['start'],20) for s in uncertain)
    normal=max(.7,min(3.5,(44-min(23,amount))/max(1,len(spans))))
    for i,p in enumerate(spans,1):
        if p['stem'] not in ('other','vocals'):
            continue
        mid=(p['start']+p['end'])/2
        disputed=any(s['start']<=mid<s['end'] for s in uncertain)
        width=min(p['end']-p['start'],19.5 if disputed else normal)
        a=mid-width/2
        b=mid+width/2
        piece=dict(id=i,name=p['name'],bar=p['bar'],sourceStart=round(a,3),windowSeconds=round(width,3))
        for name in ('mix','other','vocals'):
            if name=='mix':
                data=stems.media.ff('-ss',a,'-t',width,'-i',folder/'track.mp3','-ac',1,'-ar',rate,'-f','f32le','pipe:1')
                sig=np.frombuffer(data,np.float32)
            else:
                sig=render(folder,[dict(start=0,end=duration,stem=name)],a,b)
            piece[name]=round(cursor/rate,3)
            chunks.extend([sig,np.zeros(round(.15*rate))])
            cursor+=len(sig)+len(chunks[-1])
        windows.append(piece)
    if not chunks or cursor>150*rate:
        raise ValueError('比较片段总时长不合法')
    return windows,to_wav(np.concatenate(chunks))
