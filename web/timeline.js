// MiaCode's native parser supplies the song clock, modifiers and sampled curves.
// Keep one index per loaded score. Seeking is a lookup, including into long holds.
const TAU=Math.PI*2, white='#fff9ff',ink='#190f30',aqua='#52e3ff',gold='#ffda55',orange='#ff8156'
const unit=x=>Math.max(0,Math.min(1,x))
export const lanes=Array.from({length:8},(_,i)=>{
  const a=(i+.5)*TAU/8
  return [Math.sin(a),-Math.cos(a)]
})
function circle(c,x,y,r,color,width=0){
  c.beginPath();c.arc(x,y,r,0,TAU)
  if(width){c.lineWidth=width;c.strokeStyle=color;c.stroke()}
  else{c.fillStyle=color;c.fill()}
}
function line(c,x,y,u,v,color,width){
  c.beginPath();c.moveTo(x,y);c.lineTo(u,v)
  c.lineWidth=width;c.strokeStyle=color;c.stroke()
}
function star(c,x,y,size,color,angle){
  c.save();c.translate(x,y);c.rotate(angle)
  c.beginPath()
  for(let i=0;i<10;i++){
    const a=i*TAU/10,r=i%2?size*.56:size
    c.lineTo(r*Math.sin(a),-r*Math.cos(a))
  }
  c.closePath()
  c.fillStyle=color;c.fill();c.lineWidth=3;c.strokeStyle=white;c.stroke()
  circle(c,0,0,size*.27,ink)
  c.restore()
}
export function field(c){
  const glow=c.createRadialGradient(0,0,15,0,0,287)
  glow.addColorStop(0,'#30264b');glow.addColorStop(1,'#100f1e')
  c.fillStyle=glow;c.fillRect(-280,-280,560,560)
  for(const r of [46,135,210])circle(c,0,0,r,'#a998f01b',1)
  for(const [x,y] of lanes){
    line(c,46*x,46*y,240*x,240*y,'#b9abfa25',1.5)
    const a=Math.atan2(y,x)
    c.beginPath();c.arc(0,0,257,a-.365,a+.365)
    c.strokeStyle='#76659b52';c.lineWidth=9;c.stroke()
    line(c,253*x,253*y,262*x,262*y,'#b5a6e6',3)
  }
  circle(c,0,0,240,'#dfd8ffaf',2.4)
  for(const [x,y] of lanes){
    circle(c,240*x,240*y,6,'#29263f')
    circle(c,240*x,240*y,6,'#e4d9ff',2)
  }
}
function sample(path,f){
  const k=unit(f)*(path.length-1),i=Math.min(path.length-2,Math.floor(k))
  const [x,y]=path[i],[u,v]=path[i+1]
  return [x+(u-x)*(k-i),y+(v-y)*(k-i),Math.atan2(v-y,u-x)]
}
function slide(c,n,t,paths){
  const color=n.trackBreak?orange:n.trackEach?gold:aqua
  const stars=[]
  c.save()
  c.globalAlpha=unit((t-n.appear)*5)*unit((n.end+.08-t)*12.5)
  for(const [key,start,duration] of n.segments){
    const f=(t-start)/Math.max(.001,duration)
    if(f>1)continue
    for(const path of paths[key]){
      if(path.length<2)continue
      const [x,y,a]=sample(path,f)
      c.beginPath();c.moveTo(x,y)
      for(let i=Math.floor(unit(f)*(path.length-1))+1;i<path.length;i++)c.lineTo(...path[i])
      c.lineWidth=15;c.strokeStyle=color+'42';c.stroke()
      for(let k=1;k>=Math.max(0,f);k-=1/path.count){
        const [u,v,r]=sample(path,k)
        c.save();c.translate(u,v);c.rotate(r);c.beginPath()
        c.moveTo(-5,-7);c.lineTo(1,0);c.lineTo(-5,7)
        c.strokeStyle=color;c.lineWidth=4;c.stroke();c.restore()
      }
      if(f>=0)stars.push([x,y,a])
    }
  }
  for(const [x,y,a] of stars)star(c,x,y,19,color,a+t*5)
  c.restore()
}
function touch(c,n,t,p,color){
  const [x,y]=n.point
  c.save();c.translate(x,y)
  const held=n.end>n.t
  for(let i=0;i<4;i++){
    c.rotate(TAU/4)
    const d=7+32*(1-p)
    c.beginPath();c.moveTo(0,d);c.lineTo(10,d+12);c.lineTo(-10,d+12);c.closePath()
    c.fillStyle=held?[aqua,gold,'#fd8bd5','#80edaa'][i]:color;c.fill()
    c.strokeStyle=white;c.lineWidth=1.7;c.stroke()
  }
  circle(c,0,0,4,white)
  if(held&&t>=n.t){
    c.beginPath();c.arc(0,0,24,-TAU/4,TAU*(unit((t-n.t)/(n.end-n.t))-.25))
    c.lineWidth=4;c.strokeStyle=white;c.stroke()
  }
  c.restore()
}
function head(c,n,t){
  const until=n.segments?n.t:n.end
  if(n.headless||t>until+.14)return
  const p=unit((t-n.appear)/(n.t-n.appear))
  const color=n.brk?orange:n.each?gold:n.star||n.point?aqua:'#ff74b0'
  const [dx,dy]=lanes[n.lane-1]||[0,0],r=48+p*192,x=dx*r,y=dy*r
  c.save()
  c.globalAlpha=unit(p*6)*unit((until+.14-t)/.14)
  if(n.point)touch(c,n,t,p,color)
  else{
    const size=14+3*p
    if(n.ex)circle(c,x,y,size+6,'#fdc0ff',4)
    if(n.type==='hold'){
      const tail=48+unit(1-(until-t)/(n.t-n.appear))*192
      for(const [w,k] of [[34,white],[29,color],[16,ink]])line(c,x,y,dx*tail,dy*tail,k,w)
    }
    if(n.star){
      if(n.double)star(c,x,y,21,color,t*4+Math.PI)
      star(c,x,y,21,color,t*4)
    }else{
      circle(c,x,y,size,white);circle(c,x,y,size-2,color)
      circle(c,x,y,10,white);circle(c,x,y,8,n.ex?color:ink)
    }
  }
  if(t>=n.t){
    const [u,v]=n.point||[x,y]
    const f=unit((t-until)/.14)
    circle(c,u,v,20+f*(n.firework?42:15),white,3)
    circle(c,u,v,26+f*15,color,2)
  }
  c.restore()
}

function hitSounds(names){
  const buffers=new Map(),active=new Set()
  let ctx,decoder,events=[],cursor=0,until=-1
  function stop(){
    for(const src of active)src.stop()
    active.clear();until=-1
  }
  function unlock(){
    if(!names.length||!window.AudioContext)return
    ctx??=new AudioContext()
    if(ctx.state==='suspended')ctx.resume().catch(()=>{})
  }
  function load(notes){
    stop()
    const hits=new Map()
    const add=(t,name)=>hits.set(t.toFixed(5)+name,[t,name])
    for(const n of notes){
      if(!n.headless)add(n.t,n.brk?'break_tap':n.ex?'tap_ex':n.point?'touch':'tap_perfect')
      if(n.segments)add(n.segments[0][1],n.trackBreak?'break_slide':'slide')
      if(n.firework)add(n.end,'touch_hanabi')
      if(n.type==='hold'&&n.end>n.t)add(n.end,n.brk?'break_tap':'tap_perfect')
    }
    events=Array.from(hits.values()).sort((a,b)=>a[0]-b[0])
    // Decode only the samples used by this score, before the first play gesture.
    if(!window.OfflineAudioContext)return
    for(const name of new Set(events.map(hit=>hit[1]))){
      if(buffers.has(name)||!names.includes(name))continue
      decoder??=new OfflineAudioContext(2,1,44100)
      buffers.set(name,null)
      fetch('/api/preview/sound/'+name).then(r=>r.arrayBuffer())
        .then(b=>decoder.decodeAudioData(b)).then(buf=>buffers.set(name,buf))
        .catch(()=>buffers.delete(name))
    }
  }
  function tick(t,rate){
    if(!ctx||ctx.state!=='running')return
    if(until<0||Math.abs(t-until)>.3){
      stop();cursor=events.findIndex(([at])=>at>=t-.035)
      if(cursor<0)cursor=events.length
    }
    until=t+.08*rate
    while(cursor<events.length&&events[cursor][0]<=until){
      const [at,name]=events[cursor++],buffer=buffers.get(name)
      if(!buffer||at<t-.06)continue
      const src=ctx.createBufferSource(),volume=ctx.createGain()
      src.buffer=buffer;volume.gain.value=.32
      src.connect(volume).connect(ctx.destination)
      active.add(src);src.onended=()=>active.delete(src)
      src.start(ctx.currentTime+Math.max(0,(at-t)/rate))
    }
  }
  return {unlock,load,tick,stop}
}

export function timeline(canvas,sounds){
  const c=canvas.getContext('2d'),fx=hitSounds(sounds)
  let paths={},bins=new Map(),backdrop=document.createElement('canvas')
  function load(data){
    paths=data.paths;bins=new Map()
    for(const lanes of Object.values(paths))for(const path of lanes){
      const length=path.reduce((s,[x,y],i)=>i?s+Math.hypot(x-path[i-1][0],y-path[i-1][1]):0,0)
      path.count=Math.max(2,Math.round(length/23))
    }
    for(const n of data.notes){
      n.appear=n.t-.76/Math.max(.1,n.hs||1)
      n.end=Math.max(n.t,n.end??n.t)
      for(let i=Math.max(0,Math.floor(n.appear));i<=Math.min(600,n.end+.14);i++){
        if(!bins.has(i))bins.set(i,[])
        bins.get(i).push(n)
      }
    }
    fx.load(data.notes)
  }
  function draw(t){
    if(canvas.hidden)return
    const size=Math.min(2048,Math.round(Math.min(canvas.clientWidth,canvas.clientHeight)*(devicePixelRatio||1)))
    if(!size)return
    if(backdrop.width!==size||backdrop.height!==size){
      canvas.width=canvas.height=backdrop.width=backdrop.height=size
      const bg=backdrop.getContext('2d')
      bg.setTransform(size/560,0,0,size/560,size/2,size/2)
      field(bg)
    }
    c.resetTransform();c.drawImage(backdrop,0,0)
    c.setTransform(size/560,0,0,size/560,size/2,size/2)
    c.lineJoin=c.lineCap='round'
    const notes=(bins.get(Math.floor(t))||[]).filter(n=>n.appear<=t&&n.end+.14>=t)
    for(const n of notes)if(n.segments)slide(c,n,t,paths)
    for(let i=notes.length-1;i>=0;i--)head(c,notes[i],t)
  }
  return {draw,load,fx}
}
