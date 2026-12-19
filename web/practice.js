// Playback and analysis are project-local. No tool here writes a score.
export function practice({$,desk,pid,dialog,modal,button,el,post,stop,locate,stamp,m,windowForTool,resolveRange,selection,quote}){
  const url=n=>n==='mix'?'/media/'+pid+'/track.mp3':'/api/desk/'+pid+'/stem/'+n
  let current=null
  modal.addEventListener('close',()=>{current?.pause();current=null})
  function header(){
    return '<div class="row calc"><label>起点 · 小节:拍 / Combo<input id="toolA"></label>'+
      '<label>终点 · 小节:拍 / Combo<input id="toolB"></label>'+
      '<button id="allSong" type="button" class="secondary">整曲</button></div>'
  }
  function controls(whole=false){
    const [a,b]=windowForTool(whole)
    $('toolA').value=a;$('toolB').value=b
    $('allSong').onclick=()=>{$('toolA').value='曲首';$('toolB').value='曲末'}
    return ()=>resolveRange($('toolA').value,$('toolB').value)
  }
  function resume(audio){
    audio.play().catch(e=>{
      if(audio===current&&e.name!=='AbortError')$('error').textContent=e.message
    })
  }
  function player(node,range,free=false){
    current=new Audio(url('mix'))
    const audio=current
    audio.preload='auto';audio.controls=true;node.append(audio)
    // The native stem transport is free to seek throughout the song. Only an
    // explicit audition or loop should impose the bounds shown in the form.
    const initial=range()
    let bounds=free?null:initial
    audio.currentTime=initial[0]
    const transport=el('div','','row')
    const play=button('从起点试听',()=>{try{
      bounds=range();$('error').textContent=''
      audio.currentTime=bounds[0];resume(audio)
    }catch(e){$('error').textContent=e.message}},'secondary','play')
    const repeat=el('input');repeat.type='checkbox'
    const label=el('label','循环范围');label.prepend(repeat)
    repeat.onchange=()=>{
      if(!repeat.checked)return
      try{
        bounds=range();$('error').textContent=''
        if(audio.currentTime<bounds[0]||audio.currentTime>=bounds[1])audio.currentTime=bounds[0]
      }catch(e){repeat.checked=false;$('error').textContent=e.message}
    }
    if(free){
      const clear=()=>{bounds=null;repeat.checked=false}
      for(const id of ['toolA','toolB'])$(id).oninput=clear
      $('allSong').addEventListener('click',clear)
      audio.onseeking=()=>{
        if(bounds&&(audio.currentTime<bounds[0]-.001||audio.currentTime>=bounds[1]))clear()
      }
    }
    function finish(){
      if(!bounds||audio!==current)return
      if(!repeat.checked)audio.pause()
      audio.currentTime=bounds[0]
      if(free&&!repeat.checked)bounds=null
      if(repeat.checked&&audio.paused)resume(audio)
    }
    audio.ontimeupdate=()=>{
      if(bounds&&!audio.paused&&!audio.seeking&&audio.currentTime>=bounds[1])finish()
    }
    audio.onended=finish
    transport.append(play,label,button('引用此刻',()=>{const t=audio.currentTime;modal.close();locate(t);quote(t)},'secondary','pin'))
    node.append(transport)
    return audio
  }
  $('sources').onclick=()=>{
    stop()
    dialog('分轨试听 · HDemucs',header()+'<p>播放器可自由拖动，默认播放至曲末。点击「从起点试听」按上方范围播放。</p><div class="row" id="channels"></div><div class="labAudio" id="listenBox"></div><p id="stemInfo"></p>')
    const range=controls(true),audio=player($('listenBox'),range,true)
    const names={mix:'原曲',vocals:'人声',drums:'鼓',bass:'贝斯',other:'其他伴奏'}
    let last='mix'
    for(const [key,title] of Object.entries(names)){
      const b=button(title,()=>{
        if(last===key)return
        const at=audio.currentTime,playing=!audio.paused
        audio.pause()
        audio.src=url(key);audio.load();audio.currentTime=at
        if(playing)resume(audio)
        $('channels').querySelector('.selected')?.classList.remove('selected');b.classList.add('selected')
        $('stemInfo').textContent='当前声轨 · '+title
        last=key
      },'secondary'+(key==='mix'?' selected':''))
      b.dataset.source=key;b.disabled=key!=='mix'&&!desk.stemReady
      $('channels').append(b)
    }
    if(!desk.stemReady){
      const info=$('stemInfo')
      const start=button('在本机分轨',async()=>{
        try{
          start.disabled=true;info.textContent='正在分离四个声部，首次处理可能需要几分钟…'
          const result=await post('stem',{})
          desk.stemReady=true
          if(!info.isConnected)return
          $('channels').querySelectorAll('button').forEach(b=>b.disabled=false)
          info.textContent=result.model+' · '+result.device+' · '+result.rate+' Hz'
          start.remove()
        }catch(e){info.textContent=e.message;start.disabled=false}
      },'primary')
      start.id='splitTrack'
      $('buttons').append(start)
      if(!desk.stemAvailable){info.textContent='尚未配置 HDemucs 模型或分轨环境。';start.disabled=true}
    }else $('stemInfo').textContent='分轨已就绪 · 切换声部保留播放位置'
  }
  $('motion').onclick=()=>{
    stop()
    dialog('双手模拟 · 只读','<div class="motionControls">'+header()+'<div class="row calc"><label>模拟方式<select id="handEngine"><option value="maiplay">MaiPlay · 整谱回放判定</option><option value="estimate">起手估算 · 指定手位</option></select></label><button id="simulate" type="button" class="primary">推演</button></div></div>'+
      '<div id="estimateOptions" class="row"><label>左手起点<input id="startL" value="7" maxlength="2"></label><label>右手起点<input id="startR" value="2" maxlength="2"></label><label>参考手速 · 半径/秒<input id="motionSpeed" type="number" value="12" min="0.1" max="200" step=".5"></label></div>'+
      '<p id="motionGuide"></p><div id="motionResults"></div>')
    const read=controls()
    const req=selection()
    const engine=$('handEngine')
    if(!desk.maiPlayAvailable){engine.options[0].disabled=true;engine.value='estimate'}
    engine.onchange=()=>{
      current?.pause()
      $('motionResults').replaceChildren()
      const estimate=engine.value==='estimate'
      $('estimateOptions').style.display=estimate?'':'none'
      $('motionGuide').textContent=(req.simai?'临时 Simai':req.candidate?'候选谱':'工程 v'+desk.revision)+' · '+
        (!desk.maiPlayAvailable?'未安装 MaiPlay。':'')+
        (estimate?'起手可填 1–8、A1、B2、C 等。掌面覆盖和共轨可能被高估。':'根据整谱前后文分手，选区保留跨入动作。求解结果仅供试打参考。')
    }
    engine.onchange()
    const start=$('simulate')
    start.onclick=async()=>{
      try{
        const [a,b]=read()
        const node=$('motionResults')
        current?.pause()
        start.disabled=engine.disabled=true;$('error').textContent=''
        node.textContent=engine.value==='maiplay'?'MaiPlay 正在求解整谱并逐音回放…':'正在解析和估算起手…'
        const options=engine.value==='estimate'?{left:$('startL').value.trim(),right:$('startR').value.trim(),speed:$('motionSpeed').valueAsNumber}:{}
        const sim=await post('hands',{...req,from:a,to:b,engine:engine.value,...options})
        if(!node.isConnected)return
        node.replaceChildren()
        const flags={busy:'双手占用',initial:'起手偏差',reach:'移手偏快',trace:'滑行偏快',gap:'分配缺口',miss:'Miss',good:'Good',great:'Great',perfect:'Perfect',collision:'双手碰撞',overspeed:'超速'}
        const rows=sim.rows
        const legend=el('div','','row motionLegend')
        legend.append(el('b',sim.backend))
        if(sim.fullChart){
          const f=sim.fullChart,g=sim.windowGrades,total=Object.values(g).reduce((x,y)=>x+y,0)
          node.append(el('p','整谱 · '+(f.isSolved?'已解':'未解')+'　DX '+f.dxScore+' / '+(3*f.notes)+'　缺口 '+f.gaps+'　碰撞 '+f.collisions+'　超速 '+f.speedLimitViolations+'　平面交叉 '+f.projectedCrossingCount))
          legend.append(el('span','选区 · '+(total?'Critical Perfect '+(g['Critical Perfect']||0)+' / '+total:'无动作')))
        }
        for(const [k,name] of [['L','左手'],['R','右手']])legend.append(el('b',name+' '+sim.occupiedSeconds[k].toFixed(3)+' s',k))
        const risks=Object.entries(sim.flags).map(([f,n])=>(flags[f]||f)+' '+n).join(' · ')
        legend.append(el('span',sim.count+' 条记录'),el('span',risks||'选区无风险提示',risks?'warn':''))
        node.append(legend)
        const main=el('div','','motionBody'),canvas=el('canvas')
        canvas.width=640;canvas.height=640
        const side=el('div','','motionSide')
        main.append(canvas,side);node.append(main)
        const label=el('b','','simClock'),seek=el('input');seek.type='range';seek.min=a;seek.max=b;seek.step=.001;seek.value=a
        side.append(label,seek)
        const status=el('p')
        side.append(status)
        const filter=el('input');filter.type='checkbox';filter.id='risksOnly'
        const toggler=el('label','只看风险');toggler.prepend(filter)
        const list=el('div','','motionList')
        side.append(toggler,list)
        const playback=el('div','','labAudio');node.append(playback)
        const audio=player(playback,()=>[a,b])
        function jump(t){audio.pause();audio.currentTime=Math.min(t,m.duration-.002);draw(t)}
        if(sim.windowPeaks){
          const bar=el('div','','row motionPeaks')
          for(const h of ['L','R']){
            const p=sim.windowPeaks[h]
            if(p.radiiPerSecond>0)bar.append(button((h==='L'?'左':'右')+'手峰值 '+p.radiiPerSecond+' 半径/秒 · '+stamp(p.start),()=>jump(p.start),h))
          }
          side.insertBefore(bar,status)
        }
        const ctx=canvas.getContext('2d')
        function locationAt(item,t){
          const q=item.route
          for(let i=1;i<q.length;i++){
            const [t0,x,y]=q[i-1],[t1,u,v]=q[i]
            if(t<=t1){const f=Math.max(0,(t-t0)/(t1-t0||1));return [x+(u-x)*f,y+(v-y)*f]}
          }
          return q.at(-1).slice(1)
        }
        const colors={L:'#8bdefc',R:'#c2fa83','?':'#ff987e'}
        function poseAt(q,t){
          if(!q.length)return null
          let i=0,j=q.length
          while(i+1<j){const k=(i+j)>>1;if(q[k][0]<=t)i=k;else j=k}
          const [t0,x,y,down]=q[i], [t1,u,v]=q[j]||q[i]
          const f=Math.max(0,Math.min(1,(t-t0)/(t1-t0||1)))
          return [x+(u-x)*f,y+(v-y)*f,down]
        }
        function dot(x,y,size,color,text){
          ctx.beginPath();ctx.arc(320+x*252,320+y*252,size,0,Math.PI*2);ctx.fillStyle=color;ctx.fill()
          ctx.fillStyle='#14191d';ctx.font='bold 23px system-ui';ctx.textAlign='center';ctx.textBaseline='middle';ctx.fillText(text,320+x*252,320+y*252)
        }
        const tracks={L:rows.filter(r=>r.hand==='L'),R:rows.filter(r=>r.hand==='R')}
        function draw(time){
          label.textContent=stamp(time);seek.value=time
          ctx.clearRect(0,0,640,640);ctx.strokeStyle='#344150';ctx.lineWidth=3
          for(const radius of [115,212,252]){ctx.beginPath();ctx.arc(320,320,radius,0,Math.PI*2);ctx.stroke()}
          for(let i=1;i<=8;i++){let ang=Math.PI*(i-.5)/4;dot(Math.sin(ang),-Math.cos(ang),22,'#647080',i)}
          const line=[]
          for(const h of ['L','R']){
            const track=tracks[h],last=track.findLastIndex(r=>r.start<=time)
            const active=track[last],next=track[last+1]
            const r=active&&time<=active.end?active:null
            const pose=sim.tracks&&poseAt(sim.tracks[h],time)
            line.push((h==='L'?'左 ':'右 ')+(r?r.kind+' '+r.pad:pose?.[2]?'接触':'空闲'))
            if(r&&r.route.length>2){
              ctx.beginPath();ctx.lineCap='round';ctx.lineWidth=9;ctx.strokeStyle=colors[h]+'88'
              for(const [_,x,y] of r.route)ctx.lineTo(320+x*252,320+y*252)
              ctx.stroke()
            }
            if(sim.tracks){
              if(pose)dot(pose[0],pose[1],pose[2]?31:24,colors[h]+(pose[2]?'ff':'aa'),h)
              continue
            }
            let pos=r?locationAt(r,time):active?locationAt(active,active.end):sim.origins[h]
            if(!r&&next){
              const f=Math.min(1,Math.max(0,(time-(active?.end??a))/(next.start-(active?.end??a)||1)))
              const dst=locationAt(next,next.start)
              pos=pos.map((x,i)=>x+(dst[i]-x)*f)
            }
            dot(...pos,r?31:24,colors[h]+(r?'ff':'aa'),h)
          }
          for(const r of rows)if(r.hand==='?'&&time>=r.start&&time<=Math.max(r.end,r.start+.05))dot(...locationAt(r,time),31,colors['?'],'!')
          status.textContent=line.join('　')
        }
        function renderList(){
          list.replaceChildren()
          for(const v of sim.motionAlerts||[]){
            const text=stamp(v.at)+'　'+(v.hand||'L/R')+'　'+flags[v.flag]
            list.append(button(text,()=>jump(v.at),'warn'))
          }
          for(const r of rows){
            if(filter.checked&&!r.flags.length)continue
            const grade=r.grade?'　'+r.grade:''
            const hand=r.hand==='·'?(r.coveredBy?'覆盖':'无独立动作'):r.hand
            const warnings=r.flags.filter(f=>!r.grade||f==='gap').map(f=>flags[f])
            const b=button(stamp(r.start)+'　'+hand+'　'+r.kind+' '+r.pad+grade+'　'+warnings.join(' · '),()=>jump(r.start),r.flags.length?'warn':r.hand)
            b.title=['L'+r.line+':'+r.col,stamp(r.start)+' – '+stamp(r.end),r.carried&&'跨入',r.continues&&'跨出',r.method,r.reason,r.gap].filter(Boolean).join(' · ')
            list.append(b)
          }
          if(!list.children.length)list.textContent='这个范围没有对应动作'
        }
        filter.onchange=renderList;renderList()
        const step=()=>{if(!node.isConnected||audio!==current||audio.paused)return
          if(audio.currentTime>=b){audio.pause();draw(b);return}
          draw(Math.max(a,audio.currentTime));requestAnimationFrame(step)}
        audio.onplaying=step
        audio.onseeked=()=>draw(Math.max(a,Math.min(b,audio.currentTime)))
        seek.oninput=()=>{audio.pause();audio.currentTime=+seek.value;draw(+seek.value)}
        draw(a)
      }catch(e){$('error').textContent=e.message;$('motionResults')?.replaceChildren()}
      finally{start.disabled=engine.disabled=false}
    }
  }
}
