// The project picker must start even when an editor module fails to load.
const $=id=>document.getElementById(id)
const draftLabel=status=>({paused:'草稿已暂停 · 可继续',interrupted:'草稿已中断 · 可恢复',review:'草稿待审核',running:'全曲创作中',pausing:'草稿暂停中',complete:'草稿已完成',stopped:'任务已结束'})[status]
let positions,clamp,waveform,time,sketch={count:0,attached:[]}

const paths={
 plus:'M12 4v16M4 12h16',books:'M4 4v16M9 4v16M14 5l5 15M3 7h7',tools:'M4 5h6v6H4zM14 5h6v6h-6zM4 15h6v5H4zM14 15h6v5h-6z',
 cpu:'M5 5h14v14H5zM9 9h6v6H9zM9 2v3m6-3v3m4 4h3m-3 6h3M9 19v3m6-3v3M2 9h3m-3 6h3',arrow:'m9 6 6 6-6 6',
 help:'M22 12a10 10 0 1 1-20 0 10 10 0 1 1 20 0 M9 9a3 3 0 1 1 5 2l-2 2v1 M12 17h.01',
 edit:'m14 6 4 4M3 21l5-1L21 7l-4-4z',out:'M3 15v4q0 2 2 2h14q2 0 2-2v-4 M12 3v13m-5-5 5 5 5-5',
 frame:'M4 5h16v14H4zM4 16l5-5 4 4 3-3 4 4M15 9h.01',movie:'M3 6h12v12H3zM15 10l6-3v10l-6-3z',
 check:'M12 3 4 6v5q0 7 8 10 8-3 8-10V6zM8.5 12l2 2 5-5',spark:'M10 3c1 7 2 8 9 9-7 1-8 2-9 9-1-7-2-8-9-9 7-1 8-2 9-9ZM19 2v6m-3-3h6 M19 16v5m-2.5-2.5h5',
 pin:'M20 10c0 6-8 12-8 12S4 16 4 10a8 8 0 0 1 16 0M15 10a3 3 0 1 1-6 0 3 3 0 1 1 6 0',
 code:'m8 6-6 6 6 6m8-12 6 6-6 6M14 4l-4 16',sliders:'M4 7h7m4 0h5M4 17h4m4 0h8M15 7a2 2 0 1 1-4 0 2 2 0 1 1 4 0M12 17a2 2 0 1 1-4 0 2 2 0 1 1 4 0',
 send:'M12 20V4m-7 7 7-7 7 7',disc:'M22 12a10 10 0 1 1-20 0 10 10 0 1 1 20 0 M15 12a3 3 0 1 1-6 0 3 3 0 1 1 6 0 M5 12a7 7 0 0 1 7-7',
 expand:'M8 4H4v4m12-4h4v4M4 16v4h4m12-4v4h-4',prev:'M5 5v14 M19 5v14L8 12z',next:'M19 5v14 M5 5v14l11-7z',play:'M6 4v16l14-8z',pause:'M6 4h4v16H6zM14 4h4v16h-4z',close:'M5 5l14 14M19 5 5 19'
}
const icon=k=>'<svg viewBox="0 0 24 24" aria-hidden="true"><path d="'+paths[k]+'"/></svg>'
document.querySelectorAll('[data-icon]').forEach(el=>el.innerHTML=icon(el.dataset.icon))
const modal=$('modal'),audio=$('audio'),video=$('video'),feed=$('feed'),message=$('message')
let grid,pid,desk,s,m,setup,position=0,range=null,candidate=null,view='render',shown=null
let pinned=null,quotedRange=null,reference='',simai='',first=0,slot='',rate=1,playing=false,busy=false,drag=null,requestId=0
let profile=null,vision=false,opts={},toastTimer
let lastEngine='local',live,native,loadedKey='',liveLabel='',soundOn=true
const charts=new Map()
const blank={notes:[],paths:{}}
function providerFields(){
  return profile?.kind==='codex'?{connection:'codex',codexModel:profile.model}:{connection:'api',profile:profile?.id}
}
function rememberModel(id=pid){
  sessionStorage.setItem('ndua.model.'+id,JSON.stringify({profile,engine:$('engine').value}))
}
let initial=new URLSearchParams(location.search)
const titles={knowledge:'配置资料库',stem:'音频分轨',hands:'双手模拟',frame:'取当前帧',clip:'渲染片段',review:'审查谱面',rewrite:'生成候选谱',search:'曲库查找',muri:'MiaCode MuriDump 全曲复核',answer:'对话',auto:'对话'}
const stamp=t=>grid.label(t)
const bars=()=>grid.bars.length
const bar=t=>grid.bar(t)
function selectBars(a,b){
  const r=grid.range('B'+a+':1',b===bars()?'曲末':'B'+(b+1)+':1')
  r.name='第 '+a+(b>a?'–'+b:'')+' 小节'
  return r
}
function el(tag,text='',cls=''){
  const item=document.createElement(tag);item.textContent=text;item.className=cls;return item
}
function button(label,fn,cls='',ico){
  const b=el('button',label,cls);b.type='button';b.onclick=fn
  if(ico)b.insertAdjacentHTML('afterbegin',icon(ico))
  return b
}
function toast(msg){
  $('toast').textContent=msg;$('toast').hidden=false
  clearTimeout(toastTimer);toastTimer=setTimeout(()=>$('toast').hidden=true,4300)
}
async function api(url,body,signal){
  const opt={signal}
  if(body){
    opt.method='POST';opt.headers={'X-NDUA':'1'}
    if(body instanceof FormData)opt.body=body
    else{opt.headers['Content-Type']='application/json';opt.body=JSON.stringify(body)}
  }
  const res=await fetch(url,opt),data=await res.json()
  if(!res.ok)throw Object.assign(Error(data.error||'请求失败'),{status:res.status})
  return data
}
const post=(action,body,signal)=>api('/api/desk/'+pid+'/'+action,{revision:desk.revision,...body},signal)
function dialog(title,html,submit,fn){
  $('heading').textContent=title;$('content').innerHTML=html;$('error').textContent=''
  const row=$('buttons');row.replaceChildren()
  if(submit){
    row.append(button('取消',()=>modal.close()))
    const b=button(submit,null,'primary');b.type='submit';row.append(b)
  }
  $('form').onsubmit=async e=>{
    e.preventDefault();if(!fn)return
    const b=row.querySelector('[type=submit]')
    if(b.disabled)return
    const old=b.textContent;b.textContent='处理中…';b.disabled=true;$('error').textContent=''
    $('close').disabled=true;modal.oncancel=e=>e.preventDefault()
    row.querySelectorAll('button').forEach(x=>x.disabled=true)
    try{await fn(new FormData($('form')));modal.close()}
    catch(ex){$('error').textContent=ex.message}
    finally{b.textContent=old;row.querySelectorAll('button').forEach(x=>x.disabled=false);$('close').disabled=false;modal.oncancel=null}
  }
  if(!modal.open)modal.showModal()
}
$('close').onclick=()=>modal.close()

function configure(){
  const selected=$('engine').value==='llm'
  $('engine').options[1].disabled=!(profile||setup.ready)
  const viaCodex=profile?.kind==='codex'
  $('engine').options[1].textContent=(viaCodex?'Codex · ':'API · ')+(profile?.model||setup.model||'未配置')
  $('connectLabel').textContent=selected?(viaCodex?'Codex · ':'API · ')+(profile?.model||setup.model):'API / 本地 Codex'
  $('models').classList.toggle('linked',selected)
  $('create').disabled=busy||desk.disabled.includes('rewrite')
  const count=sketch.attached.length
  $('notice').textContent=selected?'对话、谱面'+(count?'及 '+count+' 张草图':'')+'发往 '+(profile?.provider||setup.provider)+(vision?' · 允许发送渲染帧':' · 不发送渲染帧'):
    count?'已附草图，请选用支持图片输入的模型后发送':''
  $('sketch').disabled=busy||!desk.sketchLimit
  for(const b of document.querySelectorAll('[data-action]'))b.disabled=busy||desk.disabled.includes(b.dataset.action)
  for(const key of ['models','homeLink','edit','export','send','engine','scope','paste','settings','pin','library'])$(key).disabled=busy
  $('knowledge').disabled=busy||desk.disabled.includes('knowledge')
  $('motion').disabled=busy||desk.disabled.includes('hands')
  $('sources').disabled=busy||desk.disabled.includes('stem')
  $('startDraft').disabled=$('create').disabled
  $('startDraft').title=desk.disabled.includes('rewrite')?'请先在记忆与工具中启用改谱':''
  for(const b of document.querySelectorAll('.decision button, #attachments button'))b.disabled=busy
  message.disabled=busy
  $('send').innerHTML=icon(busy?'disc':'send')
  if(!live&&!native){
    $('notice').textContent='旧版服务仍可查看后台任务。请在任务结束后重启工作台，以使用全曲预览和新版对话。'
    for(const b of document.querySelectorAll('[data-action], #send, #renderMode, .decision button'))b.disabled=true
  }
}
$('engine').onchange=()=>{
  if($('engine').value==='setup'){$('engine').value=lastEngine;$('models').click();return}
  lastEngine=$('engine').value;vision=false;rememberModel();configure()
}
function chips(){
  const area=$('attachments');area.replaceChildren()
  $('sketchCount').hidden=!sketch.count
  $('sketchCount').textContent=sketch.count
  if(sketch.attached.length){
    const edit=button('草图 · '+sketch.count+' 张',sketch.open,'','edit')
    edit.title='编辑本组草图'
    const detach=button('×',sketch.detach,'skDetach')
    detach.title='从消息移除，保留暂存草图'
    area.append(edit,detach)
  }
  if(pinned!==null)area.append(button('位置 · '+stamp(pinned)+' ×',()=>{pinned=null;chips()}))
  if(quotedRange)area.append(button('范围 · '+(quotedRange.name||quotedRange.refs.join('–'))+' ×',()=>{quotedRange=null;chips()}))
  if(reference)area.append(button('参考 · '+reference.slice(0,22)+' ×',()=>{reference='';chips()}))
  if(simai)area.append(button('Simai · '+simai.length+' 字 ×',()=>{simai='';chips()}))
  if(candidate)area.append(button('候选谱 ×',()=>chooseScore(null,position)))
  for(const b of area.children)b.disabled=busy
}
function pin(t){
  pinned=clamp(t,0,m.duration-.001);chips();message.focus()
}
function selectProject(id){
  if(busy)return toast('请等待当前请求完成')
  stop();location.href='/?id='+id
}
async function load(){
  setup=await api('/api/setup',null,AbortSignal.timeout?.(15000))
  $('openProject').disabled=!setup.projects.length
  pid=setup.projects.find(p=>p.id===initial.get('id'))?.id
  $('openProject').title=setup.projects.length?'':'本机暂无工程'
  if(!pid){
    if(initial.has('id'))toast('找不到此工程，请重新选择')
    return
  }
  const [info,{practice},{mount},{mountLibrary},coordinates,render]=await Promise.all([
    api('/api/desk/'+pid,null,AbortSignal.timeout?.(60000)),import('./practice.js'),
    import('./direct.js'),import('./knowledge.js'),import('./positions.js'),import('./render.js')
  ])
  positions=coordinates.positions
  ;({clamp,waveform,time}=render)
  desk=info;m=desk.meta
  // Only enable resize-driven redraw once the grid is available.
  grid=positions(desk.positions,m.duration);s=desk.state
  if(desk.sketchLimit){
    const {sketchbook}=await import('./sketch.js')
    sketch=sketchbook({$,dialog,modal,button,stop,toast,limit:desk.sketchLimit,
      scoreKey:()=>[pid,desk.revision,candidate||'saved'].join('.'),
      location:()=>({grid,bar:quotedRange?.start??range?.start??bar(pinned??position)}),
      changed:()=>{chips();configure()}})
  }else $('sketch').title='服务重启后可以使用草图转谱'
  soundOn=localStorage.getItem('ndua.sfx')!=='off'
  // An older server can keep serving these files while a long draft is running.
  if(desk.nativePreview&&window.chrome?.webview){
    const {nativePreview}=await import('./native.js')
    native=nativePreview({slot:$('live'),detail:$('detail'),modal,project:pid,toggle:togglePlay,
      clock:data=>{
        if(data.error)toast(data.error)
        if(view!=='render')return
        $('play').disabled=!data.ready
        position=clamp(data.at,0,m.duration)
        if(playing!==data.playing){
          playing=data.playing;$('play').innerHTML=icon(playing?'pause':'play')
        }
        redraw()
      }})
  }else if('timelineAvailable' in desk){
    const {timeline}=await import('./timeline.js')
    live=timeline($('live'),desk.sounds)
  }
  document.body.classList.remove('landing')
  let saved
  try{saved=JSON.parse(sessionStorage.getItem('ndua.model.'+pid))||{}}catch{saved={}}
  profile=saved.profile||null
  lastEngine=saved.engine==='llm'&&(profile||setup.ready)?'llm':'local'
  $('engine').value=lastEngine
  position=clamp(Number(initial.get('at'))||0,0,m.duration-.01)
  opts={beats:8}
  document.title=s.title+' · AstraNotes'
  $('title').textContent=s.title;$('version').textContent='v'+desk.revision
  $('number').textContent=setup.projects.length
  $('status').textContent=desk.timelineAvailable?'MiaCode · 实时':'未检测到 MiaCode 解析器'
  $('status').classList.toggle('missing',!desk.timelineAvailable)
  if(native){$('status').textContent='MiaCode · 原生';$('status').classList.remove('missing')}
  else if(!live)$('status').textContent='旧版服务'
  $('sfx').hidden=!native&&!desk.sounds?.length
  $('sfx').setAttribute('aria-pressed',soundOn)
  $('startDraft').onclick=()=>$('create').click()
  $('dismissWelcome').onclick=()=>{
    localStorage.setItem('ndua.welcome.'+pid,'closed');$('welcome').hidden=true
  }
  for(const p of setup.projects){
    const b=button('',()=>selectProject(p.id),'project'+(p.id===pid?' active':''))
    const img=el('img'),label=el('div')
    img.alt='';img.src=p.bga?'/media/'+p.id+'/bg.jpg':'/logo.svg'
    label.append(el('b',p.title),el('small',draftLabel(p.draft)||p.origin||p.difficulty||''))
    b.title=p.title+(p.origin?' · '+p.origin:'')
    b.append(img,label);$('projects').append(b)
  }
  $('source').textContent=desk.simai
  for(const [name,value] of [['难度',s.difficulty.toUpperCase()+(s.difficulty==='Master'&&s.level?' '+s.level:'')],['速度',s.bpm+' BPM'],['Combo',grid.combos.length|| (s.simai?'—':0)]]){
    const stat=el('div');stat.append(el('small',name),el('b',value));$('stats').append(stat)
  }
  $('duration').textContent=time(m.duration)
  audio.src='/media/'+pid+'/track.mp3'
  $('bgMode').textContent=m.bga?'原始素材':'原始音频'
  welcome();chips();greet();desk.events.forEach(display);configure()
  resetRender()
  redraw()
  $('onsets').onclick=()=>{
    stop();rememberModel()
    const t=range?grid.resolve(range.refs[0]):position
    const url='/onsets.html?id='+pid+'&at='+t
    const w=window.open(url,'_blank')
    if(w)w.opener=null
    else toast('请允许打开采音工作台标签页')
  }
  window.addEventListener('focus',async()=>{
    try{
      const info=await api('/api/desk/'+pid+'/onsets')
      desk.hasOnsets=info.revision>0
    }catch{}
  })
  mountLibrary({$,post,dialog,el,button,desk,modal,stop,locate,toast,stamp})
  practice({$,desk,pid,dialog,modal,button,el,post,stop,locate,stamp,m,
    windowForTool:whole=>range?range.refs:[position<s.first||position>=m.duration-.01?'曲首':stamp(position),
      whole?'曲末':stamp(Math.min(m.duration,grid.seconds(Math.max(0,grid.beat(position))+16)))],
    resolveRange:(a,b)=>{const r=grid.range(a,b);return [r.from,r.to]},
    selection:()=>({candidate,simai,first,slot}),quote:pin})
  mount({$,api,post,el,button,dialog,modal,toast,stop,present,locate,stamp,setup,pid,desk,s,m,draftLabel,
    providerFields,rememberModel,selectProject,configure,feed,article,provider:()=>profile,
    refresh:(info)=>{
      const changed=desk.revision!==info.revision
      Object.assign(desk,info);s=desk.state
      if(changed||!candidate)grid=positions(desk.positions,m.duration)
      if(changed){range=null;quotedRange=null;candidate=null;pinned=null;chips()}
      if(changed||!candidate)$('source').textContent=desk.simai
      $('version').textContent='v'+desk.revision
      const values=$('stats').querySelectorAll('b')
      values[0].textContent=s.difficulty.toUpperCase()+' '+s.level
      values[1].textContent=s.bpm+' BPM';values[2].textContent=grid.combos.length|| (s.simai?'—':0)
      if(changed){charts.clear();resetRender()}
      welcome()
      configure();redraw()
    }})
  if(desk.activeTurn){
    const turn=desk.activeTurn
    message.value=turn.prompt
    if(typeof turn.at==='number')pinned=turn.at
    if(Array.isArray(turn.selection)){
      try{quotedRange=grid.range(...turn.selection)}
      catch{toast('原引用范围已不适用于当前谱面，重新发送前请检查。')}
    }
    chips();watchTurn(turn)
  }
  if(desk.events.length||desk.goal)feed.scrollTop=feed.scrollHeight
  const libraryView=initial.get('library')
  if(['segments','guide'].includes(libraryView)&&!$('knowledge').disabled){
    initial.delete('library')
    $('knowledge').click()
    document.querySelector('#kb [data-view="'+libraryView+'"]')?.click()
  }
}
function redraw(){
  if(!s)return
  live?.draw(position)
  $('pin').title='引用当前播放位置 · '+stamp(position)
  $('clock').textContent=time(position,true)
  $('bar').textContent=stamp(position)+(grid.combos.length?' · C'+grid.combo(position)+' / '+grid.combos.length:' · '+bars()+' 小节')
  waveform(grid,m,position,range)
}
new ResizeObserver(redraw).observe($('track'))
new ResizeObserver(()=>live?.draw(position)).observe($('stage'))
let playbackId=0
function stop(){
  native?.pause()
  playing=false;playbackId++;live?.fx.stop();video.pause();audio.pause();$('play').innerHTML=icon('play')
}
function movie(src,from,length){
  stop();shown=src?{url:src,start:from,duration:length,kind:'clip'}:null
  if(src){
    video.src=src;video.muted=false;video.playbackRate=rate
    video.onloadedmetadata=()=>{if(shown?.url===src&&!playing)video.currentTime=clamp(position-from,0,video.duration)}
  }else{video.removeAttribute('src');video.load()}
}
function panel(){
  const artifact=view==='artifact'
  $('live').hidden=view!=='render'
  native?.layout()
  if(view!=='render')$('play').disabled=false
  $('source').hidden=view!=='code'
  $('still').hidden=!(artifact&&shown.kind==='frame')
  video.hidden=!(view==='original'&&m.bga||artifact&&shown.kind==='clip')
  video.controls=artifact
  $('empty').hidden=view!=='original'||!!m.bga
  $('emptyMessage').textContent='此工程只有音频'
  const score=candidate?'候选谱':'v'+desk.revision
  $('sourceName').textContent=view==='code'?'Simai · '+score:view==='original'?'原始素材 · 音频时钟':
    artifact?shown.label+' · 记录':score+' · '+liveLabel
  $('restore').hidden=!(artifact||candidate)
  $('restore').textContent=artifact?'回到全曲':'返回原谱'
  for(const [k,v] of [['renderMode','render'],['bgMode','original'],['codeMode','code']])$(k).classList.toggle('on',view===v)
  live?.draw(position)
}
function chooseScore(id,t){
  candidate=id;range=null;quotedRange=null;pinned=null;simai=''
  position=clamp(t,0,m.duration-.001)
  chips();configure();resetRender()
}
async function resetRender(){
  if(!live&&!native)return original()
  view='render';movie(null)
  const key=desk.revision+':'+(candidate||'saved')
  if(key===loadedKey){native?.seek(position);panel();redraw();return}
  loadedKey=key
  if(native){native.begin();$('play').disabled=true}
  else live.load(blank)
  liveLabel='读取时间轴…'
  $('source').textContent=candidate?'读取候选谱…':desk.simai
  grid=positions(desk.positions,m.duration)
  const combo=$('stats').querySelectorAll('b')[2]
  combo.textContent=candidate?'…':grid.combos.length
  panel();redraw()
  try{
    if(!charts.has(key)){
      if(charts.size>=4)charts.delete(charts.keys().next().value)
      const score=native?(candidate?post('preview-score',{candidate}):Promise.resolve({state:s})):
        (candidate||s.simai.trim()?post('timeline',{candidate}):Promise.resolve(blank))
      charts.set(key,score)
    }
    const data=await charts.get(key)
    if(key!==loadedKey)return
    if(candidate){
      grid=positions(data.positions,m.duration)
      $('source').textContent=data.simai
    }
    combo.textContent=grid.combos.length
    if(native)native.load(data.state,position,m.duration,rate,soundOn)
    else live.load(data)
    const populated=native?data.state.simai.trim():data.notes.length
    liveLabel=data.warning?'部分音符未解析':populated?'全曲实时':'空谱'
    if(data.warning)toast(data.warning)
  }catch(ex){
    charts.delete(key)
    if(key!==loadedKey)return
    loadedKey='';liveLabel=native?'加载失败 · 点击谱面重试':'解析失败 · 仅音频';toast(ex.message)
  }
  panel();redraw()
}
function original(){
  view='original';movie(m.bga?'/media/'+pid+'/pv.mp4':null,0,m.duration)
  video.muted=true;audio.currentTime=position;panel()
}
function locate(t){
  stop();position=clamp(t,0,m.duration-.001)
  if(view==='render')native?.seek(position)
  if(view==='original'){audio.currentTime=position;if(m.bga&&video.readyState)video.currentTime=Math.min(position,video.duration)}
  if(view==='artifact')resetRender()
  redraw()
}
function present(result,label){
  stop()
  view='artifact';position=result.start
  if(result.kind==='clip')movie(result.url,result.start,result.duration)
  else{movie(null);$('still').src=result.url}
  shown={...result,label};redraw();panel()
}
video.ontimeupdate=()=>{
  if(view==='artifact'&&shown){position=shown.start+video.currentTime;redraw()}
}
async function togglePlay(){
  if($('play').disabled)return
  if(playing){stop();return}
  if(view==='code'||view==='artifact')resetRender()
  feed.querySelectorAll('video,audio').forEach(o=>o.pause())
  const raw=view==='original'
  if(native&&!raw){native.play();return}
  if(position>=m.duration-.04)position=0
  audio.currentTime=position;audio.playbackRate=rate
  if(!raw&&soundOn)live.fx.unlock()
  if(raw&&m.bga&&video.readyState){video.currentTime=Math.min(video.duration,position);video.play().catch(()=>{})}
  const n=++playbackId
  playing=true;$('play').innerHTML=icon('pause')
  try{await audio.play()}catch{
    if(n===playbackId){stop();toast('无法播放，请检查音频文件')}
    return
  }
  function update(){
    if(!playing||playbackId!==n)return
    position=clamp(audio.currentTime,0,m.duration-.001)
    if(raw&&m.bga&&video.readyState&&!video.seeking&&position<video.duration&&Math.abs(position-video.currentTime)>.1)video.currentTime=position
    if(!raw&&soundOn&&!audio.seeking&&!audio.paused)live.fx.tick(position,rate)
    redraw()
    if(audio.ended||audio.paused)stop()
    else requestAnimationFrame(update)
  }
  update()
}
$('play').onclick=$('live').onclick=togglePlay
$('prev').onclick=()=>locate(position-1/30)
$('next').onclick=()=>locate(position+1/30)
$('speed').onchange=e=>{rate=Number(e.target.value);audio.playbackRate=rate;video.playbackRate=rate;live?.fx.stop();native?.rate(rate)}
$('sfx').onclick=()=>{
  soundOn=!soundOn;localStorage.setItem('ndua.sfx',soundOn?'on':'off')
  $('sfx').setAttribute('aria-pressed',soundOn)
  if(native)native.sound(soundOn)
  else if(soundOn)live.fx.unlock()
  else live.fx.stop()
}
$('full').onclick=()=>document.fullscreenElement?document.exitFullscreen():$('stage').requestFullscreen()
$('renderMode').onclick=resetRender
$('restore').onclick=()=>view==='artifact'?resetRender():chooseScore(null,position)
$('bgMode').onclick=original
$('codeMode').onclick=()=>{stop();view='code';panel()}
$('pin').onclick=()=>{stop();pin(position)}
const waveTime=e=>clamp(e.offsetX/$('wave').clientWidth,0,1)*m.duration
$('wave').onpointerdown=e=>{if(e.button===0){drag=waveTime(e);$('wave').setPointerCapture(e.pointerId)}}
$('wave').onpointerup=e=>{
  if(drag===null)return
  const t=waveTime(e)
  if(Math.abs(t-drag)>5*m.duration/$('wave').clientWidth){
    range=selectBars(bar(Math.min(t,drag)),bar(Math.max(t,drag)))
    locate(range.from)
  }else locate(t)
  drag=null
}
$('wave').ondblclick=()=>{range=null;redraw()}
$('wave').onpointercancel=()=>drag=null

function article(tag,time){
  const a=el('article'),head=el('div','','entryHead'),mark=el('span','','mark')
  const avatar=el('img')
  avatar.src='/logo.svg';avatar.alt=''
  mark.append(avatar)
  head.append(mark,el('span','AstraNotes'),el('small',tag))
  if(time)head.append(el('time',new Date(time*1000).toLocaleTimeString('zh-CN',{hour:'2-digit',minute:'2-digit'})))
  a.append(head);feed.append(a);return a
}
function welcome(){
  $('welcome').hidden=!!(s.simai.trim()||desk.goal||localStorage.getItem('ndua.welcome.'+pid))
}
function greet(){
  if(desk.goal||desk.events.length||!$('welcome').hidden)return
  const menu=el('div','','suggest')
  const items=[['spark','创作完整草稿',()=>$('create').click()],
    ['code','编辑 Simai',()=>$('edit').click()],['movie',m.bga?'查看原始素材':'试听原曲',original]]
  for(const [ico,title,fn] of items){
    const b=button(title,fn,'',ico);b.insertAdjacentHTML('beforeend',icon('arrow'));menu.append(b)
  }
  feed.append(menu)
}
function userEntry(prompt,revision,cursor,selection){
  feed.querySelector('.suggest')?.remove()
  const d=el('div','','user')
  const meta=['v'+revision]
  if(cursor)meta.push(cursor)
  if(selection)meta.push(selection.join('–'))
  d.append(el('small',meta.join(' · ')),el('div',prompt,'bubble'));feed.append(d)
  return d
}
function confirmDecision(id,undo=false){
  const label=undo?'撤销改稿':'应用改稿'
  dialog(label,undo?'<p>将恢复应用前的谱面，并保留一条撤销记录。</p>':
    '<p>将用候选谱替换当前 v'+desk.revision+'。下一次修改前，可以在这条对话中撤销。</p>',label,async()=>{
    await post(undo?'undo-decision':'decision',{candidate:id,apply:!undo})
    location.href='/?id='+pid+'&at='+position
  })
}
async function decide(id,apply,saveAs=false){
  if(busy)return
  try{
    const result=await post('decision',{candidate:id,apply,saveAs})
    if(result.id){rememberModel(result.id);selectProject(result.id);return}
    location.href='/?id='+pid+'&at='+position
  }catch(ex){toast(ex.message)}
}
function songButton(item){
  const b=button('',()=>{reference=[item.title,item.artist,item.category,...(item.levels||[])].join(' · ');chips();modal.close();message.focus()},'match','plus')
  const box=el('div');box.append(el('b',item.title+' · '+item.artist),el('small',(item.levels||[]).join('　')))
  b.append(box);return b
}
function display(e){
  const u=userEntry(e.prompt||titles[e.action]||'工具调用',e.revision,e.cursor,
    e.selection&&[e.selection.start,e.selection.end])
  if(e.reference)u.append(el('small','引用 · '+e.reference.slice(0,72)))
  if(e.sketches?.length){
    const details=el('details','','skHistory')
    details.append(el('summary','草图 · '+e.sketches.length+' 张 · '+e.sketches[0].start+' 起'))
    for(const row of e.sketches)details.append(el('div','#'+row.image+'　'+row.start+' → '+row.end+(row.description?'　'+row.description:'')))
    u.append(details)
  }
  const a=article((e.engine==='local'?'本地工具':e.engine)+' · '+(titles[e.action]||'工具'),e.created)
  const reply=el('p','',e.error?'warning':'')
  for(const piece of String(e.reply).split(/((?<![a-z0-9])(?:B\d+:\d+(?:\.\d+)?|C\d+)(?![a-z0-9]))/ig)){
    if(e.revision===desk.revision&&/^(B\d+:|C\d+)/i.test(piece)){
      try{
        const at=grid.resolve(piece)
        reply.append(button(piece,()=>locate(at),'refLink'))
        continue
      }catch{}
    }
    reply.append(piece)
  }
  a.append(reply)
  if(e.media){
    const r=e.media,box=el('div','','result'),node=el(r.kind==='clip'?'video':'img')
    const show=()=>present(r,(r.source==='snippet'?'Simai 片段':e.candidate?'候选稿':'v'+e.revision)+' · '+r.difficulty)
    node.width=282;node.height=282;node.src=r.url
    if(r.kind==='clip'){
      node.controls=true;node.preload='none';node.playsInline=true
      node.onplay=()=>{stop();feed.querySelectorAll('video').forEach(o=>{if(o!==node)o.pause()})}
    }else{node.alt='MiaCode '+stamp(r.start);node.onclick=show}
    const row=el('div','','row'),link=el('a','下载')
    link.href=r.url;link.download=r.file
    row.append(el('small','MiaCode · '+r.frames+' 帧 · v'+e.revision),button('在右侧查看',show),link)
    if(r.kind==='clip')row.append(button('引用此刻',()=>{
      node.pause();pin(r.start+node.currentTime)
    }))
    const media=el('details')
    media.append(el('summary','MiaCode · '+(r.kind==='clip'?'片段':'取帧')+' · '+stamp(r.start)),box)
    media.ontoggle=()=>{if(!media.open&&r.kind==='clip')node.pause()}
    box.append(node,row);a.append(media)
  }
  if(e.stem){
    const sound=el('audio')
    sound.src='/api/desk/'+pid+'/stem/'+e.stem.name
    sound.controls=true;sound.onloadedmetadata=()=>sound.currentTime=e.stem.start
    sound.onplay=()=>{stop();if(sound.currentTime>=e.stem.end)sound.currentTime=e.stem.start}
    sound.ontimeupdate=()=>{if(sound.currentTime>=e.stem.end)sound.pause()};a.append(sound)
  }
  if(e.results)e.results.forEach(x=>a.append(songButton(x)))
  if(e.proposal){
    const row=el('div','','row decision')
    if(e.decision==='saved')row.append(button('打开对话稿',()=>selectProject(e.savedAs)))
    else if(e.decision){
      row.append(el('small',e.decision==='applied'?'已应用':e.decision==='undone'?'已撤销':'已放弃'))
      if(e.decision==='applied'&&desk.revision===e.undoRevision)
        row.append(button('撤销改稿',()=>confirmDecision(e.proposal,true)))
    }
    else{
      const drafting=['running','review','paused'].includes(desk.goal?.status)
      if(e.revision===desk.revision){
        row.append(button('预览候选谱',()=>{
          if(busy)return
          let t=e.at??position
          if(e.selection&&!e.sketches)try{t=positions(desk.positions,m.duration).resolve(e.selection.start)}catch{}
          chooseScore(e.proposal,t)
        },'secondary'))
        if(!drafting)row.append(button('应用改稿',()=>confirmDecision(e.proposal),'primary'))
      }else row.append(el('small','原谱已更新，可保留这份候选稿'))
      row.append(button('另存为独立工程',()=>decide(e.proposal,false,true)),button('放弃',()=>decide(e.proposal,false)))
    }
    a.append(row)
  }
  for(const issue of (e.issues||[]).slice(0,6)){
    a.append(button('第 '+(Math.floor(issue.t/16)+1)+' 小节 · '+issue.text,()=>locate(grid.seconds(issue.t/4)),'warning'))
  }
  if(e.trace.length||e.muri||e.snippet||e.progress?.length){
    const details=el('details')
    details.append(el('summary','执行记录 · '+(e.progress?.length||e.trace.length)+' 步'))
    if(e.progress)details.append(progressList(e.progress))
    for(const t of e.trace)details.append(el('p',t.tool+'　'+t.detail))
    if(e.muri)details.append(el('pre',e.muri.log))
    if(e.snippet)details.append(el('pre',e.snippet))
    a.append(details)
  }
  if(e.action==='clip'&&e.prompt===titles.clip){
    const record=el('details','','oldClip')
    record.append(el('summary','历史片段'+(e.position?' · '+e.position:'')+(e.error?' · 未完成':'')),u,a)
    feed.append(record)
  }
}
function progressList(steps){
  const list=el('ol','','progressSteps')
  for(const step of steps){
    const li=el('li')
    li.append(el('time',step.at<60?step.at.toFixed(1)+' s':time(step.at)),el('span',step.label))
    list.append(li)
  }
  return list
}
async function send(action='auto'){
  if(busy||!s||(!live&&!native))return
  let prompt=message.value.trim()
  const drawing=sketch.attached.length>0
  if(drawing){
    if(simai)return toast('草图和临时 Simai 不能同时发送，请移除其中一项')
    if(action!=='auto')return toast('请点发送生成候选谱，或先移除草图再使用快捷工具')
    if(desk.disabled.includes('rewrite')||desk.disabled.includes('muri'))return toast('请在记忆与工具中启用生成候选谱和 MiaCode 无理检测')
    if($('engine').value!=='llm')return $('models').click()
    if(profile?.vision===false)return toast('所选 Codex 模型不支持图片，请切换模型')
    if(!prompt)prompt='参考草图编写或修改标注范围内的谱面。'
  }
  if(!prompt&&action==='auto'&&!simai)return
  if(simai&&action==='auto')action=/片段|视频|\/clip/.test(prompt)?'clip':'frame'
  if(candidate&&action==='rewrite')return toast('请先应用候选稿或切回原谱')
  if(!prompt)prompt=titles[action]+(simai?' · 临时 Simai':'')
  if(desk.disabled.includes(action))return toast('请先在记忆与工具中启用该功能')
  if(simai&&action!=='clip'&&action!=='frame'&&action!=='auto')return toast('临时 Simai 仅供取帧和渲染，请先移除后再操作工程')
  stop()
  const body={...opts,...providerFields(),engine:$('engine').value,
    vision,action,prompt,reference,candidate,background:true}
  if(drawing){
    try{body.sketches=sketch.payload()}catch(ex){return toast(ex.message)}
  }
  if(simai)Object.assign(body,{simai,first,slot})
  if(pinned!==null)body.at=pinned
  else if(!quotedRange&&(action==='frame'||action==='clip'||/^\/(frame|clip)$/i.test(prompt)))
    body.toolAt=Math.min(position,m.duration-.001)
  if(quotedRange){
    body.selection=quotedRange.refs
    if(quotedRange.name){body.start=quotedRange.start;body.end=quotedRange.end}
  }
  await watchTurn(body)
}
async function watchTurn(info){
  busy=true;configure()
  const pending=userEntry(info.prompt,desk.revision,typeof info.at==='number'?stamp(info.at):info.at,info.selection)
  const doing=article('执行中'),phase=$('turnPhase'),cancel=$('stopTurn')
  let cancelling=false,failed=0,last='',wake,request
  const since=performance.now()-(info.elapsed||0)*1000
  const elapsed=()=>{
    const seconds=(performance.now()-since)/1000
    const received=info.chars?' · 已接收 '+info.chars+' 字符':''
    $('turnTime').textContent='已用 '+time(seconds)+received
  }
  const timer=setInterval(elapsed,500)
  elapsed()
  $('turnProgress').hidden=false
  phase.textContent='提交本轮请求…'
  cancel.disabled=false;cancel.textContent='停止生成'
  cancel.onclick=()=>{
    cancelling=true;cancel.disabled=true
    phase.textContent='正在停止本轮请求…'
    cancel.textContent='停止中…'
    wake?.()
    request?.abort()
  }
  const scroll=()=>{feed.scrollTop=feed.scrollHeight}
  scroll()
  try{
    if(!info.id)info=await post('turn',info)
    while(info.status==='running'){
      const steps=info.steps
      if(!cancelling&&!failed)phase.textContent=steps.at(-1)?.label||'已提交，等待读取工程'
      const mark=JSON.stringify(steps)
      if(mark!==last){
        const follow=feed.scrollHeight-feed.scrollTop-feed.clientHeight<64
        last=mark;doing.querySelector('ol')?.remove();doing.append(progressList(steps))
        if(follow)scroll()
      }
      elapsed()
      if(!cancelling||failed)await new Promise(resolve=>{
        const delay=setTimeout(resolve,failed?1200:500)
        wake=()=>{clearTimeout(delay);resolve()}
      })
      wake=null
      const stopping=cancelling
      request=new AbortController()
      const timeout=setTimeout(()=>request.abort(),8000)
      try{
        info=await post(stopping?'turn-stop':'turn-status',{turn:info.id},request.signal)
        failed=0
      }catch(ex){
        if(!stopping&&cancelling)continue
        if(ex.status&&ex.status<500)throw ex
        failed++
        phase.textContent=cancelling?'连接中断，正在重试停止…':'连接中断，正在重新获取进度…'
      }finally{clearTimeout(timeout);request=null}
    }
    if(info.status==='failed')throw Error(info.error)
    if(info.status==='cancelled'){
      doing.querySelector('small').textContent='已停止'
      doing.append(el('p','本轮未写入谱面或对话记录。可以修改消息后重新发送。','hint'))
      return
    }
    const event=info.event
    pending.remove();doing.remove()
    if(!desk.events.some(e=>e.id===event.id)){desk.events.push(event);display(event)}
    if(!event.error&&(!event.sketches||event.proposal)){
      if(event.sketches&&event.revision===desk.revision&&event.candidate===candidate)sketch.clear()
      message.value='';pinned=null;quotedRange=null;reference='';simai='';chips()
    }
    scroll()
  }catch(ex){
    doing.querySelector('small').textContent='请求异常'
    doing.append(el('p',ex.message,'warning'))
  }finally{
    clearInterval(timer);cancel.onclick=null;$('turnProgress').hidden=true
    busy=false;configure()
  }
}
document.querySelectorAll('[data-action]').forEach(b=>b.onclick=()=>send(b.dataset.action))
$('send').onclick=()=>send()
message.onkeydown=e=>{if(e.key==='Enter'&&!e.shiftKey&&!e.isComposing){e.preventDefault();send()}}

$('homeLink').onclick=()=>{if(!busy){stop();location.href='/'}}
$('openProject').onclick=()=>{
  if(!setup)return toast('正在读取本机工程')
  dialog('打开工程','<div id="openList"></div>')
  const list=$('openList')
  for(const p of setup.projects){
    const b=button('',()=>selectProject(p.id),'project')
    const img=el('img'),label=el('div')
    img.alt='';img.loading='lazy';img.src=p.bga?'/media/'+p.id+'/bg.jpg':'/logo.svg'
    label.append(el('b',p.title),el('small',[draftLabel(p.draft),p.difficulty,p.level,p.origin,new Date(p.modified*1000).toLocaleString('zh-CN')].filter(Boolean).join(' · ')))
    b.append(img,label);list.append(b)
  }
}
function importProject(existing){
  const music='<label>音乐文件<input required type="file" name="music" accept="audio/*,.flac,.ogg,.m4a"></label>'
  const chart=existing?'<input type="hidden" name="mode" value="chart">'+
    '<label>谱面文件 · UTF-8<input type="file" name="chart" accept=".txt,.simai"></label>'+
    '<label>或粘贴谱面<textarea name="simai" rows="4" placeholder="(120){4}1,2,3,4,E" maxlength="600000"></textarea></label>'+
    '<div class="row"><label>难度槽<select name="slot" id="importSlot"><option value="">自动选取 · Master 优先</option></select></label>'+
    '<label>首拍偏移（秒）<input name="first" type="number" min="0" step="any" placeholder="默认 0"></label></div>'+
    '<p>仅导入一个难度。完整文件优先采用谱内的首拍偏移、曲师、谱师与等级。纯正文默认 Master。</p>':''
  dialog(existing?'导入 Simai':'新建谱面',music+chart+
    '<label>BGA 视频 · 可选<input name="bga" type="file" accept="video/*,.mkv"></label><label>曲名 · 可选<input name="title" maxlength="100" placeholder="默认采用谱面曲名或音乐文件名"></label><p>素材保存在本机。音频 3 秒至 10 分钟，文件合计上限 1 GiB。</p>',
    '创建工程',async fd=>{
      if(existing&&!fd.get('chart').name&&!fd.get('simai').trim())throw Error('请上传谱面文件或粘贴正文')
      const r=await api('/api/import',fd);selectProject(r.id)
    })
  if(existing)['Easy','Basic','Advanced','Expert','Master','Re:Master','Original'].forEach((name,i)=>$('importSlot').append(new Option(name,i+1)))
}
$('import').onclick=()=>importProject(false)
$('fromChart').onclick=()=>importProject(true)
$('export').onclick=async()=>{
  if(candidate)return toast('当前正在查看候选谱，请先应用改稿或切回已保存版本')
  try{
    const r=await api('/api/project/'+pid+'/export',{state:s,revision:desk.revision})
    dialog('已导出当前谱面','<p id="path"></p><p id="level"></p><a id="zip">下载 Simai ZIP</a>')
    $('path').textContent=r.path;$('level').textContent='请选择 '+s.difficulty+' 难度。MiaCode MuriDump 静态 '+r.check.muri.static+' 项，动态 '+r.check.muri.dynamic+' 项。'
    $('zip').href='/api/download/'+r.id
    const launch=async target=>{
      try{await api('/api/open/'+r.id+'/'+target,{});$('error').textContent='已请求打开'}
      catch(ex){$('error').textContent=ex.message}
    }
    $('buttons').append(button('复制路径',async()=>{try{await navigator.clipboard.writeText(r.path);$('error').textContent='已复制'}catch{$('error').textContent='请手动复制路径'}},'secondary'),button('打开目录',()=>launch('folder'),'primary'))
    if(setup.editor)$('buttons').append(button('启动 Majdata',()=>launch('editor'),'secondary'))
  }catch(e){toast(e.message)}
}
function scope(quote){
  stop()
  dialog(quote?'引用范围':'定位与选区','<p>'+(quote?'仅随本条消息发送。点击输入框上方的标签可移除引用。':'选区可用于试听和双手模拟。需要随消息发送时，请点击「引用范围」。')+'</p>'+
    '<label>定位方式<select id="scopeMode"><option value="bars">小节</option><option value="beat">小节 : 拍</option><option value="combo">Combo</option></select></label>'+
    '<div class="row"><label>起点<input id="a" required></label><label>终点<input id="b" required></label></div>'+
    '<p id="scopeTips"></p><div id="scopePreview"></div><label>/clip 工具长度（拍）<input id="beats" type="number" min=".125" step="any" required></label>'+
    '<p>每拍为一个四分音符，随谱面变速。仅工具视频限 15 秒，全曲播放不受影响。当前采用 '+desk.positions.source+'。</p>',
    quote?'插入引用':'选中并定位',()=>{
      const r=read()
      range=r;opts.beats=Number($('beats').value)
      if(quote){
        quotedRange=r;chips()
        modal.addEventListener('close',()=>message.focus(),{once:true})
      }
      locate(r.from)
    })
  const mode=$('scopeMode'),a=$('a'),b=$('b'),total=grid.combos.length
  $('beats').value=opts.beats
  mode.options[2].disabled=!total
  function read(){
    if(mode.value==='beat')return grid.range(a.value.trim(),b.value.trim())
    const l=Number(a.value),r=Number(b.value)
    if(!Number.isInteger(l)||!Number.isInteger(r)||l<1||r<l||r>(mode.value==='combo'?total:bars()))throw Error('请检查选区范围')
    return mode.value==='bars'?selectBars(l,r):grid.range('C'+l,'C'+r)
  }
  function preview(){
    try{
      const r=read()
      $('scopePreview').textContent=stamp(r.from)+' → '+stamp(mode.value==='combo'?grid.resolve(r.refs[1]):r.to)
    }catch(e){$('scopePreview').textContent=e.message}
  }
  mode.onchange=()=>{
    const beat=mode.value==='beat',combo=mode.value==='combo'
    a.type=b.type=beat?'text':'number'
    a.min=b.min=1;a.max=b.max=combo?total:bars()
    const selected=range?.refs
    if(combo){
      const use=selected?.every(v=>/^C\d+$/.test(v))
      a.value=use?selected[0].slice(1):1
      b.value=use?selected[1].slice(1):Math.max(1,grid.combo(position))
    }else if(beat){
      a.value=selected?(range.from===0?'曲首':stamp(range.from)):position<s.first?'曲首':stamp(position)
      b.value=selected?stamp(range.to):stamp(Math.min(m.duration,grid.seconds(grid.beat(position)+4)))
    }else [a.value,b.value]=range?[range.start,range.end]:[bar(position),bar(position)]
    $('scopeTips').textContent=combo?'共 '+total+' 个判定，含首尾。同押逐个计，长按计起点，星头与各轨尾分计。同刻按正文排序，试听保留同拍音符。':beat?'例如 B2:1 到 B3:2.5，包含起点，不含终点。也可填写曲首、曲末。':'共 '+bars()+' 小节，起止小节均包含。'+(!total?' 有效谱面写入后可使用 Combo。':'')
    preview()
  }
  a.oninput=b.oninput=preview
  if(!quote){
    $('buttons').prepend(button('只跳转',()=>{try{const start=mode.value==='combo'?'C'+a.value:mode.value==='bars'?'B'+a.value+':1':a.value;locate(grid.resolve(start));modal.close()}catch(e){$('error').textContent=e.message}},'secondary'))
    if(range)$('buttons').prepend(button('清除选区',()=>{range=null;redraw();modal.close()}))
  }
  mode.value=range?.refs[0][0]==='C'?'combo':range&&!range.name?'beat':'bars'
  mode.onchange()
}
$('scope').onclick=()=>scope(true)
$('bar').onclick=()=>scope(false)
$('paste').onclick=()=>{
  dialog('预览 Simai 片段','<label>粘贴谱面正文或完整 maidata.txt<textarea id="raw" rows="7" placeholder="(128){4}1,2,3,4,5-1[4:1],,,,E" required maxlength="90000"></textarea></label><label>临时难度槽<select id="simaiSlot"><option value="">使用工程难度</option><option value="1">Easy</option><option value="2">Basic</option><option value="3">Advanced</option><option value="4">Expert</option><option value="5">Master</option><option value="6">Re:Master</option><option value="7">Original</option></select></label><label>正文首拍（歌曲秒数）<input id="anchor" type="number" min="0" step="any" required></label><p>仅用于临时渲染，沿用工程音视频。完整文件使用自身的 first 和上方选中的难度。添加后点击取帧，或输入 /clip 渲染片段。</p>','附在消息中',()=>{
    simai=$('raw').value.trim();first=Number($('anchor').value);slot=$('simaiSlot').value;chips()
  })
  $('simaiSlot').value=simai?slot:'';$('raw').value=simai;$('anchor').value=simai?first:(pinned??position).toFixed(3);$('anchor').max=m.duration
}


$('settings').onclick=()=>{
  dialog('工程记忆与工具',
    '<label>长期编排要求<textarea id="memory" maxlength="2500" placeholder="例如，副歌保留左右交替，难度控制在 Expert…"></textarea></label>'+
    '<p>按工程保存在本机，模型模式会附带这段记忆和最近六轮对话。整曲自动任务需要写谱、复核、取帧、渲染及无理检测。关闭工具不会中断正在执行的任务，请先暂停。</p><div id="permissions"></div>'+
    '<p>工具调用完成后，可展开消息下的执行记录查看操作依据、参数与校验结果。</p>','保存设置',async()=>{
      const disabled=Object.keys(titles).filter(t=>$('allow-'+t)&&!$('allow-'+t).checked)
      const memory=$('memory').value
      await post('preferences',{disabled,memory})
      Object.assign(desk,{disabled,memory});configure()
    })
  $('memory').value=desk.memory
  for(const key of ['frame','clip','review','rewrite','search','muri','hands','stem','knowledge']){
    const label=el('label',titles[key]),check=el('input')
    check.type='checkbox';check.id='allow-'+key;check.checked=!desk.disabled.includes(key)
    label.prepend(check);$('permissions').append(label)
  }
}
$('models').onclick=()=>{
  dialog('选择模型接入方式',
    '<label>连接方式<select id="connection"><option value="codex">本地 Coding Agent · Codex</option><option value="custom">API · 自定义端点与密钥</option><option value="env">API · 本机环境变量</option></select></label>'+
    '<p id="provider"></p><div id="custom"><label>Base URL<input id="base" type="url" placeholder="https://…/v1"></label><label>模型 ID<input id="name" maxlength="128" placeholder="模型名称"></label><label>API Key<input id="secret" type="password" autocomplete="off" placeholder="仅保存在服务进程内存中"></label></div>'+
    '<div id="codexBox"><div class="row"><label>本机可用模型<select id="codexChoice" disabled></select></label><button type="button" class="secondary" id="detect">重新检测</button></div><p id="codexStatus"></p></div>'+
    '<label><input type="checkbox" id="vision">允许模型查看 MiaCode 渲染帧</label>'+
    '<p>项目对话会发送消息、谱面正文、记忆和引用。主动附上的草图会随消息发送，需要支持图片输入的模型。上方开关只控制渲染帧。整曲任务另行确认音频、BGA 和回放画面的发送范围。</p>'+
    '<p id="connectionInfo"></p>','保存并选用',async()=>{
      const mode=$('connection').value,old=profile
      let next=null
      if(mode==='codex'){
        const model=$('codexChoice').value
        if(!model||$('codexChoice').disabled)throw Error('请先确认 Codex 已登录且可以选择模型')
        const modes=$('codexChoice').selectedOptions[0].dataset
        next={kind:'codex',model,provider:'Codex · ChatGPT',audio:modes.audio==='true',vision:modes.vision==='true'}
      }else if(mode==='custom'){
        next=await api('/api/profile',{base:$('base').value,model:$('name').value,key:$('secret').value})
      }else if(!setup.ready)throw Error('尚未配置环境变量，请选用其他连接方式')
      $('secret').value=''
      profile=next
      if(old?.id)await api('/api/profile',{forget:old.id})
      vision=$('vision').checked&&!$('vision').disabled
      lastEngine='llm';$('engine').value='llm';rememberModel();configure()
    })
  const choice=$('codexChoice'),detect=$('detect'),mode=$('connection')
  // The same dialog may already be displaying another form when discovery finishes.
  const current=()=>modal.open&&choice.isConnected
  const updateVision=()=>{
    const unsupported=mode.value==='codex'&&choice.selectedOptions[0]?.dataset.vision!=='true'
    $('vision').disabled=unsupported
    if(unsupported)$('vision').checked=false
  }
  async function discover(){
    if(detect.disabled)return
    choice.disabled=detect.disabled=true;choice.replaceChildren(new Option('正在检测登录与模型…',''))
    $('codexStatus').textContent='仅向本机 Codex 请求模型列表。'
    try{
      const result=await api('/api/codex/models',{})
      if(!current())return
      if(!result.models.length)throw Error('本机没有可选的 Codex 模型')
      choice.replaceChildren(...result.models.map(item=>{
        const opt=new Option(item.label,item.id);opt.dataset.vision=String(item.vision);opt.dataset.audio=String(item.audio);return opt
      }))
      const want=profile?.kind==='codex'?profile.model:result.preferred
      if(result.models.some(item=>item.id===want))choice.value=want
      choice.disabled=false
      $('codexStatus').textContent='ChatGPT 已登录 · '+result.models.length+' 个可用模型'
    }catch(e){
      if(!current())return
      choice.replaceChildren(new Option('连接不可用',''))
      $('codexStatus').textContent=e.message
    }finally{
      if(current()){detect.disabled=false;updateVision()}
    }
  }
  choice.onchange=updateVision;detect.onclick=discover
  mode.value=profile?.kind==='codex'?'codex':profile?'custom':setup.ready?'env':'codex'
  mode.onchange=()=>{
    const via=mode.value==='codex'
    $('custom').hidden=mode.value!=='custom';$('codexBox').hidden=!via
    $('provider').textContent=via?'复用本机 Codex 的 ChatGPT 登录。推理由云端完成，消耗账户额度。':
      mode.value==='env'?(setup.ready?setup.provider+' · '+setup.model:'未配置环境变量'):'使用兼容 Chat Completions 的 API。'
    $('connectionInfo').textContent=via?'每次使用独立、只读的临时会话。AstraNotes 不读取登录凭证。':'自定义连接需单独提供密钥。重启服务后需重新连接。接口可能计费。'
    if(via&&choice.disabled)discover()
    updateVision()
  }
  if(profile?.id)$('name').value=profile.model
  mode.onchange();$('vision').checked=vision
  modal.onclose=()=>{if($('secret'))$('secret').value=''}
}
function library(){
  dialog('谱面参考',
    '<div class="row"><label>曲名 / 曲师<input id="query" placeholder="例如 PANDORA"></label><button type="button" id="lookup" class="primary">查询</button></div>'+
    '<div class="row"><button type="button" id="refreshSongs" class="secondary">刷新日服曲表</button><button type="button" id="community" class="secondary">搜索 Majdata Net</button><a href="https://www.maiviewer.net/" target="_blank" rel="noopener noreferrer">MaiViewer</a></div>'+
    '<label>引用本地参考谱<input type="file" id="refFile" accept=".txt,.simai"></label>'+
    '<p id="catalog"></p><div id="matches"></div>')
  const box=$('matches')
  function refer(text,title){
    if(text.length>600000)throw Error('参考文件过大')
    const all=[...text.matchAll(/^&inote_(\d+)=([\s\S]*?)(?=^&|(?![\s\S]))/gm)].filter(m=>m[2].trim())
    if(!all.length)throw Error('未找到难度段')
    dialog('选取参考谱段','<label>难度槽<select id="refSlot"></select></label><label>选中希望引用的内容<textarea id="refExcerpt" rows="10" readonly></textarea></label><p>引用选中的 Simai 片段，最多 1,200 字符。未选中时引用开头。选用模型后，这部分内容将随下一条消息发送。</p>','引用选段',()=>{
      const t=$('refExcerpt'),body=t.value.slice(t.selectionStart,t.selectionEnd)||t.value
      reference=title+' · inote_'+$('refSlot').value+'\n'+body.slice(0,1200);chips()
    })
    $('refSlot').replaceChildren(...all.map(x=>new Option('inote_'+x[1],x[1])))
    $('refSlot').onchange=()=>$('refExcerpt').value=all[$('refSlot').selectedIndex][2].trim()
    $('refSlot').onchange()
  }
  $('refFile').onchange=async e=>{
    const f=e.target.files[0];if(!f)return
    try{if(f.size>600000)throw Error('参考文件过大');refer(await f.text(),f.name)}catch(ex){$('error').textContent=ex.message}
  }
  async function search(source='sega'){
    const id=++requestId,query=$('query').value
    $('catalog').textContent='正在查询…';$('error').textContent=''
    try{
      const r=await api('/api/references',{source,query})
      if(id!==requestId||!$('catalog'))return
      $('catalog').textContent=source==='majdata'?'社区自制谱 · 点击读取谱面文本，选择引用范围':'SEGA 日服 · '+r.count+' 条曲目信息。点击引用曲名、曲师与各难度等级，不含谱面正文。'
      box.replaceChildren()
      for(const item of r.results){
        const b=songButton(item)
        if(source==='majdata')b.onclick=async()=>{
          try{const f=await api('/api/references',{source,id:item.id});refer(f.text,item.title+' · '+item.uploader)}
          catch(ex){$('error').textContent=ex.message}
        }
        box.append(b)
      }
      if(!r.results.length)box.append(el('p','没有匹配结果。'))
    }catch(ex){$('error').textContent=ex.message;if($('catalog'))$('catalog').textContent='查询失败'}
  }
  $('lookup').onclick=()=>search()
  $('query').onkeydown=e=>{if(e.key==='Enter'&&!e.isComposing){e.preventDefault();search()}}
  $('refreshSongs').onclick=()=>search('refresh')
  $('community').onclick=()=>search('majdata')
  search();$('query').focus()
}
$('library').onclick=library
$('guide').onclick=()=>dialog('使用指南','<p>连接模型后直接对话，确认候选稿后才会应用。完整草稿可选全自动或逐阶段审核。已有内容将留在原工程。</p><p>空格播放，方向键逐帧。拖选波形选择小节，双击清空。点击拍位选择起止拍或 Combo。</p><p>对话默认不附带播放位置或选区。点击「引用位置」或「引用范围」可将它们单独或一起插入下一条消息。</p><p>B2:1 是第 2 小节第 1 拍。C1 是首个判定。可试用 /frame B2:1、/clip B1:1 8（8 拍）、/hands C1 C16、/stem drums B1:1 B3:1、/review 或 /learn 错位。</p>')
document.addEventListener('keydown',e=>{
  if(modal.open||!s||/^(INPUT|TEXTAREA|SELECT|BUTTON)$/.test(e.target.tagName))return
  if(e.key==='?')$('guide').click()
  if(e.code==='Space'){e.preventDefault();togglePlay()}
  if(e.key==='ArrowRight')$('next').click()
  if(e.key==='ArrowLeft')$('prev').click()
})
load().then(()=>{
  if($('bootIssue'))$('bootIssue').hidden=true
}).catch(e=>{
  console.error('AstraNotes startup',e)
  stop()
  document.body.classList.add('landing')
  native?.layout()
  const reason=pid?'工程打开失败，可重试或选择其他工程。':'无法读取工程列表，请检查本机工作台服务。'
  if(!$('bootIssue'))return toast(reason)
  $('bootMessage').textContent=reason
  $('bootIssue').classList.add('failed')
  $('bootHome').hidden=!initial.has('id')
})
