import {practice} from './practice.js'
import {mount} from './direct.js'
import {mountLibrary} from './knowledge.js'
import {positions} from './positions.js'
import {$,clamp,waveform,time} from './render.js'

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
let pinned=null,reference='',simai='',first=0,slot='',rate=1,playing=false,busy=false,drag=null,requestId=0
let profile=null,vision=false,opts={},toastTimer
let modelRequest=0,lastEngine='local'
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
const limits=()=>range?[range.start,range.end]:[1,bars()]
const bar=t=>grid.bar(t)
const scopeText=r=>r?(r.name||r.refs.join('–')):'全曲'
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
async function api(url,body){
  const opt={}
  if(body){
    opt.method='POST';opt.headers={'X-NDUA':'1'}
    if(body instanceof FormData)opt.body=body
    else{opt.headers['Content-Type']='application/json';opt.body=JSON.stringify(body)}
  }
  const res=await fetch(url,opt),data=await res.json()
  if(!res.ok)throw Error(data.error||'请求失败')
  return data
}
const post=(action,body)=>api('/api/desk/'+pid+'/'+action,{revision:desk.revision,...body})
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
  $('notice').textContent=selected?'对话和谱面正文发往  '+(profile?.provider||setup.provider)+(vision?' · 视觉回传已开启':' · 对话不附音视频'):''
  for(const b of document.querySelectorAll('[data-action]'))b.disabled=busy||desk.disabled.includes(b.dataset.action)
  for(const key of ['models','homeLink','edit','export','send','engine','scope','paste','settings','pin','library'])$(key).disabled=busy
  $('knowledge').disabled=busy||desk.disabled.includes('knowledge')
  $('motion').disabled=busy||desk.disabled.includes('hands')
  $('sources').disabled=busy||desk.disabled.includes('stem')
  $('prewarm').disabled=busy||!desk.renderer||desk.disabled.includes('clip')||!s.simai||!!candidate
  $('makePreview').disabled=busy||!desk.renderer||desk.disabled.includes('clip')
  message.disabled=busy
  $('send').innerHTML=icon(busy?'disc':'send')
}
$('engine').onchange=()=>{
  if($('engine').value==='setup'){$('engine').value=lastEngine;$('models').click();return}
  lastEngine=$('engine').value;vision=false;rememberModel();configure()
}
function chips(){
  const area=$('attachments');area.replaceChildren()
  if(pinned!==null)area.append(button('@ '+stamp(pinned)+' ×',()=>{pinned=null;chips()}))
  if(reference)area.append(button('参考 · '+reference.slice(0,22)+' ×',()=>{reference='';chips()}))
  if(simai)area.append(button('Simai · '+simai.length+' 字 ×',()=>{simai='';chips()}))
  if(candidate)area.append(button('候选谱 ×',()=>{candidate=null;chips();resetRender()}))
  $('scopeName').textContent=scopeText(range)
}
function selectProject(id){
  if(busy)return toast('请等待当前请求完成')
  stop();location.href='/?id='+id
}
async function load(){
  setup=await api('/api/setup')
  $('openProject').disabled=!setup.projects.length
  pid=setup.projects.find(p=>p.id===initial.get('id'))?.id
  $('openProject').title=setup.projects.length?'':'本机暂无工程'
  if(!pid){
    if(initial.has('id'))toast('找不到此工程，请重新选择')
    return
  }
  desk=await api('/api/desk/'+pid);s=desk.state;m=desk.meta
  grid=positions(desk.positions,m.duration)
  document.body.classList.remove('landing')
  const saved=JSON.parse(sessionStorage.getItem('ndua.model.'+pid)||'{}')
  profile=saved.profile||null
  lastEngine=saved.engine==='llm'&&(profile||setup.ready)?'llm':'local'
  $('engine').value=lastEngine
  position=clamp(Number(initial.get('at')??s.first)||0,0,m.duration-.01)
  opts={beats:8}
  document.title=s.title+' · AstraNotes'
  $('title').textContent=s.title;$('version').textContent='v'+desk.revision
  $('number').textContent=setup.projects.length
  $('status').textContent=desk.renderer?'MiaCode':'未检测到 MiaCode'
  $('status').classList.toggle('missing',!desk.renderer)
  for(const p of setup.projects){
    const b=button('',()=>selectProject(p.id),'project'+(p.id===pid?' active':''))
    const img=el('img'),label=el('div')
    img.alt='';img.src=p.bga?'/media/'+p.id+'/bg.jpg':'/logo.svg'
    label.append(el('b',p.title),el('small',p.origin||p.difficulty||''))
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
  chips();configure();greet();desk.events.forEach(display)
  if(s.simai)resetRender();else original()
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
    windowForTool:()=>range?range.refs:[stamp(position),stamp(Math.min(m.duration,grid.seconds(grid.beat(position)+16)))],
    resolveRange:(a,b)=>{const r=grid.range(a,b);return [r.from,r.to]},
    selection:()=>({candidate,simai,first,slot}),quote:t=>{pinned=t;chips();message.focus()}})
  mount({$,api,post,el,button,dialog,modal,toast,stop,present,locate,stamp,setup,pid,desk,s,m,
    providerFields,rememberModel,selectProject,configure,feed,article,provider:()=>profile,
    refresh:(info)=>{
      const changed=desk.revision!==info.revision
      Object.assign(desk,info);s=desk.state
      grid=positions(desk.positions,m.duration)
      if(changed){range=null;candidate=null;pinned=null;chips()}
      $('source').textContent=desk.simai;$('version').textContent='v'+desk.revision
      const values=$('stats').querySelectorAll('b')
      values[0].textContent=s.difficulty.toUpperCase()+' '+s.level
      values[1].textContent=s.bpm+' BPM';values[2].textContent=grid.combos.length|| (s.simai?'—':0)
      if(desk.movie&&!playing)resetRender()
      configure();redraw()
    }})
  if(desk.events.length||desk.goal)feed.scrollTop=feed.scrollHeight
  const view=initial.get('library')
  if(['segments','guide'].includes(view)&&!$('knowledge').disabled){
    initial.delete('library')
    $('knowledge').click()
    document.querySelector('#kb [data-view="'+view+'"]')?.click()
  }
}
function redraw(){
  if(!s)return
  $('pinTime').textContent=stamp(position)
  $('clock').textContent=time(position,true)
  $('bar').textContent=stamp(position)+(grid.combos.length?' · C'+grid.combo(position)+' / '+grid.combos.length:' · '+bars()+' 小节')
  waveform(grid,m,position,range)
}
new ResizeObserver(redraw).observe($('track'))
let playbackId=0
function stop(){
  playing=false;playbackId++;video.pause();audio.pause();$('play').innerHTML=icon('play')
}
function movie(src,from,length){
  stop();shown=src?{url:src,start:from,duration:length,kind:'clip'}:null
  if(src){
    video.src=src;video.muted=false;video.playbackRate=rate
    video.onloadedmetadata=()=>{if(shown?.url===src&&!playing)video.currentTime=clamp(position-from,0,video.duration)}
  }else{video.removeAttribute('src');video.load()}
}
function panel(){
  const ready=shown&&position>=shown.start-.0001&&position<shown.start+shown.duration-.00001
  $('source').hidden=view!=='code'
  $('still').hidden=!(view==='render'&&ready&&shown.kind==='frame')
  video.hidden=!(view==='original'&&m.bga||view==='render'&&ready&&shown.kind==='clip')
  $('empty').hidden=view==='code'||!video.hidden||!$('still').hidden
  $('makePreview').hidden=view==='original'||!desk.renderer||!s.simai&&!candidate&&!simai
  $('emptyMessage').textContent=view==='original'?'此工程只有音频':!desk.renderer?'请先配置 MiaCode':!s.simai&&!candidate&&!simai?'可先播放素材，或在左侧启动任务':'当前时间尚无谱面渲染'
  $('sourceName').textContent=view==='code'?'Simai · 当前保存版':view==='original'?'原始素材 · 音频时钟':shown&&ready?('MiaCode · '+(shown.label||'当前谱面')+' · 30 fps'):'未渲染'
  $('restore').hidden=!(view==='render'&&shown?.label)
  for(const [k,v] of [['renderMode','render'],['bgMode','original'],['codeMode','code']])$(k).classList.toggle('on',view===v)
}
function resetRender(){
  view='render';movie(candidate?null:desk.movie,0,m.duration);panel()
}
function original(){
  view='original';movie(m.bga?'/media/'+pid+'/pv.mp4':null,0,m.duration);video.muted=true;audio.currentTime=position;panel()
}
function locate(t){
  stop();position=clamp(t,0,m.duration-.001)
  if(view==='original'){audio.currentTime=position;if(m.bga&&video.readyState)video.currentTime=Math.min(position,video.duration)}
  if(view==='render'){
    if(shown?.label&&(position<shown.start||position>=shown.start+shown.duration))resetRender()
    if(shown?.kind==='clip'&&video.readyState)video.currentTime=Math.max(0,position-shown.start)
  }
  redraw();panel()
}
function present(result,label){
  stop()
  view='render';position=result.start
  if(result.kind==='clip')movie(result.url,result.start,result.duration)
  else{movie(null);$('still').src=result.url}
  shown={...result,label};redraw();panel()
}
async function togglePlay(){
  if(playing){stop();return}
  if(view==='code')resetRender()
  feed.querySelectorAll('video').forEach(o=>o.pause())
  if(view==='render'&&video.hidden){
    if(desk.movie&&!candidate){resetRender()}
    else return send('clip')
  }
  const raw=view==='original',master=raw?audio:video
  if(raw){
    if(position>=m.duration-.04)position=0
    audio.currentTime=position;audio.playbackRate=rate
    if(m.bga&&video.readyState){video.currentTime=Math.min(video.duration,position);video.play().catch(()=>{})}
  }else{
    if(position>=shown.start+shown.duration-.04)position=shown.start
    video.currentTime=Math.max(0,position-shown.start)
  }
  const n=++playbackId
  playing=true;$('play').innerHTML=icon('pause')
  try{master.playbackRate=rate;await master.play()}catch{stop();return toast('无法播放，检查媒体文件或使用 Edge / Chrome')}
  function update(){
    if(!playing||playbackId!==n)return
    position=clamp(master.currentTime+(raw?0:shown.start),0,m.duration-.001)
    if(raw&&m.bga&&video.readyState&&!video.seeking&&position<video.duration&&Math.abs(position-video.currentTime)>.1)video.currentTime=position
    redraw()
    if(master.ended||master.paused)stop()
    else requestAnimationFrame(update)
  }
  update()
}
$('play').onclick=togglePlay
$('prev').onclick=()=>locate(position-1/30)
$('next').onclick=()=>locate(position+1/30)
$('speed').onchange=e=>{rate=Number(e.target.value);audio.playbackRate=rate;video.playbackRate=rate}
$('full').onclick=()=>document.fullscreenElement?document.exitFullscreen():$('stage').requestFullscreen()
$('renderMode').onclick=$('restore').onclick=()=>{candidate=null;chips();resetRender()}
$('bgMode').onclick=original
$('codeMode').onclick=()=>{stop();view='code';panel()}
$('makePreview').onclick=()=>send('clip')
$('prewarm').onclick=async()=>{
  if(busy)return
  stop();busy=true;configure()
  const b=$('prewarm');b.textContent='渲染中…'
  try{
    const r=await post('prewarm',{at:position})
    if(r.start===0&&r.duration>=m.duration-.02){desk.movie=r.url;resetRender()}
    else{const t=position;present(r,'预渲染');locate(t)}
    toast('已备好 '+stamp(r.start)+' 至 '+stamp(r.start+r.duration)+' 的 MiaCode 预览')
  }catch(ex){toast(ex.message)}
  finally{busy=false;b.textContent='预渲染';configure()}
}
$('pin').onclick=()=>{stop();pinned=position;chips();message.focus()}
const waveTime=e=>clamp(e.offsetX/$('wave').clientWidth,0,1)*m.duration
$('wave').onpointerdown=e=>{if(e.button===0){drag=waveTime(e);$('wave').setPointerCapture(e.pointerId)}}
$('wave').onpointerup=e=>{
  if(drag===null)return
  const t=waveTime(e)
  if(Math.abs(t-drag)>5*m.duration/$('wave').clientWidth){
    range=selectBars(bar(Math.min(t,drag)),bar(Math.max(t,drag)))
    chips();locate(range.from)
  }else locate(t)
  drag=null
}
$('wave').ondblclick=()=>{range=null;chips();redraw()}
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
function greet(){
  if(desk.goal||desk.events.length)return
  const menu=el('div','','suggest')
  const items=[['spark','创作完整草稿',()=>$('create').click()],
    ['code','编辑 Simai',()=>$('edit').click()],['movie',m.bga?'查看原始素材':'试听原曲',original]]
  for(const [ico,title,fn] of items){
    const b=button(title,fn,'',ico);b.insertAdjacentHTML('beforeend',icon('arrow'));menu.append(b)
  }
  feed.append(menu)
}
function userEntry(prompt,t,extra,positionLabel){
  feed.querySelector('.suggest')?.remove()
  const d=el('div','','user')
  d.append(el('small',extra+' · '+(positionLabel||stamp(t))),el('div',prompt,'bubble'));feed.append(d)
  return d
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
  const scope=e.selection?[e.selection.start,e.selection.end].join('–'):e.start&&e.end?'第 '+e.start+'–'+e.end+' 小节':'全曲'
  const u=userEntry(e.prompt||titles[e.action]||'工具调用',e.at,'v'+e.revision+' · '+scope,e.position)
  if(e.reference)u.append(el('small','引用 · '+e.reference.slice(0,72)))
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
      node.controls=true;node.preload='metadata';node.playsInline=true
      node.onplay=()=>{stop();feed.querySelectorAll('video').forEach(o=>{if(o!==node)o.pause()})}
    }else{node.alt='MiaCode '+stamp(r.start);node.onclick=show}
    const row=el('div','','row'),link=el('a','下载')
    link.href=r.url;link.download=r.file
    row.append(el('small','MiaCode · '+r.frames+' 帧 · v'+e.revision),button('在右侧查看',show),link)
    if(r.kind==='clip')row.append(button('引用此刻',()=>{
      node.pause();pinned=r.start+node.currentTime;chips();message.focus()
    }))
    box.append(node,row);a.append(box)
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
    else if(e.decision)row.append(el('small',e.decision==='applied'?'已应用':'已放弃'))
    else{
      const drafting=['running','review','paused'].includes(desk.goal?.status)
      if(e.revision===desk.revision){
        row.append(button('预览候选谱',()=>{
          if(busy)return
          candidate=e.proposal;simai='';pinned=null;chips();locate(e.selection?grid.resolve(e.selection.start):e.at);send('clip')
        },'secondary'))
        if(!drafting)row.append(button('应用改稿',()=>decide(e.proposal,true),'primary'))
      }else row.append(el('small','原谱已更新，可保留这份候选稿'))
      row.append(button('另存为独立工程',()=>decide(e.proposal,false,true)),button('放弃',()=>decide(e.proposal,false)))
    }
    a.append(row)
  }
  for(const issue of (e.issues||[]).slice(0,6)){
    a.append(button('第 '+(Math.floor(issue.t/16)+1)+' 小节 · '+issue.text,()=>locate(grid.seconds(issue.t/4)),'warning'))
  }
  if(e.trace.length||e.muri||e.snippet){
    const details=el('details')
    details.append(el('summary','执行记录 · '+e.trace.length+' 步'))
    for(const t of e.trace)details.append(el('p',t.tool+'　'+t.detail))
    if(e.muri)details.append(el('pre',e.muri.log))
    if(e.snippet)details.append(el('pre',e.snippet))
    a.append(details)
  }
}
async function send(action='auto'){
  if(busy||!s)return
  let prompt=message.value.trim(),at=pinned??position
  if(!prompt&&action==='auto'&&!simai)return
  if(simai&&action==='auto')action=/片段|视频|\/clip/.test(prompt)?'clip':'frame'
  const [start,end]=limits()
  if(candidate&&action==='rewrite')return toast('请先应用候选稿或切回原谱')
  if(!prompt)prompt=titles[action]+(simai?' · 临时 Simai':'')
  if(desk.disabled.includes(action))return toast('请先在记忆与工具中启用该功能')
  if(simai&&action!=='clip'&&action!=='frame'&&action!=='auto')return toast('临时 Simai 仅供取帧和渲染，请先移除后再操作工程')
  stop();busy=true;configure()
  const pending=userEntry(prompt,at,'v'+desk.revision+' · '+scopeText(range))
  const doing=article('执行中')
  doing.append(el('p',action==='frame'||action==='clip'?'调用 MiaCode，核对帧数与音轨…':'正在处理当前工程…','pending'))
  feed.scrollTop=feed.scrollHeight
  try{
    const event=await post('turn',{...opts,selection:range?.refs,...providerFields(),engine:$('engine').value,vision,action,prompt,at,start,end,reference,simai,first,slot:simai?slot:'',candidate})
    pending.remove();doing.remove()
    desk.events.push(event);display(event)
    if(!event.error){
      message.value='';pinned=null;reference='';simai='';chips()
      if(event.media)present(event.media,(event.candidate?'候选稿':event.media.source==='snippet'?'Simai 片段':'v'+event.revision)+' · '+event.media.difficulty)
    }
    feed.scrollTop=feed.scrollHeight
  }catch(ex){pending.remove();doing.remove();toast(ex.message)}
  finally{busy=false;configure()}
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
    label.append(el('b',p.title),el('small',[p.difficulty,p.level,p.origin,new Date(p.modified*1000).toLocaleString('zh-CN')].filter(Boolean).join(' · ')))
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
function scope(){
  stop()
  dialog('定位与引用','<label>定位方式<select id="scopeMode"><option value="bars">小节</option><option value="beat">小节 : 拍</option><option value="combo">Combo</option></select></label>'+
    '<div class="row"><label>起点<input id="a" required></label><label>终点<input id="b" required></label><button type="button" id="all">全曲</button></div>'+
    '<p id="scopeTips"></p><div id="scopePreview"></div><label>渲染长度（拍）<input id="beats" type="number" min=".125" step="any" required></label>'+
    '<p>每拍为一个四分音符，随谱面变速。视频最长 15 秒。当前采用 '+desk.positions.source+'。</p>',
    '选中并定位',()=>{
      const r=read()
      range=r;opts.beats=Number($('beats').value)
      chips();locate(r.from)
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
      a.value=selected?stamp(range.from):position<s.first?'曲首':stamp(position)
      b.value=selected?stamp(range.to):stamp(Math.min(m.duration,grid.seconds(grid.beat(position)+4)))
    }else [a.value,b.value]=range?limits():[bar(position),bar(position)]
    $('scopeTips').textContent=combo?'共 '+total+' 个判定，含首尾。同押逐个计，长按计起点，星头与各轨尾分计。同刻按正文排序，试听保留同拍音符。':beat?'例如 B2:1 到 B3:2.5，包含起点，不含终点。也可填写曲首、曲末。':'共 '+bars()+' 小节，起止小节均包含。'+(!total?' 有效谱面写入后可使用 Combo。':'')
    preview()
  }
  a.oninput=b.oninput=preview
  $('all').onclick=()=>{range=null;chips();redraw();modal.close()}
  $('buttons').prepend(button('只跳转',()=>{try{const start=mode.value==='combo'?'C'+a.value:mode.value==='bars'?'B'+a.value+':1':a.value;locate(grid.resolve(start));modal.close()}catch(e){$('error').textContent=e.message}},'secondary'))
  mode.value=range?.refs[0][0]==='C'?'combo':range&&!range.name?'beat':'bars'
  mode.onchange()
}
$('scope').onclick=$('bar').onclick=scope
$('paste').onclick=()=>{
  dialog('预览 Simai 片段','<label>粘贴谱面正文或完整 maidata.txt<textarea id="raw" rows="7" placeholder="(128){4}1,2,3,4,5-1[4:1],,,,E" required maxlength="90000"></textarea></label><label>临时难度槽<select id="simaiSlot"><option value="">使用工程难度</option><option value="1">Easy</option><option value="2">Basic</option><option value="3">Advanced</option><option value="4">Expert</option><option value="5">Master</option><option value="6">Re:Master</option><option value="7">Original</option></select></label><label>正文首拍（歌曲秒数）<input id="anchor" type="number" min="0" step="any" required></label><p>仅用于临时渲染，沿用工程音视频。完整文件使用自身的 first 和上方选中的难度。添加后点击取帧或渲染片段。</p>','附在消息中',()=>{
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
  const nonce=++modelRequest
  dialog('选择模型接入方式',
    '<label>连接方式<select id="connection"><option value="codex">本地 Coding Agent · Codex</option><option value="custom">API · 自定义端点与密钥</option><option value="env">API · 本机环境变量</option></select></label>'+
    '<p id="provider"></p><div id="custom"><label>Base URL<input id="base" type="url" placeholder="https://…/v1"></label><label>模型 ID<input id="name" maxlength="128" placeholder="模型名称"></label><label>API Key<input id="secret" type="password" autocomplete="off" placeholder="仅保存在服务进程内存中"></label></div>'+
    '<div id="codexBox"><div class="row"><label>本机可用模型<select id="codexChoice" disabled></select></label><button type="button" class="secondary" id="detect">重新检测</button></div><p id="codexStatus"></p></div>'+
    '<label><input type="checkbox" id="vision">允许模型查看 MiaCode 渲染帧</label>'+
    '<p>项目对话会发送消息、谱面正文、记忆和引用。开启对话视觉后会发送截图。整曲任务另行确认音频、BGA 和回放画面的发送范围。</p>'+
    '<p id="connectionInfo"></p>','保存并选用',async()=>{
      const mode=$('connection').value,old=profile
      let next=null
      if(mode==='codex'){
        const model=$('codexChoice').value
        if(!model||$('codexChoice').disabled)throw Error('请先确认 Codex 已登录且可以选择模型')
        next={kind:'codex',model,provider:'Codex · ChatGPT',audio:$('codexChoice').selectedOptions[0].dataset.audio==='true'}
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
      if(modelRequest!==nonce||!modal.open)return
      if(!result.models.length)throw Error('本机没有可选的 Codex 模型')
      choice.replaceChildren(...result.models.map(item=>{
        const opt=new Option(item.label,item.id);opt.dataset.vision=String(item.vision);opt.dataset.audio=String(item.audio);return opt
      }))
      const want=profile?.kind==='codex'?profile.model:result.preferred
      if(result.models.some(item=>item.id===want))choice.value=want
      choice.disabled=false
      $('codexStatus').textContent='ChatGPT 已登录 · '+result.models.length+' 个可用模型'
    }catch(e){
      if(modelRequest!==nonce||!modal.open)return
      choice.replaceChildren(new Option('连接不可用',''))
      $('codexStatus').textContent=e.message
    }finally{
      if(modelRequest===nonce&&modal.open){detect.disabled=false;updateVision()}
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
$('guide').onclick=()=>dialog('使用指南','<p>连接模型后直接对话，确认候选稿后才会应用。完整草稿可选全自动或逐阶段审核。已有内容将留在原工程。</p><p>空格播放，方向键逐帧。拖选波形选择小节，双击清空。点击拍位选择起止拍或 Combo。</p><p>B2:1 是第 2 小节第 1 拍。C1 是首个判定。可试用 /frame B2:1、/clip B1:1 8（8 拍）、/hands C1 C16、/stem drums B1:1 B3:1、/review 或 /learn 错位。</p>')
document.addEventListener('keydown',e=>{
  if(modal.open||!s||/^(INPUT|TEXTAREA|SELECT|BUTTON)$/.test(e.target.tagName))return
  if(e.key==='?')$('guide').click()
  if(e.code==='Space'){e.preventDefault();togglePlay()}
  if(e.key==='ArrowRight')$('next').click()
  if(e.key==='ArrowLeft')$('prev').click()
})
load().catch(e=>toast(e.message))
