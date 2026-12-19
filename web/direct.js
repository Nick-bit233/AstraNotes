const stageName={critique:'独立审谱',understand:'理解素材',plan:'编排规划',rehearse:'对照试写',write:'直写 Simai',inspect:'检查与渲染',review:'段落复核',final:'全曲复核',done:'最终确认'}
const statusName={running:'创作中',review:'待你审核',paused:'已暂停',stopped:'已结束',complete:'已完成',interrupted:'已中断',pausing:'暂停中'}
const toolName={knowledge:'查阅配置资料',critique:'独立审谱意见',hands:'双手模拟',stem:'分轨观察',understand:'音乐与画面理解',plan:'整体规划',write:'写入 Simai',render:'MiaCode 预览',check:'检查结果',patch:'修改反馈',accept:'段落确认',finish:'全曲确认',preview:'查看片段',listen:'复听',risk:'风险说明',revisit:'重新创作',human:'你的反馈',read:'读谱',protocol:'重试'}
stageName.tone='动作构思'
stageName.design='逐段设计'
Object.assign(stageName,{select:'选材评审',transfer:'严格迁移',adapt:'变形修改',join:'上下文衔接'})
Object.assign(toolName,{select:'选材评审',reselect:'重选参考',transfer:'严迁通过',adapt:'变形通过',join:'衔接通过'})
stageName.compose='乐句编排'
stageName.drum_listen='听辨鼓组'
stageName.voice_route='核对声部归属'
Object.assign(stageName,{sound_plan:'选择采音乐器',sound_pick:'盲听分轨',sound_mark:'视听采音',sound_check:'回听调点'})
Object.assign(toolName,{targets:'安排音色',pick:'盲听选择',mark:'连续采音'})
stageName.voice_plan='确定采音声部'
stageName.voice_check='单声部复听'
stageName.sample_done='采音完成'
Object.assign(toolName,{drum_listen:'听辨鼓组',route:'复核分轨',voice_plan:'选定声部',voice_check:'分轨复核'})
stageName.sample='听音定点'
stageName.sample_review='全曲采音确认'
Object.assign(toolName,{sample:'采音拟定',resample:'重听整段',lock:'采音已锁定'})
stageName.layout='全曲乐句设计'
toolName.layout='全曲乐句设计'
Object.assign(toolName,{compose:'段落创作',search:'调整检索'})
toolName.design='逐段设计'
Object.assign(toolName,{rehearse:'对照试写',phrasing:'比较乐句',tone:'配置定调',retone:'重新定调',lyrics:'歌词识别'})
export function mount(ctx){
  const {$,api,post,el,button,dialog,modal,toast,stop,present,locate,stamp,setup,pid,desk,m,providerFields,rememberModel,selectProject,configure,feed,article,provider,refresh}=ctx
  let job=desk.goal,active=job?.status==='running',waiting=false,last='',historyCount=0,timer
  let pausing=false,interruptible=false,submitting=false,refreshAgain=false,clock,modelProgress
  const hasJob=()=>!!job&&!['stopped','complete'].includes(job.status)
  const resumable=()=>job.status==='paused'||(job.status==='running'&&!active)
  function start(){
    stop()
    const fork=Boolean(job||desk.requiresCopy||desk.events.length||desk.state.simai.trim())
    const codex=provider()?.kind==='codex'
    const spectra=(provider()?.model||setup.model)==='claude-fable-5-2-official'&&(provider()?.provider||setup.provider)==='api.tensoris.ai'
    dialog(fork?'在副本中创作':'创作完整草稿',
      '<p id="target"></p><label>创作目标<textarea id="brief" maxlength="5000" required></textarea></label>'+
      '<label>监督方式<select id="supervise"><option value="auto">全自动</option><option value="review">逐阶段审核</option></select></label>'+
      '<label>配置参考<select id="knowledgeMode"><option value="off">关闭</option><option value="local">本地索引</option><option value="online">本地索引及在线转录</option></select></label>'+
      '<p id="knowledgeHint"></p><label id="excludeBox" hidden>额外排除的曲名（可选）<input id="excludeSong" maxlength="128"></label>'+
      '<fieldset id="arrangementControls"><legend>编排</legend>'+
      '<label id="reuseOnsetsLabel"><input type="checkbox" id="reuseOnsets" checked>沿用工程采音参考，跳过重新采音</label>'+
      '<label><input type="checkbox" id="pauseAtOnsets">采音后暂停，先在采音工作台核对</label>'+
      '<label>采音输入<select id="listeningInput"><option value="auto">自动 · 目标分轨＋波形＋频谱</option><option value="wave">目标分轨＋波形</option><option value="spec">目标分轨＋波形＋频谱</option><option value="fourwave">原四轨＋波形</option><option value="four">原四轨＋波形＋频谱</option><option value="plain">目标分轨 · 仅音频</option></select></label>'+
      '<label>谱风　<output id="styleText"></output><input type="range" id="draftStyle" min="0" max="100" step="1" value="60"></label>'+
      '<p>0 纯键 · 60 综合 · 100 星星主导</p>'+
      '<label>体力预算　<output id="loadText"></output><input type="range" id="draftStamina" min="0" max="100" value="50"></label>'+
      '<label>改写幅度<select id="draftAutonomy"><option value="low">低</option><option value="balanced" selected>平衡</option><option value="high">不限</option></select></label>'+
      '<label><input type="checkbox" id="allowCustomSlideStart">允许有明确引导的滑轨采用非一拍启动</label></fieldset>'+
      '<label><input type="checkbox" id="useStems">本地分轨</label>'+
      '<label><input type="checkbox" id="useLyrics">发送本地识别的歌词及时间戳</label>'+
      '<p id="lyricsHint"></p>'+
      '<label><input type="checkbox" id="usePeer">独立审谱（额外消耗额度）</label>'+
      '<label><input type="checkbox" id="audioShare">'+(spectra?'发送原曲与回放混音的波形和频谱图（当前接口未能识别 WAV）':'发送原曲及判定音混音的单声道音频给模型')+'</label>'+
      '<label><input type="checkbox" id="imageShare" required>发送 BGA 采样画面和 MiaCode 渲染帧进行复核</label>'+
      '<p>任务持续消耗模型额度，关闭网页后仍会运行。不发送音频时，模型仍能看到声音特征。</p>'+
      (fork?'<p>副本沿用素材、记忆和配置，原谱与对话保留在原工程。</p>':''),
      fork?'创建副本并启动':'启动任务',async()=>{
        const r=await post(fork?'fork':'start',{...providerFields(),knowledge:$('knowledgeMode').value,excludeSong:$('excludeSong').value,engine:'llm',task:$('brief').value,mode:$('supervise').value,
          pauseAfterSampling:$('pauseAtOnsets').checked,useOnsets:$('reuseOnsets').checked,
          listeningInput:$('listeningInput').disabled?'auto':$('listeningInput').value,style:Number($('draftStyle').value),stamina:Number($('draftStamina').value),autonomy:$('draftAutonomy').value,
          allowCustomSlideStart:$('allowCustomSlideStart').checked,reviewer:$('usePeer').checked,stems:$('useStems').checked,lyrics:$('useLyrics').checked,images:$('imageShare').checked,audio:$('audioShare').checked})
        rememberModel(r.id)
        location.href='/?id='+r.id
      })
    $('reuseOnsetsLabel').hidden=!desk.hasOnsets
    $('reuseOnsets').disabled=!fork
    const mode=$('knowledgeMode')
    function showBudget(){
      const x=Number($('draftStyle').value),points=[[0,0],[40,8],[60,20],[80,50],[95,90],[100,100]]
      let n=points.findIndex(p=>p[0]>=x),s=0
      if(n>0){const [a,b]=points[n-1],[c,d]=points[n];s=Math.round(b+(x-a)*(d-b)/(c-a))}
      $('styleText').textContent=x===0?'纯键':'综合 ≥ '+x+'% · 主导 ≥ '+s+'%'
      const v=Number($('draftStamina').value)
      $('loadText').textContent=(v===50?'标准':v<50?'偏轻':'偏强')+' · '+v
    }
    $('draftStyle').oninput=$('draftStamina').oninput=showBudget
    showBudget()
    mode.disabled=desk.disabled.includes('knowledge')
    if(!mode.disabled&&desk.segmentAvailable)mode.value='local'
    if(!desk.segmentAvailable)mode.disabled=true
    mode.onchange=()=>{
      $('arrangementControls').hidden=mode.disabled||mode.value==='off'
      $('excludeBox').hidden=mode.value==='off'
      $('knowledgeHint').textContent=desk.disabled.includes('knowledge')?'已在「记忆与工具」中禁用资料库。'
        :!desk.segmentAvailable?'未安装片段索引，将使用乐句编排。'
        :mode.value==='off'?'':('异曲参考会发送给模型。'+(desk.studyPins?.length?'已固定 '+desk.studyPins.length+' 段。':''))
    }
    mode.onchange()
    $('useStems').disabled=!desk.stemAvailable||desk.disabled.includes('stem')
    $('useStems').checked=!$('useStems').disabled&&mode.value!=='off'
    $('useLyrics').disabled=!desk.lyricsAvailable
    $('lyricsHint').textContent=desk.lyricsAvailable?'':'未安装歌词识别模型'
    if($('engine').value==='llm'){
      $('target').textContent=(codex?'Codex · ':'API · ')+(provider()?.model||setup.model)
    }else{
      $('target').textContent='请先选择模型。连接后可继续设置创作目标，确认后才会启动。'
      const next=$('buttons').querySelector('[type=submit]')
      next.type='button';next.textContent='选择模型并继续'
      $('form').onsubmit=e=>{e.preventDefault();next.click()}
      next.onclick=()=>{
        const saved=Array.from($('content').querySelectorAll('textarea,input,select'),x=>[x.id,x.value,x.checked])
        $('models').click()
        modal.addEventListener('close',()=>{
          start()
          for(const [id,value,checked] of saved){
            const x=$(id)
            if(!x||x.disabled||id==='imageShare'||id==='audioShare')continue
            x.value=value
            if(x.type==='checkbox')x.checked=checked
            x.onchange?.();x.oninput?.()
          }
        },{once:true})
      }
    }
    $('brief').value=$('message').value.trim()||'根据音乐与画面创作一份完整的舞萌 MASTER 谱面。自主决定采音、手法、编排和等级，复核并修改到满意。'
    $('audioShare').checked=codex&&provider()?.audio!==false
    $('audioShare').disabled=codex&&provider()?.audio===false
    function updateInput(){
      $('listeningInput').disabled=!$('audioShare').checked||!$('useStems').checked
      $('listeningInput').title=$('listeningInput').disabled?'需启用分轨和音频，关闭分轨后只听原混。':''
    }
    $('audioShare').onchange=$('useStems').onchange=updateInput
    updateInput()
  }
  $('create').onclick=start
  function actionLabel(j){
    if(j.status==='review')return '审核 · '+(stageName[j.checkpoint]||'本阶段')
    if(j.status==='complete')return '全曲复核完成'
    if([8,9,10].includes(j.arrangementVersion)&&['transfer','adapt'].includes(j.stage))return j.stage==='transfer'?'整段仿写':'贴歌改写'
    return stageName[j.stage]||j.stage
  }
  function diagnostic(j){
    const detail=j.diagnostic
    if(!detail)return ''
    if(typeof detail!=='string')return detail.problem||''
    return detail.replace(/pairRun=(\d+)，至少 (\d+)/g,'连续双押 $1 次，至少需要 $2 次')
      .replace(/slideRun=(\d+)，至少 (\d+)/g,'连续起星 $1 次，至少需要 $2 次')
  }
  function sectionSelect(field,index){
    if(!job?.plan)return
    const select=$(field)
    job.plan.segments.forEach((s,i)=>{if(job.parts[i])select.append(new Option((i+1)+' · '+s.name,String(i+1)))})
    if(job.parts[index])select.value=String(index+1)
  }
  function taskDialog(){
    const j=job
    dialog('创作过程 · '+j.model,'<div id="dossier"></div>')
    const box=$('dossier')
    if([7,8,9,10].includes(j.arrangementVersion) && j.plan){
      box.append(el('h3','MASTER '+j.plan.level+' · '+j.plan.bpm+' BPM'),el('p',j.plan.summary))
      j.plan.segments.forEach((seg,i)=>{
        const m=j.movements?.[i]||{}, d=el('div','','piece')
        d.append(button(seg.fromBar+'–'+seg.toBar+'　'+(seg.name||'采音'),()=>{modal.close();locate(seg.start)},'','play'))
        const ref=m.uses?.[0]
        if(ref)d.append(el('p','主参考　'+ref.title+' · '+ref.bars+' 小节'))
        for(const r of m.derived||[])d.append(el('p','本曲复用　'+r.source.join('–')+' → '+r.target.join('–')))
        if(seg.motion)d.append(el('p',seg.motion))
        const detail=el('details')
        detail.append(el('summary','编排与谱文'),el('p',[seg.mood,seg.voice,seg.rhythm,seg.effort].join(' · ')))
        if(m.reason)detail.append(el('p',m.reason))
        if([8,9,10].includes(j.arrangementVersion)){
          if(m.imitation){
            const study=el('details')
            study.append(el('summary','完整仿写稿 · 第 '+m.studyTurn+' 轮'),el('pre',m.imitation))
            detail.append(study)
          }
          const timing=j.sampling?.sections?.[i]
          if(timing){
            const notes=el('details')
            notes.append(el('summary',(j.sampling.locked?'已锁定':'待确认')+' · '+timing.points.length+' 个采音点'),el('p',timing.rhythm))
            for(const [idx,[div,...slots]] of timing.bars.entries()){
              const bar=seg.fromBar+idx
              const at=seg.start+idx*seg.barSeconds
              const beats=slots.map(x=>String(Math.round((1+4*x/div)*1000)/1000))
              const sources=(j.voicePlan||[]).filter(r=>r.start<at+seg.barSeconds-.00001 && r.end>at+.00001)
              const track=sources.map(r=>(r.bar===bar&&r.beat!==1?'第 '+r.beat+' 拍起 ':'')+r.name).join(' → ')
              notes.append(button('第 '+bar+' 小节',()=>{modal.close();locate(at)},'','play'),el('strong',track?'　'+track:''),el('span',beats.length?'　拍位 '+beats.join(' · '):'　留空'))
              for(const r of sources)if(r.bar===bar)notes.append(el('p',r.reason+(r.exception?'　'+r.exception:'')))
              notes.append(el('br'))
            }
            if(j.listeningVersion===9){
              const routes=timing.voiceSpans||[]
              for(const src of routes)notes.append(el('p',src.bar+'–'+src.last+' · '+src.name+' · '+(src.method||src.stem)))
            }
            for(const peak of timing.peaks)notes.append(el('p','峰值 '+stamp(peak.a)+' 至 '+stamp(peak.b)+' 释放'))
            const audit=j.musicAudit?.revision===j.revision ? j.musicAudit?.timing?.sections?.[i] : null
            const paid=audit?.tailPoints
            if([9,10].includes(j.arrangementVersion)&&audit){
              notes.append(el('p','计划 '+audit.planned+' · 实际起音 '+audit.attacks+' · 尾音重合 '+(paid?.length||0)+' · 未用 '+audit.unusedCount+' · 计划外 '+audit.extra.length))
            }else if(paid?.length)notes.append(el('p','尾音兑现　'+paid.map(t=>stamp(t)).join(' · ')))
            detail.append(notes)
          }
          if(j.arrangementVersion===10){
          const report=j.musicAudit?.revision===j.revision ? j.musicAudit?.ergonomics : null
          const checks=report?.issues?.filter(x=>x.section===i+1) || m?.report?.ergonomics?.issues || []
          if(checks.length){
            const view=document.createElement('details')
            view.append(el('summary','手顺复查 · '+checks.length))
            for(const r of checks)view.append(el('p','M'+r.bar+' '+r.label+'　'+r.evidence))
            detail.append(view)
          }
        }
        if(j.parts[i])detail.append(el('h4','当前谱文'))
        }
        if(j.parts[i])detail.append(el('pre',j.parts[i]))
        for(const r of j.repairs||[])if(r.section===i+1)detail.append(el('p','返修　'+r.reason))
        d.append(detail)
        box.append(d)
      })
      for(const r of j.independentReviews||[]){
        box.append(el('h4','独审 · R'+r.revision+'　'+r.summary))
        for(const item of r.repair)box.append(el('p','退回 '+item.bars.join('–')+'　'+item.finding))
      }
      return
    }
    if(j.analysis){
      box.append(el('h3','素材理解'),el('p',j.analysis.summary),el('p',j.analysis.observations))
      if(Array.isArray(j.analysis.arc)){
        const arc=el('details')
        arc.append(el('summary','音乐起伏与动作设想'))
        for(const a of j.analysis.arc){
          arc.append(el('h4',stamp(a.start)+' – '+stamp(a.end)+'　'+a.feeling),
            el('p',a.cue),el('p','动作　'+a.body),el('p','取舍　'+a.omit))
        }
        box.append(arc)
      }
    }
    if(j.lyricLines?.length){
      const lyrics=el('details')
      lyrics.append(el('summary','歌词候选 · 本地识别，需复听'))
      for(const line of j.lyricLines.slice().sort((a,b)=>a.start-b.start)){
        lyrics.append(button(stamp(line.start)+'　'+line.text+(line.warnings?.length?'　⚠ '+line.warnings.join('、'):''),()=>{modal.close();locate(line.start)},'','play'))
      }
      box.append(lyrics)
    }
    if(j.plan){
      box.append(el('h3','MASTER '+j.plan.level+' · '+j.plan.bpm+' BPM · 首拍 '+j.plan.first+' s'),el('p',j.plan.summary))
      if(j.layout){
        box.append(el('h3','选材前的全曲设计'),el('p',j.layout.summary))
        for(const r of j.layout.links){
          const pair=el('div','','piece')
          for(const start of [r.firstBar,r.againBar]){
            const part=j.plan.segments.find(x=>x.fromBar<=start&&start<=x.toBar)
            if(part)pair.append(button('第 '+start+'–'+(start+r.bars-1)+' 小节',()=>{modal.close();locate(part.start+(start-part.fromBar)*part.barSeconds)},'','play'))
          }
          pair.append(el('p',r.decision))
          box.append(pair)
        }
      }
      if(j.plan.pair){
        const p=j.plan.pair
        box.append(el('h3','第 '+p.a+' 段与第 '+p.b+' 段'))
        if(p.keep)box.append(el('p','保留　'+p.keep),el('p','发展　'+p.develop))
        if(j.studies){
          const sketches=el('details')
          sketches.append(el('summary','对照试写 · 未写入正文'),el('p',j.studies.summary))
          for(const s of [j.studies.a,j.studies.b]){
            sketches.append(el('h4','第 '+s.section+' 段　'+stamp(s.start)),el('pre',s.text),el('p',s.exit))
          }
          box.append(sketches)
        }
      }
      if(j.phraseEvidence && j.phraseRevision===j.revision){
        box.append(el('p','每四拍按起音时刻计数，同押计一次。实际手序请看双手模拟。'))
      }
      j.plan.segments.forEach((seg,i)=>{
        const d=el('div','','piece')
        const b=button((i+1)+'　'+seg.name+'　'+stamp(seg.start),()=>{modal.close();locate(seg.start)},'','play')
        d.append(b,el('p',seg.intent))
        const movement=j.movements?.[i]
        if(movement){
          d.append(el('h4','第 '+seg.fromBar+'–'+seg.toBar+' 小节 · '+seg.bpm+' BPM · '+seg.meter))
          if(seg.allocation){
            const u=seg.allocation
            d.append(el('p','综合 '+u.mixed+' 窗 · 星星主导 '+u.lead+' 窗　'+u.effort))
          }
          for(const g of movement.report?.v6?.groups||[]){
            const peer=j.peerReport?.groupReview?.[g.id]
            const line=['tracks','pairs','starts','chain','fork','fast','instant'].filter(k=>g.expected[k])
              .map(k=>({tracks:'滑轨',pairs:'双押',starts:'起星',chain:'连接',fork:'分支',fast:'快划',instant:'秒划'}[k])+' '+(g.actual[k]||0)+'/'+g.expected[k]).join('　')
            d.append(el('p',g.id+' 第 '+g.target.join('–')+' 小节 · 实际 / 原型　'+line+' · 跨度 '+g.span+' 小节'))
            if(peer)d.append(el('p','独立复核　'+(peer.verdict==='pass'?'通过':'退回')+'　'+peer.evidence))
          }
          for(const z of seg.phrases||[]){
            d.append(button(z.fromBar+'–'+z.toBar+'　'+z.character,()=>{modal.close();locate(seg.start+(z.fromBar-seg.fromBar)*seg.barSeconds)},'','play'),el('p',z.cue),el('p',z.approach))
          }
          for(const ref of movement.uses||[]){
            d.append(el('p',[ref.title,ref.designer,ref.version,ref.genre,ref.bpm+' BPM'].filter(Boolean).join(' · ')),
              el('p','用于 '+ref.ranges.map(r=>r.join('–')).join('、')+' 小节　'+ref.borrow))
            if(ref.eraReason)d.append(el('p','早期版本依据　'+ref.eraReason))
          }
          if(movement.reason)d.append(el('p',movement.reason))
          const r=movement.report
          if(r){
            const ds=el('details')
            ds.append(el('summary','动作、标记与采音复核 · '+(r.passed?'技术检查通过':'待处理')),
              el('p',Object.entries(r.roles).map(([k,v])=>k+' '+v).join('　')),
              el('p',r.engine+' · 异侧起手 '+r.opposite.join('/')))
            for(const issue of r.failures)ds.append(el('p',issue))
            for(const x of r.observed){
              const marks=Object.entries(x.marks).map(([k,v])=>k+' × '+v)
              ds.append(button('第 '+x.bar+' 小节　起音 '+x.attacks+'　'+marks.join('　'),()=>{modal.close();locate(seg.start+(x.bar-seg.fromBar)*seg.barSeconds)},'','play'))
            }
            for(const q of r.questions)ds.append(el('p','第 '+q.bars.join('–')+' 小节　'+q.reason))
            for(const x of movement.musicEvidence||[])ds.append(el('p','第 '+x.bar+' 小节　'+x.cue+' · '+x.decision))
            d.append(ds)
          }
        }
        const t=j.transfers?.[i]
        if(t){
          d.append(el('h4',seg.barCount+' 小节 · 选材 '+t.rounds+'/2 轮'))
          if(t.source)d.append(el('p',t.source.title+' · '+t.source.bpm+' BPM · '+'原谱 '+t.source.start+' s'+' · #'+t.source.clip),
            el('p',t.reason),el('p','保留　'+t.preserve.join(' / ')))
          for(const [phase,r] of Object.entries(t.reports||{})){
            const detail=el('details')
            detail.append(el('summary',stageName[phase]+'　'+(r.passed?'通过':'退回')+' · 对原型 '+r.alignment+'%'+(r.againstStrict!=null?' · 对严迁 '+r.againstStrict+'%':'')),
              el('p','次序 '+r.order+'%　物件 '+r.types+'%　位置 '+r.positions+'%'),
              el('p','最低窗口　第 '+r.weakest.bars.join('–')+' 小节 · '+r.weakest.alignment+'%'),
              el('p','实际 / 参考　'+Object.entries(r.referenceRoles).map(([k,n])=>k+' '+(r.actualRoles[k]||0)+'/'+n).join('　')),
              el('p',r.engine+' · 异侧起手 '+r.oppositeStarts.join('/')))
            for(const issue of r.problems)detail.append(el('p',issue))
            d.append(detail)
          }
          for(const x of t.musicEvidence||[])d.append(el('p','第 '+x.bar+' 小节　'+x.cue+' · '+x.change))
        }
        const pending=j.directions?.[i+1]
        if(pending?.questions || seg.tone?.questions){
          const t=pending||seg.tone
          d.append(el('p','动作构思　'+t.idea))
          if(t.tags.length)d.append(el('p','选用标签　'+t.tags.join(' · ')))
          t.questions.forEach((q,k)=>{
            d.append(el('h4',q))
            if(t.answers?.[k])d.append(el('p',t.answers[k]))
          })
          if(t.handoff)d.append(el('p',(t.bridgeBars?'衔接　'+stamp(seg.bridgeStart)+' 起 · ':'收尾　')+t.handoff))
          for(const ref of t.references||[])d.append(el('p','参考片段 '+ref.clip+'　'+ref.adaptation))
          const report=j.auditRevision===j.revision && j.configurationAudit?.[i]
          if(report && !pending){
            const detail=el('details')
            detail.append(el('summary','查看本段测量和作者复核'))
            for(const [tag,bars] of Object.entries(report.tagBars))detail.append(el('p',tag+'　'+(bars.length?'第 '+bars.join('、')+' 小节':'未自动识别')))
            const motion=report.signals.slides
            if(motion)detail.append(el('p','滑行时长　'+Object.entries(motion.travelBeats).map(([k,v])=>k+' 拍 × '+v).join('　')))
            for(const note of report.review)detail.append(el('p',note))
            const r=j.sectionReviews?.[i+1]
            for(const item of r?.anchors||[])detail.append(el('p','第 '+item.bar+' 小节 · 决定 '+item.decision+'　'+item.cue))
            if(r?.handoff)detail.append(el('p',r.handoff))
            if(r?.exceptions)detail.append(el('p',r.exceptions))
            d.append(detail)
          }
        }else if(seg.tone){
          const t=seg.tone, ref=j.passages?.[i+1]
          d.append(el('p',t.bridgeBars?'衔接　'+stamp(seg.bridgeStart)+' 起 · '+t.bridgeBars+' 小节 · '+t.bridge:'收尾　终止'))
          if(ref)d.append(el('p',ref.error||('对照谱例　'+ref.title+' · '+ref.level+' · '+ref.matched+' · '+'原谱 '+ref.sourceSeconds[0]+' s')))
          const audit=j.auditRevision===j.revision && j.configurationAudit?.[i]
          if(audit){
            const detail=el('details')
            detail.append(el('summary','主段配置检查 · '+audit.signals.paths+' 条滑星'),
              el('p','滑行拍数与条数　'+Object.entries(audit.signals.travelBeats).map(([k,v])=>k+' 拍 × '+v).join('　')),
              el('p','轨迹与配合　'+Object.entries(audit.signals.features).map(([k,v])=>k+' × '+v).join('　')))
            for(const [tag,bars] of Object.entries(audit.tagBars))detail.append(el('p',tag+'　'+(bars.length?'第 '+bars.join('、')+' 小节':'未自动识别')))
            for(const s of [...audit.missing,...audit.review])detail.append(el('p',s))
            const review=j.sectionReviews?.[i+1]
            if(review){
              for(const a of review.anchors)detail.append(el('p','第 '+a.bar+' 小节 · '+a.tag+'　'+a.cue))
              detail.append(el('p',review.handoff))
              if(review.exceptions)detail.append(el('p','保留依据　'+review.exceptions))
            }
            d.append(detail)
          }
        }
        if(seg.motion)d.append(el('p','动作　'+seg.motion))
        if(seg.rhythm)d.append(el('p','采音　'+seg.rhythm))
        if(seg.returnOf)d.append(el('p','呼应第 '+seg.returnOf+' 段　'+seg.variation))
        const observed=j.phraseRevision===j.revision && j.phraseEvidence?.windows?.[i]
        if(observed && j.parts[i]){
          d.append(el('p','四拍起音　'+observed.bars.join(' · ')))
          if(!seg.tone?.questions)d.append(el('p','同侧双押 '+observed.sameSidePairs.join('/')+'　异侧滑星 '+observed.oppositeEnds.join('/')+'　单独点按 '+observed.soloTaps+' 次'))
        }
        if(j.parts[i])d.append(el('pre',j.parts[i]))
        box.append(d)
      })
    }
    if(j.peerReport){
      box.append(el('h3','独立审谱 · v'+j.peerReport.revision),el('p',j.peerReport.summary))
      if(j.peerReport.formReview)box.append(el('p',j.peerReport.formReview))
      for(const item of j.peerReport.findings)box.append(el('p',(item.second==null?'—':stamp(Number(item.second)))+' · '+(item.observation||'')+' '+(item.suggestion||'')))
    }
    if(j.final)box.append(el('h3','最终评价'),el('p',j.final.summary))
    if(j.final?.formReview)box.append(el('p',j.final.formReview))
    if(!active&&hasJob())$('buttons').append(button(resumable()?'继续创作':'审核与反馈',feedback,'primary'))
  }
  async function requestPause(interrupt=false,step=job.actions.length){
    if(submitting||!active)return
    submitting=true
    taskBox()
    try{
      await post('pause',{session:job.id,step,interrupt})
      pausing=true
      if(interrupt)interruptible=false
    }catch(e){
      if(interrupt)throw e
      toast(e.message)
    }finally{
      submitting=false;last=''
      taskBox();await refreshTask()
    }
  }
  function interrupt(){
    const step=job.actions.length
    dialog('中断当前模型请求？','<p>将丢弃本次未完成的回复，已保存的段落和采音进度会保留。恢复时将重新请求这一步，服务商可能仍会计费。</p>',
      '中断并暂停',()=>requestPause(true,step))
  }
  function feedback(){
    if(active)return requestPause()
    const done=job.status==='complete'
    const waitingReview=job.status==='review'
    const hasParts=job.parts.some(Boolean)
    const resume=resumable()
    const session=job.id,step=job.actions.length
    const codex=job.connection==='codex'
    dialog(done?'继续改进':resume?'继续全曲创作':'阶段审核与反馈',
      '<p id="resumeSummary"></p>'+
      '<p id="lastReview"></p><label>意见与建议<textarea id="feedback" maxlength="5000" placeholder="例如，第 2 段末尾保留停顿，重新听一下鼓花。"></textarea></label>'+
      '<label>下一步<select id="decision"></select></label>'+
      '<label id="partBox">指定段落<select id="part"></select></label>'+
      (job.sampling?.locked?'<button id="openSampling" type="button">打开采音工作台</button>':'')+
      (job.arrangementVersion===10&&hasParts?'<label id="useEditBox"><input type="checkbox" id="useEdited">返修采用最新工程采音参考（需要整谱复检）</label>':'')+
      '<label>接下来的监督方式<select id="mode"><option value="auto">全自动</option><option value="review">逐阶段审核</option></select></label>',
      '确认并继续',async()=>{
        const action=$('decision').value
        if(!codex&&(action!=='approve'||job.stage!=='done')&&(!modelReadyForReview()||provider()?.kind==='codex'))throw Error('请先在模型接入中选用本任务的 API 和模型')
        const connection=codex?{connection:'codex',codexModel:job.model}:providerFields()
        await post(action,{...connection,engine:'llm',step,session,
          section:action==='revise'?$('part').value||undefined:undefined,
          useOnsets:action==='revise'&&!!$('useEdited')?.checked,mode:$('mode').value,feedback:$('feedback').value})
        if(!resume)$('message').value=''
        last=''
        await refreshTask()
      })
    const where=job.plan?'第 '+(job.index+1)+' / '+job.parts.length+' 段 · ':''
    $('resumeSummary').textContent=(resume?'从'+where+actionLabel(job)+'继续，保留已保存的进度。':'')+
      '使用'+(codex?'本机 Codex':' API')+' · '+job.model+'。继续创作会消耗模型额度。'
    $('lastReview').textContent=[job.error,diagnostic(job)].filter(Boolean).join('　')||job.history.at(-1)?.summary||''
    if(!done)$('decision').append(new Option(waitingReview?'通过本阶段':'继续上次任务',waitingReview?'approve':'resume'))
    $('decision').append(new Option(hasParts?'按建议重写指定段落':'按建议重做本阶段','revise'))
    if($('openSampling'))$('openSampling').onclick=()=>$('onsets').click()
    $('decision').onchange=()=>{
      $('partBox').hidden=!hasParts||$('decision').value!=='revise'
      if($('useEditBox'))$('useEditBox').hidden=$('partBox').hidden
    }
    $('decision').onchange()
    $('mode').value=job.mode
    if(!resume)$('feedback').value=$('message').value
    sectionSelect('part',Math.max(0,(job.accepted?.at(-1)||job.index+1)-1))
    if(!done)$('buttons').prepend(button('结束任务…',()=>{
      dialog('结束全曲创作？','<p>结束后无法从此任务继续。工程将保留当前版本，未写入正文的段落仅保存在任务记录中。若要稍后继续，请取消并保持暂停。</p>',
        '确认结束任务',async()=>{await post('stop',{session,step});await refreshTask()})
    },'warning'))
  }
  function modelReadyForReview(){
    return $('engine').value==='llm'&&(provider()?.model||setup.model)===job.model
  }
  function taskBox(){
    const box=$('mission')
    clearInterval(clock)
    box.hidden=!job;box.replaceChildren()
    if(!job)return
    box.dataset.actions=String(job.actions.length)
    const status=active&&pausing?'pausing':job.status==='running'&&!active?'interrupted':job.status
    const badge=document.querySelector('#projects .active small')
    if(badge)badge.textContent=ctx.draftLabel(status)||job.model
    const row=el('div','','missionRow'),state=el('span',statusName[status]||'','phase '+status)
    state.setAttribute('role','status')
    row.append(state,el('strong',actionLabel(job)),el('div','','fill'),button('理解与规划',taskDialog,'secondary','books'))
    if(job.status!=='stopped'){
      const title=active?(pausing?'暂停中…':'暂停创作'):resumable()?'继续创作':job.status==='complete'?'继续改进':'审核与反馈'
      const b=button(title,feedback,active||job.status==='complete'?'secondary':'primary')
      b.disabled=submitting||active&&pausing
      b.id='missionNote';row.append(b)
      if(active&&pausing&&interruptible&&!submitting)row.append(button('中断本次请求',interrupt,'warning'))
    }
    box.append(row)
    if(active&&pausing)box.append(el('div','已请求暂停。当前操作完成后会保存结果，不再开始下一步。','taskNote'))
    else if(active&&modelProgress)box.append(el('div',modelProgress,'taskNote'))
    if(status==='interrupted')box.append(el('div','上次服务已退出。可从最后保存的步骤恢复。','taskNote'))
    const part=job.plan?.segments[job.index],saved=job.parts.filter(Boolean).length
    const progress=part?' · 第 '+(job.index+1)+' 段 '+part.name+' · 已写 '+saved+' / '+job.parts.length+' 段':''
    const line=el('div',(job.mode==='auto'?'全自动':'逐阶段审核')+progress+' · '+job.actions.length+' 次请求','taskNote')
    const call=job.actions.at(-1)
    if(active&&call?.time&&!('elapsed' in call)){
      const age=el('span','','requestAge')
      const update=()=>{
        const seconds=Math.max(0,Math.floor(Date.now()/1000-call.time))
        age.textContent='本次已等待 '+Math.floor(seconds/60)+'分'+seconds%60+'秒'
      }
      update();clock=setInterval(update,1000);line.append(' · ',age)
    }
    box.append(line)
    if(saved&&!desk.state.simai.trim()&&hasJob())box.append(el('div','段落已保存到草稿，尚未写入工程正文。','taskNote'))
    if([7,8,9,10].includes(job.arrangementVersion)){
      const m=job.movements?.[job.index]
      if(job.sampling&&!job.sampling.locked){
        const progress=job.listenPackets ? [job.listenRows?.length||0,job.listenPackets.length] : [job.sampling.sections.filter(Boolean).length,job.parts.length]
        box.append(el('div','已完成采音 '+progress.join(' / ')+' 段','taskNote'))
      }
      if(m?.uses?.[0])box.append(el('div','主参考 · '+m.uses[0].title,'taskNote'))
      if(diagnostic(job))box.append(el('div',diagnostic(job),'taskNote'))
    }
    if(job.arrangementVersion===6){
      const c=job.controls,a=job.musicAudit?.v6
      box.append(el('div','综合 '+c.mixed+'% · 主导 '+c.lead+'% · 体力 '+c.stamina+' · 改写幅度 '+({low:'低',balanced:'平衡',high:'不限'}[c.autonomy]),'taskNote'))
      if(a)box.append(el('div','已写综合 '+a.style.reduce((n,s)=>n+s.mixed,0)+' 窗 · 主导 '+a.style.reduce((n,s)=>n+s.lead,0)+' 窗 · 最长高压 '+(a.pressure.longest||0)+' 秒','taskNote'))
    }
    if(job.arrangementVersion===5||job.arrangementVersion===6){
      const item=job.movements?.[job.index]
      if(item?.uses)box.append(el('div','参考　'+item.uses.map(r=>r.title).join(' · '),'taskNote'))
      if(job.repairs?.length)box.append(el('div','已完成 '+job.repairs.length+' 次段落返修','taskNote'))
      for(const msg of job.musicAudit?.failures?.slice(0,3)||[])box.append(el('div',msg,'taskNote'))
      for(const w of job.musicAudit?.warnings?.filter(x=>!x.blocking).slice(0,3)||[])box.append(button(w.label+' · '+stamp(w.second)+' · '+(w.static?'静态':'动态'),()=>locate(w.second),'secondary','play'))
    }
    if(job.arrangementVersion===4){
      const t=job.transfers?.[job.index]
      if(t?.source)box.append(el('div','参考　'+t.source.title+' · '+t.source.bars+' 小节 · '+(t.rounds||0)+' 轮选材','taskNote'))
      for(const msg of job.transferAudit?.failures?.slice(0,3)||[])box.append(el('div',msg,'taskNote'))
    }
    if(job.stems||job.reviewer||job.lyrics)box.append(el('div',[job.stems?(job.listeningVersion===9?(job.listenTrack==='four'?'四轨分离':job.separationInfo?.six?'六轨与目标音色':'分轨试听'):'HDemucs 四轨'):'',job.lyrics?'歌词识别已启用':'',job.reviewer?'独立审谱已启用':''].filter(Boolean).join(' · '),'taskNote'))
    if(job.plan){
      const progress=el('div','','progress')
      job.plan.segments.forEach((s,i)=>{
        const item=button(String(i+1),()=>locate(s.start),i===job.index&&hasJob()?'now':job.parts[i]?'ready':'')
        item.title=s.name+' · '+stamp(s.start)+'–'+stamp(s.end)
        progress.append(item)
      })
      box.append(progress)
    }
    if(job.error)box.append(el('div',job.error,'warning'))
  }
  function timeline(){
    if(!job)return
    const follow=feed.scrollHeight-feed.scrollTop-feed.clientHeight<100||!historyCount
    for(const entry of job.history.slice(historyCount)){
      const a=article((entry.section?'第 '+entry.section+' 段 · ':'')+(([8,9,10].includes(job.arrangementVersion)&&({transfer:'仿写通过',adapt:'改写通过'})[entry.tool])||toolName[entry.tool]||entry.tool),entry.time)
      a.classList.add('goalEntry')
      a.append(el('p',entry.summary))
      if(entry.report)for(const item of entry.report.findings){
        const line=el('div','','piece')
        if(Number.isFinite(Number(item.second)))line.append(button(stamp(Number(item.second)),()=>locate(Number(item.second)),'secondary','play'))
        line.append(el('p',(item.observation||'')+' '+(item.suggestion||'')));a.append(line)
      }
      if(entry.tool==='knowledge')a.append(button('查看本轮观察',async()=>{
        try{const r=await post('knowledge',{op:'receipt',turn:entry.turn})
          dialog('配置资料 · 第 '+entry.turn+' 轮','<pre id="kbReceipt"></pre>');$('kbReceipt').textContent=JSON.stringify(r,null,2)
        }catch(e){toast(e.message)}
      },'secondary','books'))
      if(entry.request){
        const d=el('details');d.append(el('summary','查看工具参数与结果摘要'),el('pre',JSON.stringify([entry.request,entry.observed],null,2)));a.append(d)
      }
      if(entry.tool==='plan'||entry.tool==='understand')a.append(button('查看详情',taskDialog,'secondary','books'))
      if(entry.tool==='write'){
        const version=job.versions.find(v=>v.turn===entry.turn)
        if(version)a.append(button('查看 v'+version.revision+' 正文',()=>showVersion(version.revision),'secondary','code'))
      }
      if(entry.stale)a.append(el('p','该轮观察已由后续校时复核取代。','warning'))
      if(entry.media&&!entry.stale){
        const b=button('查看渲染 · '+stamp(entry.media.start)+' · '+entry.frameSeconds.length+' 个观察点',()=>present(entry.media,'任务记录'),'secondary','movie')
        a.append(b)
      }
      if(entry.muri||entry.errors?.length){
        const d=el('details');d.append(el('summary','语法与无理检查'),el('pre',[...(entry.errors||[]),entry.muri?.log||''].join('\n')))
        if(entry.errors?.length||entry.muri?.static||entry.muri?.dynamic)d.open=true
        a.append(d)
      }
    }
    historyCount=job.history.length
    if(follow)feed.scrollTop=feed.scrollHeight
  }
  async function showVersion(n){
    try{
      const v=await api('/api/desk/'+pid+'/version/'+n)
      const previous=job.versions.find(x=>x.revision===n-1)
      const before=previous?await api('/api/desk/'+pid+'/version/'+previous.revision):null
      dialog('历史正文 · v'+n,'<div id="changeView"></div><details id="wholeText"><summary>完整 Simai</summary><pre id="snapshot"></pre></details>')
      $('snapshot').textContent=v.state.simai
      if(!before){$('wholeText').open=true;return}
      const old=before.state.simai.split('\n'),fresh=v.state.simai.split('\n')
      let left=0,right=0
      while(left<Math.min(old.length,fresh.length)&&old[left]===fresh[left])left++
      while(right<Math.min(old.length,fresh.length)-left&&old.at(-right-1)===fresh.at(-right-1))right++
      $('changeView').append(el('p','对比 v'+previous.revision+'，变更从第 '+(left+1)+' 行开始'))
      for(const [lines,key,sign] of [[old,'removed','− '],[fresh,'added','+ ']]){
        const changes=lines.slice(left,lines.length-right)
        if(changes.length)$('changeView').append(el('pre',changes.map(x=>sign+x).join('\n'),key))
      }
    }catch(e){toast(e.message)}
  }
  async function refreshTask(){
    if(waiting){refreshAgain=true;return}
    waiting=true;clearTimeout(timer)
    try{
      const info=await api('/api/desk/'+pid+'/goal')
      if(!info.goal)return
      const mark=[info.goal.id,info.goal.status,info.active,info.pausing,info.interruptible,info.modelProgress,info.revision,info.goal.stage,info.goal.history.length,info.goal.actions.length,info.goal.actions.at(-1)?.elapsed].join('/')
      if(mark!==last){
        const changed=info.revision!==desk.revision||info.goal.status!==job?.status
        last=mark;job=desk.goal=info.goal;active=info.active&&job.status==='running'
        pausing=active&&(info.pausing??pausing);interruptible=!!info.interruptible;modelProgress=info.modelProgress
        if(changed)refresh(await api('/api/desk/'+pid))
        taskBox();timeline()
      }
    }catch(e){toast(e.message)}
    finally{
      waiting=false
      if(refreshAgain){refreshAgain=false;timer=setTimeout(refreshTask,0)}
      else if(active||job?.status==='running')timer=setTimeout(refreshTask,pausing?600:2000)
    }
  }
  function editor(){
    stop()
    const working=hasJob(),partial=working&&job.parts.some(Boolean),readonly=active||working&&!partial
    dialog('Simai · '+(working?'分段草稿':'当前全文'),
      '<div id="editFields"><div class="row"><label>曲名<input id="songName" maxlength="110"></label><label>曲师<input id="artistName"></label></div>'+
      '<div class="row"><label>难度槽<select id="difficulty"></select></label><label>等级<input id="rating"></label><label>谱师<input id="designer"></label></div>'+
      '<div class="row"><label>参考 BPM<input type="number" id="bpm" min=".01" step="any"></label><label>首拍秒数<input type="number" id="offset" min="0" step="any"></label></div></div>'+
      '<label id="whichBox">段落<select id="which"></select></label><p id="editHint"></p>'+
      '<textarea spellcheck="false" id="scoreText" rows="13" wrap="off"></textarea><pre id="diagnosis"></pre>',
      readonly?null:'保存正文',async()=>{
        if(working){
          await post('manual',{...providerFields(),engine:'llm',section:$('which').value,text:$('scoreText').value})
        }else{
          await api('/api/project/'+pid+'/save',{revision:desk.revision,state:fields()})
        }
        location.href='/?id='+pid
      })
    const s=desk.state
    const fields=()=>({...s,simai:$('scoreText').value,difficulty:$('difficulty').value,level:$('rating').value,
       title:$('songName').value,artist:$('artistName').value,designer:$('designer').value,
       bpm:Number($('bpm').value),first:Number($('offset').value)})
    for(const k of ['Easy','Basic','Advanced','Expert','Master','Re:Master','Original'])$('difficulty').append(new Option(k,k))
    for(const [name,value] of Object.entries({difficulty:s.difficulty,rating:s.level,songName:s.title,artistName:s.artist,designer:s.designer,bpm:s.bpm,offset:s.first,scoreText:s.simai}))$(name).value=value
    $('scoreText').readOnly=readonly;$('editFields').hidden=working;$('whichBox').hidden=!partial
    $('editHint').textContent=readonly?(partial?'当前可查看已保存的段落，暂停后可编辑。':'任务尚未写入段落。'):working?'只修改当前段落，恢复任务时重新检查。':'正文需包含 BPM、分音和终止符 E。'
    if(partial){
      sectionSelect('which',job.index)
      $('which').onchange=()=>$('scoreText').value=job.parts[Number($('which').value)-1]
      $('which').onchange()
    }
    if(!working)$('buttons').prepend(button('检查当前文本',async()=>{
      try{
        $('diagnosis').textContent='正在检查…'
        const r=await api('/api/project/'+pid+'/check',{state:fields()})
        $('diagnosis').textContent=[...r.errors,r.muri?.log||''].join('\n')
      }catch(e){if($('diagnosis'))$('diagnosis').textContent=e.message}
    },'secondary'))
  }
  $('edit').onclick=editor
  taskBox();timeline()
  if(job){
    refreshTask()
    document.addEventListener('visibilitychange',()=>{if(!document.hidden)refreshTask()})
    window.addEventListener('focus',()=>{if(!active)refreshTask()})
  }
}
