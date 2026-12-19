'use strict';
const $=id=>document.getElementById(id), rate=32000, copy=x=>JSON.parse(JSON.stringify(x));
const pid=new URLSearchParams(location.search).get('id');
const base='/api/desk/'+encodeURIComponent(pid)+'/onsets';
let chans={},mediaKeys=[],provider={},proposal=null,dirty=false,failed=false,editNo=0,timer=null,pending=null,asking=false;
const names={mix:'原混',target:'目标轨',four:'原四轨',auto:'按标注',vocals:'人声',drums:'鼓组',bass:'贝斯',other:'其他乐器',silent:'纯点'};
async function api(url,body){
 const response=await fetch(url,body?{method:'POST',headers:{'X-NDUA':'1','Content-Type':'application/json'},body:JSON.stringify(body)}:{});
 const result=await response.json();
 if(!response.ok)throw Error(result.error||'请求失败');
 return result
}
function warning(text=''){
 $('warning').hidden=!text;$('warning').textContent=text
}
function setStatus(text,error=false){
 $('status').textContent=text;$('status').classList.toggle('error',error)
}
function storeWork(){
 editNo++;dirty=true;clearTimeout(timer);
 setStatus('待保存');
 if(!failed)timer=setTimeout(()=>flush().catch(()=>{}),450)
}
async function flush(){
 clearTimeout(timer);
 if(pending){await pending;return flush()}
 if(!dirty)return;
 if(failed)throw Error('保存失败，请重试或导出备份');
 const stamp=editNo;
 setStatus('正在保存…');
 pending=api(base,{work:mine.work,revision:d.revision,chartRevision:d.chartRevision}).then(result=>{
   d.revision=result.revision;dirty=stamp!==editNo;
   if(!dirty)setStatus('已存入工程 · v'+d.revision);
 }).catch(e=>{failed=true;setStatus('未保存',true);warning(e.message);throw e}).finally(()=>{pending=null});
 await pending;
 if(dirty)await flush()
}
$('store').onclick=async()=>{
 try{failed=false;warning();await flush();if(!dirty)msg('当前采音参考已保存')}catch(e){warning(e.message)}
}
$('reload').onclick=()=>{if((dirty||proposal||asking)&&!confirm('重新载入将放弃本页未保存修改及模型候选。继续吗？'))return;dirty=false;proposal=null;asking=false;location.reload()};
window.addEventListener('beforeunload',e=>{if(dirty||proposal||asking){e.preventDefault();e.returnValue=''}});
document.addEventListener('visibilitychange',()=>{if(document.hidden&&dirty&&!failed)flush().catch(()=>{})});

let d,mine,mode=0,channel='mix',sel=null,tail=false,focusBar=1,page=1,hover=null,drag=null;
const cache=new Map(),waiters=new Map();
let ctx=null,playing=false,position=0,clip=null,epoch=0,seek0=0,t0=0,speed=1,loop=false;
let sources=[],clickGain=null,active=null,ready=false,toastTimer=null;
const stamp=t=>Math.floor(t/60)+':'+(t%60).toFixed(2).padStart(5,'0');
const f7=t=>Math.round(t*1e7)/1e7;
const orig=n=>d.bars[n-1],lastBar=()=>d.bars.at(-1);
const start=n=>n<=d.bars.length?orig(n).start:lastBar().start+lastBar().sec;
const limit=()=>Math.min(d.duration,start(d.bars.length+1));
function barAt(t){
 let a=1,b=d.bars.length;
 while(a<b){let mid=Math.ceil((a+b)/2);if(start(mid)<=t+.000001)a=mid;else b=mid-1}
 return a
}
const beat=t=>{const n=barAt(t);return +(1+(t-start(n))*orig(n).beats/orig(n).sec).toFixed(5)};
const state=()=>mode===0?mine.work:mode===1?mine.base:proposal.work;
const gridSize=(n,div)=>div*orig(n).beats/4;
const points=()=>state().points, point=()=>points().find(p=>p.id===sel);
const barPts=(n,list=points())=>list.filter(p=>barAt(p.t)===n);
const track=(n,s=state())=>({...orig(n),...s.marks[n]});
const ordered=s=>s.points.sort((a,b)=>a.t-b.t);
const btn=(txt,cb,cls='')=>{const b=document.createElement('button');b.textContent=txt;b.className=cls;b.onclick=cb;return b};
function msg(t){clearTimeout(toastTimer);$('msg').textContent=t;$('msg').hidden=false;toastTimer=setTimeout(()=>$('msg').hidden=true,3200)}
function asBase(data){
 const pts=data.bars.flatMap(r=>r.times.map((t,i)=>({id:'a'+r.n+'-'+i,t})));
 return {points:pts,marks:{}}
}
function valid(s){
 if(!s||!Array.isArray(s.points)||s.points.length>20000||!s.marks||typeof s.marks!=='object')throw Error('标注结构错误');
 let last=-1;const ids=new Set();
 for(const p of s.points){
  if(!p||typeof p.id!=='string'||!/^([ap]\d+-\d+|u[\w-]+)$/.test(p.id)||ids.has(p.id)||!Number.isFinite(p.t)||p.t<d.first-.000001||p.t>=limit()||p.t-last<.0001)throw Error('点位重复或超出范围');
  if(p.end!=null&&(!Number.isFinite(p.end)||p.end<=p.t||p.end>limit()+.00001))throw Error('长音尾点无效');
  ids.add(p.id);last=p.t;
 }
 for(const [k,m] of Object.entries(s.marks)){
  if(!/^[1-9]\d*$/.test(k)||+k>d.bars.length||!m||Object.keys(m).some(v=>!['note','name','stem'].includes(v))||m.stem&&!Object.hasOwn(names,m.stem)||Object.values(m).some(v=>typeof v!=='string'||v.length>3000))throw Error('标注轨道或小节错误');
 }
 return s;
}
function changes(){
 const a=new Map(mine.base.points.map(p=>[p.id,p])),b=new Map(mine.work.points.map(p=>[p.id,p])),list=[],bars=new Set();
 for(const id of new Set([...a.keys(),...b.keys()])){
  const x=a.get(id),y=b.get(id);
  if(x&&y&&x.t===y.t&&x.end===y.end)continue;
  if(x)bars.add(barAt(x.t));if(y)bars.add(barAt(y.t));
  list.push({op:!x?'add':!y?'remove':x.t!==y.t?'move':'duration',id,before:x?details(x,mine.base):null,after:y?details(y,mine.work):null});
 }
 for(const [k,m] of Object.entries(mine.work.marks)){
  bars.add(+k);list.push({op:'bar',bar:+k,stem:track(+k,mine.work).stem,name:track(+k,mine.work).name,note:m.note||''});
 }
 return {list,bars:[...bars].sort((a,b)=>a-b)};
}
function details(p,s){
 const n=barAt(p.t),r=track(n,s);
 return {...p,bar:n,beat:beat(p.t),stem:r.stem,name:r.name,...(p.end?{endBar:barAt(p.end),endBeat:beat(p.end)}:{})}
}

function edit(fn,keepAudio=true){
 if(asking||proposal){msg('请先处理模型建议');return false}
 if(mode!==0){msg('切回工程参考后可编辑');return false}
 const next=copy(mine.work);
 try{fn(next);ordered(next);valid(next)}catch(e){msg(e.message);return false}
 if(JSON.stringify(next)===JSON.stringify(mine.work))return false;
 mine.undo.push(mine.work);if(mine.undo.length>120)mine.undo.shift();
 mine.work=next;mine.redo=[];after(keepAudio);return true;
}
function after(sound=true){
 if(!point()){sel=null;tail=false}
 storeWork();render();
 if(sound)replay();
}
function undo(redo=false){
 if(mode||proposal||asking)return;
 const [from,to]=redo?[mine.redo,mine.undo]:[mine.undo,mine.redo];
 if(!from.length)return;
 to.push(mine.work);mine.work=from.pop();tail=false;after()
}
function annotate(k,v){
 const n=focusBar;
 edit(s=>{
  const m=s.marks[n]||{};
  if(!v||v===orig(n)[k])delete m[k];else m[k]=v;
  if(k==='stem'){
   if(v===orig(n).stem)delete m.name;
   else m.name=chans[v]
  }
  if(Object.keys(m).length)s.marks[n]=m;else delete s.marks[n];
 },k==='stem')
}
function remove(id){if(id)edit(s=>s.points=s.points.filter(x=>x.id!==id))}
function update(id,t){
 const old=mine.work.points.find(p=>p.id===id);if(!old)return;
 const end=old.end?f7(old.end+t-old.t):null;
 if(edit(s=>{const x=s.points.find(r=>r.id===id);x.t=t;if(end)x.end=end})){
  focusBar=barAt(t);view();render()
 }
}
function restore(){
 if(mode)return;
 const n=focusBar,base=mine.base.points.filter(p=>barAt(p.t)===n),ids=new Set(base.map(p=>p.id));
 for(const p of barPts(n))ids.add(p.id);
 edit(s=>{s.points=s.points.filter(p=>!ids.has(p.id)).concat(copy(mine.base.points.filter(p=>ids.has(p.id))));delete s.marks[n]})
}
function saveFile(blob,name){
 const a=document.createElement('a');a.href=URL.createObjectURL(blob);a.download=name;document.body.append(a);a.click();a.remove();setTimeout(()=>URL.revokeObjectURL(a.href),10000)
}
function exportData(){
 const sub=changes();
 const out={schema:'nuda-hearing/v1',song:pid,title:d.title,run:d.source,bpm:d.bpm,first:d.first,revision:d.revision,grid:d.bars.map(b=>[b.start,b.sec,b.beats]),
   savedAt:new Date().toISOString(),base:mine.base.points.map(p=>details(p,mine.base)),baseTracks:d.bars.map(({n,name,stem})=>({bar:n,name,stem})),
   annotations:mine.work,corrected:mine.work.points.map(p=>details(p,mine.work)),changes:sub.list,editedBars:sub.bars};
 saveFile(new Blob([JSON.stringify(out,null,2)],{type:'application/json'}),d.id+'-我的采音标注.json')
}
async function loadFile(file){
 if(!file)return;
 try{
  if(file.size>6000000)throw Error('文件过大');
  const doc=JSON.parse(await file.text());
  if(doc.schema!=='nuda-hearing/v1'||(doc.song!==pid&&doc.title!==d.title)||Math.abs(doc.bpm-d.bpm)>.0001||Math.abs(doc.first-d.first)>.001||!Number.isFinite(doc.first)||!Number.isFinite(doc.bpm))throw Error('请选择同曲同拍线的标注');
  if(doc.grid&&JSON.stringify(doc.grid)!==JSON.stringify(d.bars.map(b=>[b.start,b.sec,b.beats])))throw Error('小节网格不同');
  if(!doc.grid&&d.bars.some(b=>b.beats!==4||Math.abs(b.bpm-d.bpm)>.001))throw Error('旧版标注只支持固定速度的 4/4 曲目');
  const next=valid(doc.annotations);selectMode(0);
  if(edit(s=>Object.assign(s,next)))msg('标注已载入，可撤销')
 }catch(e){msg('导入失败 · '+e.message)}finally{$('open').value=''}
}
function csv(){
 const q=s=>{let a=String(s??'');if(/^[=+@-]/.test(a))a="'"+a;return '"'+a.replaceAll('"','""')+'"'};
 const rows=[['小节','拍位','秒','尾点秒','音色','分轨','备注','标识']];
 for(const r of d.bars){
  const b=track(r.n,mine.work),ps=barPts(r.n,mine.work.points);
  for(const p of ps.length?ps:[null])rows.push([r.n,p?beat(p.t):'',p?.t,p?.end,b.name,b.stem,b.note,p?.id])
 }
 saveFile(new Blob(['\ufeff'+rows.map(r=>r.map(q).join(',')).join('\r\n')],{type:'text/csv'}),d.id+'-修改后采音.csv');
}
function ac(){if(!ctx)ctx=new AudioContext({sampleRate:rate});return ctx}
async function fetchPcm(id,name){
 const key=id+'/'+name;
 if(cache.has(key))return cache.get(key);
 if(!waiters.has(key)){
  const task=fetch(base+'/audio/'+name).then(r=>{if(!r.ok)throw Error('音轨不可用');return r.arrayBuffer()})
   .then(b=>ac().decodeAudioData(b)).then(buf=>{cache.set(key,buf);return buf}).finally(()=>waiters.delete(key));
  waiters.set(key,task)
 }
 return waiters.get(key)
}
function audible(n){const stem=track(n).stem;return mediaKeys.includes(stem)?stem:'mix'}
async function music(){
 const id=d.id,sel=channel;
 if(sel==='silent')return null;
 if(sel!=='auto')return fetchPcm(id,sel);
 const stems=d.bars.map(r=>audible(r.n)),n=Math.floor(d.duration*rate);
 const buf=ac().createBuffer(1,n,rate),dst=buf.getChannelData(0);
 await Promise.all([...new Set(stems)].map(s=>fetchPcm(id,s)));
 stems.forEach((s,i)=>{
  const a=i?Math.min(n,Math.round(start(i+1)*rate)):0,b=i===stems.length-1?n:Math.min(n,Math.round(start(i+2)*rate));
  let data=cache.get(id+'/'+s).getChannelData(0);
  dst.set(data.subarray(a,b),a);
  if(i&&s!==stems[i-1])for(let h=0;h<48;h++){dst[a+h]*=h/48;dst[a-h-1]*=h/48}
 });
 return buf
}
function makeTicks(){
 const b=ac().createBuffer(1,Math.ceil(d.duration*rate),rate),x=b.getChannelData(0);
 for(const p of points()){
  const t=Math.round(p.t*rate);
  for(let j=0;j<rate*.039&&t+j<x.length;j++){
   const s=j/rate;x[t+j]+=.57*Math.min(1,s/.0007)*Math.exp(-s/.0075)*(.73*Math.cos(7791*s)+.27*Math.cos(11875*s))
  }
 }
 return b
}
function now(){
 if(!playing)return position;
 const t=seek0+Math.max(0,ctx.currentTime-t0)*speed;
 if(clip&&loop&&t>=clip.b)return clip.a+(t-clip.a)%(clip.b-clip.a);
 return Math.min(clip?.b??d.duration,t)
}
function stopNodes(){
 for(const s of sources){s.onended=null;try{s.stop()}catch{}s.disconnect()}
 sources=[]
}
function pause(){
 position=now();playing=false;epoch++;stopNodes();$('play').textContent='▶ 播放';if(!ready)prepareAudio()
}
function attach(buffer,gain){
 if(!buffer)return null;
 const s=ctx.createBufferSource(),g=ctx.createGain();s.buffer=buffer;g.gain.value=gain;s.playbackRate.value=speed;
 s.connect(g).connect(ctx.destination);sources.push(s);return g
}
function startAudio(){
 if(!ready)return;
 if(position>=d.duration-.006)position=0;
 if(clip&&(position>=clip.b-.006||position<clip.a-.001))position=clip.a;
 const a=position,b=clip?.b??d.duration;
 stopNodes();seek0=a;speed=Number($('speed').value);
 attach(active,.78);clickGain=attach(makeTicks(),Number($('gain').value)/100);
 t0=ctx.currentTime+.012;playing=true;
 const repeat=loop&&!!clip;
 for(const s of sources){
  if(repeat){s.loop=true;s.loopStart=clip.a;s.loopEnd=clip.b;s.start(t0,a)}
  else s.start(t0,a,b-a);
 }
 if(!repeat)sources.at(-1).onended=()=>{
  playing=false;position=clip?clip.a:0;clip=null;$('play').textContent='▶ 播放';
  if(!tail&&!['INPUT','SELECT','TEXTAREA'].includes(document.activeElement.tagName)){focusBar=barAt(position);view();render()}else paint()
 };
 $('play').textContent='Ⅱ 暂停'
}
async function prepareAudio(run=false){
 const token=++epoch;position=now();playing=false;stopNodes();ready=false;active=null;$('ready').textContent='载入中';
 try{
  const data=await music();
  if(token!==epoch)return;
  active=data;ready=true;$('ready').textContent='就绪';$('play').textContent='▶ 播放';
  if(run)startAudio();paint()
 }catch(e){if(token===epoch){$('ready').textContent='音频未载入';msg(e.message)}}
}
function replay(){
 const resume=playing;position=now();playing=false;stopNodes();
 if(channel==='auto'||!ready)prepareAudio(resume);else if(resume)startAudio()
}
function play(){
 if(playing){pause();return}
 ac().resume();if(ready)startAudio();else prepareAudio(true)
}
function seek(t,run=false,slice=null,follow=true){
 playing=false;stopNodes();position=Math.max(0,Math.min(d.duration,t));clip=slice;
 if(follow){focusBar=barAt(position);view();render()}
 $('play').textContent='▶ 播放';if(run)play();else if(!ready)prepareAudio()
}
function audition(n,count){
 const a=start(n),b=Math.min(limit(),start(n+count));seek(a,true,{a,b})
}
function exportWav(){
 if(!ready){msg('请等待音频载入');return}
 const x=makeTicks().getChannelData(0),y=active?.getChannelData(0),z=active&&active.numberOfChannels>1?active.getChannelData(1):y;
 const bytes=new ArrayBuffer(44+2*x.length),v=new DataView(bytes);
 const str=(pos,t)=>[...t].forEach((c,k)=>v.setUint8(pos+k,c.charCodeAt(0)));
 str(0,'RIFF');v.setUint32(4,bytes.byteLength-8,true);str(8,'WAVEfmt ');v.setUint32(16,16,true);v.setUint16(20,1,true);v.setUint16(22,1,true);
 v.setUint32(24,rate,true);v.setUint32(28,rate*2,true);v.setUint16(32,2,true);v.setUint16(34,16,true);str(36,'data');v.setUint32(40,x.length*2,true);
 const g=Number($('gain').value)/100;
 for(let k=0;k<x.length;k++){const f=x[k]*g+((y?.[k]||0)+(z?.[k]||0))*.39;v.setInt16(44+k*2,Math.round(32767*Math.max(-1,Math.min(1,f))),true)}
 saveFile(new Blob([bytes],{type:'audio/wav'}),d.id+'-'+['参考','初始','建议'][mode]+'-'+chans[channel]+'.wav')
}
function view(){
 if(focusBar<page||focusBar>page+3)page=1+Math.floor((focusBar-1)/4)*4
}
function ctx2(c){
 const ratio=Math.min(2,devicePixelRatio||1),w=c.clientWidth,h=c.clientHeight;
 if(c.width!==Math.round(w*ratio)||c.height!==Math.round(h*ratio)){c.width=Math.round(w*ratio);c.height=Math.round(h*ratio)}
 const g=c.getContext('2d');g.setTransform(ratio,0,0,ratio,0,0);g.clearRect(0,0,w,h);return [g,w,h]
}
function drawMap(t){
 const [g,w,h]=ctx2($('map')),len=d.bars.length,step=w/len;
 const counts=Array(len).fill(0);for(const p of points())counts[barAt(p.t)-1]++;
 const max=Math.max(1,...counts);
 g.fillStyle='#4c4368';g.fillRect(step*(page-1),0,step*Math.min(len-page+1,4),h);
 for(let i=0;i<len;i++){
  let top=9+(1-counts[i]/max)*(h-13);
  g.fillStyle=mode===0&&edited.has(i+1)?'#ffab6a':focusBar===i+1?'#e5d8ff':counts[i]?'#77dfce':'#5a5871';
  g.fillRect(step*i,top,Math.max(1,step-2),h-top);
 }
 const i=barAt(t),x=Math.min(w-2,Math.max(0,(i-1+(t-start(i))/orig(i).sec)*step));g.fillStyle='#fff';g.fillRect(x,0,2,h)
}
const spectra=new Map();
function specFor(n){
 if(channel==='silent')return null;
 const file=base+'/spectrum/'+(channel==='auto'?audible(n):channel)+'/'+n;
 if(!spectra.has(file)){
  if(spectra.size>=32)spectra.delete(spectra.keys().next().value);
  const img=new Image();spectra.set(file,img);
  img.onload=()=>{if(!playing)paint()};img.src=file
 }
 const img=spectra.get(file);
 return img.complete&&img.naturalWidth>0?img:null
}
function drawLane(c,n,t){
 const seconds=orig(n).sec,beats=orig(n).beats;
 const [g,w,h]=ctx2(c),a=start(n),b=start(n+1),pos=v=>(v-a)/seconds*w,div=gridSize(n,+$('grid').value||16),y=18;
 const spec=specFor(n),boundary=spec?y+(h-y)*.38:h,center=(boundary+y)/2;
 g.fillStyle='#1b1a2a';g.fillRect(0,y,w,h-y-1);
 for(let i=0;i<beats;i++){
  const x=i*w/beats;g.fillStyle='#b6b3cf';g.font='12px Consolas,monospace';g.fillText(i+1,x+3,13);
  if(i%2===1){g.fillStyle='#232137';g.fillRect(x,y,w/beats,h-y-1)}
 }
 const arr=active?.getChannelData(0);
 if(arr){
  g.fillStyle='#837caf';const factor=rate*seconds/w;
  for(let x=0;x<w;x++){
   const lo=Math.floor(a*rate+x*factor),hi=Math.ceil(lo+factor);let mx=0;
   for(let j=lo;j<hi;j+=2)mx=Math.max(mx,Math.abs(arr[j]||0));
   const peak=Math.min((boundary-y)*.48,(boundary-y)*mx*.69);
   g.fillRect(x,center-peak,1,Math.max(1,peak*2))
  }
 }
 if(spec)g.drawImage(spec,0,boundary,w,h-boundary);
 for(let i=0;i<div;i++){
  const q=i%(div/beats)===0;g.fillStyle=q?'#bab3eb88':'#918abb55';g.fillRect(Math.round(i*w/div),y,q?1.4:.8,h-y)
 }
 if((mode===0&&edited.has(n))||mode===2){
  for(const p of barPts(n,mode===2?mine.work.points:mine.base.points)){
   if(!state().points.some(o=>o.id===p.id&&o.t===p.t)){
    const x=Math.max(2,pos(p.t));g.fillStyle='#ffa58d';for(let j=y+2;j<h-4;j+=8)g.fillRect(x-1,j,2,4)
   }
  }
 }
 for(const p of points()){
  if(p.end&&p.end>a&&p.t<b){
   const x=pos(p.t),z=pos(p.end);g.fillStyle='#ef9a4155';g.fillRect(x,center-7,z-x,14);g.fillStyle='#b96b22';g.fillRect(z-1,center-10,2,20)
  }
  if(p.t<a-.000001||p.t>=b-.000001)continue;
  const x=Math.max(3,Math.min(w-3,pos(p.t))),hot=sel===p.id,changed=mode!==1&&!(mode===2?mine.work:mine.base).points.some(o=>o.id===p.id&&o.t===p.t&&o.end===p.end);
  g.fillStyle=hot?'#fae495':changed?'#ffb344':'#75e8cd';
  g.fillRect(x-(hot?2.5:1.6),y+2,hot?5:3.2,boundary-y-4);
  if(spec){g.save();g.fillStyle=hot?'#fff':changed?'#ffba66':'#3ce5cd';g.fillRect(x-1,boundary,2,h-boundary);g.restore()}
  g.beginPath();g.arc(x,y+6,hot?6:4.5,0,Math.PI*2);g.fill();
  if(hot){g.fillStyle='#191628';g.beginPath();g.arc(x,y+6,2.4,0,Math.PI*2);g.fill()}
 }
 if(hover&&hover.n===n&&!mode){g.fillStyle='#c77722';g.fillRect(pos(hover.t),y,1,h-y)}
 if(t>=a&&t<b){const x=pos(t);g.fillStyle=spec?'#ffed9c':'#a53670';g.fillRect(x-1,0,2,h);g.beginPath();g.moveTo(x-5,0);g.lineTo(x+5,0);g.lineTo(x,6);g.fill()}
}
function paint(){
 if(!d)return;
 const t=now();$('clock').textContent=stamp(t)+' / '+stamp(d.duration);
 $('level').textContent=(+orig(barAt(t)).bpm.toFixed(3))+' BPM　M'+barAt(t);
 drawMap(t);
 for(const c of $('lanes').querySelectorAll('canvas'))drawLane(c,+c.dataset.n,t)
}
function snap(c,e){
 const box=c.getBoundingClientRect(),n=+c.dataset.n,div=e.altKey?0:gridSize(n,+$('grid').value);
 let f=Math.max(0,Math.min(.99999,(e.clientX-box.left)/box.width));
 let t=div?start(n)+Math.min(Math.ceil(div)-1,Math.round(f*div))*orig(n).sec/div:Math.max(start(n),Math.min(start(n+1)-.0005,Math.round((start(n)+f*orig(n).sec)*1000)/1000));
 return {n,t:f7(t)}
}
function closest(c,e){
 const n=+c.dataset.n,r=c.getBoundingClientRect(),x=e.clientX-r.left;
 const dist=p=>Math.abs(x-(p.t-start(n))/orig(n).sec*r.width);
 const p=barPts(n).sort((a,b)=>dist(a)-dist(b))[0];
 if(p&&dist(p)<(e.pointerType==='touch'?12:7))return p;
}
function under(c,e){
 const hit=document.elementFromPoint(e.clientX,e.clientY);
 return hit?.matches('#lanes canvas')?hit:c
}
function editLane(c){
 c.onpointerdown=e=>{
  if(e.button!==0)return;
  e.preventDefault();
  const sp=snap(c,e),p=closest(c,e);
  if(mode){seek(sp.t,playing);return}
  if(tail&&sel){
   if(edit(s=>{const x=s.points.find(p=>p.id===sel);if(sp.t<=x.t)throw Error('请点选音头之后的位置');x.end=sp.t})){
    tail=false;render()
   }
   return
  }
  if(proposal||asking)return;
  if(playing)pause();
  drag={id:p?.id,x:e.clientX,y:e.clientY,n:sp.n};c.setPointerCapture(e.pointerId);
 };
 c.onpointermove=e=>{if(mode)return;hover=snap(under(c,e),e);$('tip').textContent='第 '+hover.n+' 小节　'+beat(hover.t)+' 拍　·　'+hover.t.toFixed(3)+' s　'+(tail?'单击指定尾点':drag?.id?'松开移动点位':'单击加点，拖动改拍，右键删除');paint()};
 c.onpointerup=e=>{
  if(!drag||e.button!==0)return;
  const v=drag;drag=null;
  const sp=snap(under(c,e),e);hover=null;focusBar=sp.n;clip=null;
  if(v.id){
   sel=v.id;
   if(Math.hypot(v.x-e.clientX,v.y-e.clientY)>3)update(sel,sp.t);
   if(point())focusBar=barAt(point().t);
  }else{
   const existing=points().find(x=>Math.abs(x.t-sp.t)<.0001);
   if(existing)sel=existing.id;
   else{
    const id='u'+Date.now().toString(36)+'-'+(++uid);if(edit(s=>s.points.push({id,t:sp.t})))sel=id
   }
  }
  if(point())position=point().t;
  render();
 };
 c.onpointercancel=()=>{drag=null;hover=null;paint()};
 c.onpointerleave=()=>{if(!drag){hover=null;hint();paint()}};
 c.oncontextmenu=e=>{e.preventDefault();if(mode)return;const p=closest(c,e);if(p){focusBar=barAt(p.t);remove(p.id)}};
}
let uid=0,edited=new Set();
function hint(){
 $('tip').textContent=tail?'选择长音结束位置，可先翻页。按 Esc 取消。':mode?'当前版本只读。点击波形定位，切回「工程参考」可修改。':'点击波形加点，拖动改拍，右键删除。选中后可微调或标记长音。'
}
function viewRows(){
 const list=[];
 for(let i=page;i<Math.min(page+4,d.bars.length+1);i++){
  const n=i,src=track(n),count=barPts(n).length;
  const r=document.createElement('div');r.className='lane'+(n===focusBar?' active':'')+(edited.has(n)?' edited':'');
  const label=btn('',()=>{if(!tail)sel=null;audition(n,1)});
  const num=document.createElement('b');num.textContent=String(n).padStart(2,'0');
  const note=document.createElement('em');note.textContent=edited.has(n)?'已改':src.kind==='insert'?'接奏':!count?'空':'';
  const name=document.createElement('span');name.textContent=src.name;label.append(num,note,name);
  const c=document.createElement('canvas');c.dataset.n=n;c.setAttribute('aria-label','第 '+n+' 小节，'+src.name+'，'+count+' 个点');editLane(c);
  const total=document.createElement('div');total.className='total';total.textContent=count;
  r.append(label,c,total);list.push(r)
 }
 $('lanes').replaceChildren(...list)
}
function toBar(n,run=playing){
 n=Math.max(1,Math.min(d.bars.length,Math.round(n)||1));
 if(!tail)sel=null;
 seek(start(n),run)
}
function jumpList(arr){
 if(arr.length)toBar(arr.find(n=>n>focusBar)??arr[0]);
 else msg('当前没有符合条件的小节')
}
function render(){
 const sub=changes();edited=new Set(!mode?sub.bars:[]);
 const n=focusBar,r=track(n),p=point();

 if(document.activeElement!==$('jump'))$('jump').value=n;
 $('jump').max=d.bars.length;
 $('tap').disabled=mode!==0||!!proposal||asking;
 $('back').disabled=n<=1;$('next').disabled=n>=d.bars.length;
 $('prev4').disabled=page<=1;$('next4').disabled=page+4>d.bars.length;
 $('undo').disabled=mode!==0||!!proposal||asking||!mine.undo.length;$('redo').disabled=mode!==0||!!proposal||asking||!mine.redo.length;
 $('reset').disabled=mode!==0||!!proposal||asking||!edited.has(n);
 $('barTitle').textContent='第 '+n+' 小节';
 $('op').textContent=edited.has(n)?'已修改':r.kind==='insert'?'临时接奏':'';
 $('kind').textContent=({carry:'跨小节延音',main:'主声部',rest:'休止或余响',insert:'补入其他声部'})[r.kind]||'';
 $('pointTimes').textContent='第 '+n+' 小节拍位　'+(barPts(n).map(p=>beat(p.t)).join('  ·  ')||'无新起音');
 $('time').textContent=p?'M'+barAt(p.t)+' · 第 '+beat(p.t)+' 拍 · '+p.t.toFixed(3)+'s'+(p.end?' → M'+barAt(p.end)+' · '+beat(p.end)+'拍':''):'点选波形上的采音点';
 for(const id of ['del','minus','plus','tail','clearTail'])$(id).disabled=!!mode||!!proposal||asking||!p||(id==='clearTail'&&!p?.end);
 $('tail').textContent=tail?'取消标记':'标记长音';
 const anchor=d.anchors?.find(([b])=>b===n);
 $('reason').textContent=(mode!==2&&anchor?'人工锚点 · 第 '+anchor[1]+' 拍。':'')+(!mode&&mine.work.marks[n]?.stem?'本小节已手动指定采音轨。':r.reason||'');
 for(const id of ['name','stem','note']){
  $(id).disabled=!!mode||asking||!!proposal;
  if(document.activeElement!==$(id))$(id).value=r[id]||'';
 }
 $('edits').textContent='已改 '+sub.bars.length+' 小节';
 $('nextEdit').disabled=!sub.bars.length;
 $('mininav').replaceChildren(...sub.bars.map(n=>btn('M'+n,()=>{selectMode(0);toBar(n)},'mini')));
 const empty=d.bars.filter(r=>!barPts(r.n).length).map(r=>r.n);
 $('empty').textContent='空小节 '+empty.length+' ›';$('empty').onclick=()=>jumpList(empty);
 $('holes').replaceChildren(...d.bars.filter(r=>empty.includes(r.n)||track(r.n).kind==='insert').map(r=>btn((empty.includes(r.n)?'空 ':'接 ')+r.n,()=>toBar(r.n),'mini')));
 const candidates=[['工程参考',mine.work],['初始点',mine.base]];
 if(proposal)candidates.push(['模型建议',proposal.work]);
 $('mode').replaceChildren(...candidates.map(([s,e],i)=>btn(s+' '+e.points.length,()=>selectMode(i),mode===i?'on':'')));
 showCost();
 $('source').replaceChildren(...Object.entries(chans).map(([k,s])=>btn(s,()=>{channel=k;render();prepareAudio(playing)},k===channel?'on mini':'mini')));
 viewRows();hint();paint();
}
function selectMode(i){
 mode=i;sel=null;tail=false;render();replay()
}

$('play').onclick=play;
$('one').onclick=()=>audition(focusBar,1);$('four').onclick=()=>audition(focusBar,4);
$('loop').onclick=()=>{loop=!loop;$('loop').classList.toggle('on',loop);$('loop').setAttribute('aria-pressed',loop);if(!clip&&loop){const n=focusBar;clip={a:start(n),b:Math.min(start(n+1),limit())}}if(playing)replay()};
$('gain').oninput=()=>{if(clickGain)clickGain.gain.value=+$('gain').value/100};
$('speed').onchange=()=>{if(playing)replay()};
$('grid').onchange=paint;
$('jump').onchange=e=>toBar(+e.target.value);
$('jump').onkeydown=e=>{if(e.key==='Enter')e.target.blur()};
$('jump').onblur=()=>$('jump').value=focusBar;
$('prev4').onclick=()=>toBar(Math.max(1,page-4));
$('next4').onclick=()=>toBar(page+4);
$('back').onclick=()=>toBar(focusBar-1);$('next').onclick=()=>toBar(focusBar+1);
$('undo').onclick=()=>undo(false);$('redo').onclick=()=>undo(true);
$('reset').onclick=restore;
$('nextEdit').onclick=()=>{selectMode(0);jumpList(changes().bars)};
$('tail').onclick=()=>{tail=!tail;render()};
$('clearTail').onclick=()=>{tail=false;edit(s=>delete s.points.find(p=>p.id===sel).end)};
$('del').onclick=()=>remove(sel);
for(const [id,delta] of [['minus',-.01],['plus',.01]])$(id).onclick=()=>{if(point())update(sel,f7(point().t+delta))};
for(const id of ['name','note','stem'])$(id).onchange=e=>annotate(id,e.target.value.trim());
$('save').onclick=exportData;$('wav').onclick=exportWav;$('csv').onclick=csv;
$('open').onchange=async e=>{await loadFile(e.target.files[0])};
$('map').onclick=e=>{const box=$('map').getBoundingClientRect();toBar(1+Math.floor((e.clientX-box.left)/box.width*d.bars.length))};
function tap(){
 if(mode||!playing){msg('请在「工程参考」播放时打点');return}
 const t=now(),n=barAt(t),step=gridSize(n,+$('grid').value);
 const when=f7(step?start(n)+Math.round((t-start(n))/orig(n).sec*step)*orig(n).sec/step:Math.round(t*1000)/1000);
 if(t<d.first-.03||when>=limit()||when<d.first)return;
 if(points().some(p=>Math.abs(p.t-when)<.001)){msg('此刻已有采音点');return}
 const id='u'+Date.now().toString(36)+'-'+(++uid);
 if(edit(s=>s.points.push({id,t:when}),false)){
  // Avoid restarting the transport while tapping a phrase.
  sel=id;focusBar=barAt(when);view();render();
 }
}
$('tap').onclick=tap;
window.onkeydown=e=>{
 if(!mine)return;
 if(['INPUT','SELECT','TEXTAREA'].includes(document.activeElement.tagName))return;
 if(e.code==='KeyT'&&!e.ctrlKey&&!e.metaKey){e.preventDefault();if(!e.repeat)tap()}
 else if(e.code==='Space'){e.preventDefault();play()}
 else if(e.key==='Escape'){sel=null;tail=false;render()}
 else if((e.ctrlKey||e.metaKey)&&e.code==='KeyZ'){e.preventDefault();undo(e.shiftKey)}
 else if((e.key==='Delete'||e.key==='Backspace')&&sel&&!mode){e.preventDefault();remove(sel)}
 else if(e.key==='ArrowLeft'||e.key==='ArrowRight'){e.preventDefault();toBar(focusBar+(e.key==='ArrowLeft'?-1:1))}
};
function frame(){
 if(playing){
  const t=now(),n=barAt(t);
  if(n!==focusBar&&!tail&&!['INPUT','SELECT','TEXTAREA'].includes(document.activeElement.tagName)){
   focusBar=n;view();sel=null;render()
  }else paint()
 }
 requestAnimationFrame(frame)
}
window.onresize=paint;
function setRange(a,b){
 $('lo').value=a;$('hi').value=Math.min(b,d.bars.length);showCost()
}
function batches(){
 const a=+$('lo').value,b=+$('hi').value;
 if(!Number.isInteger(a)||!Number.isInteger(b)||a<1||b<a||b>d.bars.length)return [];
 const parts=[];
 for(let n=a;n<=b;){
  let j=n;
  while(j<b&&j-n<15&&start(j+2)-start(n)<=85)j++;
  parts.push([n,j]);n=j+1
 }
 return parts
}
function showCost(){
 if(!d)return;
 const count=batches().length;
 $('cost').textContent=!d.canAsk?'工程禁用了模型改写。':!provider.available?'请在制谱工程中选好模型，重新打开采音工作台。':
  !count?'请填写有效小节范围。':'将发送'+(channel==='silent'?'按标注':names[channel])+'的波形、频谱和当前标记'+($('withAudio').checked?'及音频':'')+'，共 '+count+' 次模型调用，可能计费。';
 $('suggest').disabled=!d.canAsk||!provider.available||!count||asking||!!proposal;
}
async function checkProgress(){
 if(dirty||asking||proposal||!d.waiting)return;
 try{
  const data=await api(base);
  if(data.revision&&!dirty&&!asking&&!proposal){location.reload();return}
  if(!data.waiting){warning('任务已结束，可手动标注或请模型复听。');return}
 }catch(e){warning(e.message)}
 setTimeout(checkProgress,5000)
}
function configure(setup){
 let pref;
 try{pref=JSON.parse(sessionStorage.getItem('ndua.model.'+pid)||'{}').profile}catch{}
 const via=pref?.kind==='codex';
 provider={available:Boolean(pref||setup.ready),fields:via?{connection:'codex',codexModel:pref.model}:{connection:'api',profile:pref?.id}};
 $('provider').textContent=provider.available?(pref?.model||setup.model):'未连接';
 if(pref?.audio===false||pref?.model==='claude-fable-5-2-official'){
  $('withAudio').disabled=true;$('withAudio').checked=false
 }
}
function discard(){
 proposal=null;$('suggestion').hidden=true;selectMode(0);showCost()
}
async function propose(){
 if(asking||proposal)return;
 const parts=batches(),instruction=$('ask').value.trim()||'按当前声部复听，补齐真实起音、切分和弱起，清除虚音。';
 if(!parts.length)return;
 const from=parts[0][0],to=parts.at(-1)[1],input=channel==='silent'?'auto':channel;
 const audio=$('withAudio').checked;
 if(parts.length>1&&!confirm('将连续请求 '+parts.length+' 次模型，发送所选范围素材并消耗额度。继续吗？'))return;
 if(playing)pause();
 asking=true;render();warning();
 try{
  await flush();
  const version=d.revision;
  let work=copy(mine.work);const summaries=[];
  for(const [i,[a,b]] of parts.entries()){
    $('suggest').textContent='复听 '+(i+1)+' / '+parts.length;
    const r=await api(base+'/suggest',{...provider.fields,revision:version,chartRevision:d.chartRevision,from:a,to:b,channel:input,instruction,audio});
    if(r.revision!==version)throw Error('参考已改变，请重新复听');
    const inRange=p=>barAt(p.t)>=a&&barAt(p.t)<=b;
    work.points=work.points.filter(p=>!inRange(p)).concat(r.work.points.filter(inRange));
    summaries.push(r.summary)
  }
  ordered(work);valid(work);
  const times=state=>new Set(state.points.map(p=>p.t)),x=times(work),y=times(mine.work);
  const add=[...x].filter(v=>!y.has(v)),remove=[...y].filter(v=>!x.has(v));
  if(!add.length&&!remove.length){msg('模型没有更改采音点');warning(summaries.join(' / '));return}
  proposal={work,version};$('summary').textContent='M'+from+'–'+to+'　新增 '+add.length+'，移除 '+remove.length+'。'+summaries.join(' / ');
  $('suggestion').hidden=false;focusBar=barAt(Math.min(...add,...remove));view();selectMode(2);seek(start(focusBar))
 }catch(e){warning(e.message)}
 finally{asking=false;$('suggest').textContent='生成建议';render()}
}
$('suggest').onclick=propose;
$('discard').onclick=discard;
$('accept').onclick=async()=>{
 if(!proposal)return;
 try{
  const current=await api(base);
  if(!proposal)return;
  if(current.revision!==proposal.version){warning('工程已有更新，请重新载入后再生成建议。');return}
 }catch(e){warning(e.message);return}
 const next=proposal.work;discard();if(!edit(s=>Object.assign(s,copy(next))))return;
 try{await flush();msg('已采纳，可撤销')}catch(e){warning(e.message)}
}
$('usePage').onclick=()=>setRange(page,page+3);
$('all').onclick=()=>setRange(1,d.bars.length);
for(const k of ['lo','hi','withAudio'])$(k).oninput=showCost;
async function boot(){
 try{
  const [doc,setup]=await Promise.all([api(base),api('/api/setup')]);d=doc;
  if(!d.bars.length)throw Error('工程还没有可用的音频网格');
  $('workspace').hidden=false;
  $('title').textContent=d.title;$('studio').href='/?id='+encodeURIComponent(pid);
  $('gridLabel').textContent=d.bars.length+' 小节 · '+(d.source==='manual'?'工程拍线':'沿用模型选轨和拍线');
  configure(setup);
  mediaKeys=Object.keys(names).filter(k=>d.channels.includes(k));
  chans=Object.fromEntries([...mediaKeys,'auto','silent'].map(k=>[k,names[k]]));
  $('stem').replaceChildren(...mediaKeys.map(k=>new Option(chans[k],k)));
  mine={base:asBase(d),work:valid(d.work),undo:[],redo:[]};
  channel=Object.values(mine.work.marks).some(v=>v.stem)?'auto':mediaKeys.includes('target')?'target':'mix';
  position=Math.min(limit(),Math.max(0,Number(new URLSearchParams(location.search).get('at'))||0));
  focusBar=barAt(position);view();setRange(page,page+3);
  $('lo').max=$('hi').max=d.bars.length;
  setStatus(d.revision?'工程参考 · v'+d.revision:'可手动打点或让模型采音');
  render();prepareAudio();frame()
  if(d.waiting){
   warning('当前制谱任务还没有完成采音。标记完成后会自动载入。')
   setTimeout(checkProgress,5000)
  }
 }catch(e){warning(e.message);setStatus('载入失败',true)}
}
boot();
