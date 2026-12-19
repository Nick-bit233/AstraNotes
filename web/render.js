export const colors={tap:'#ff7ba2',hold:'#ffd065',slide:'#62dcff',break:'#ff915c',touch:'#c3a0ff'}
export const $=id=>document.getElementById(id)
export const clamp=(x,a,b)=>Math.max(a,Math.min(b,x))
export const unit=s=>15/s.bpm
export const tickAt=(s,sec)=>(sec-s.first)/unit(s)
export const end=n=>n.t+(n.d||0)+(n.k==='slide'?4:0)
export const tickCount=(s,m)=>Math.ceil(tickAt(s,m.duration-.045))
export const time=(t,decimal=false)=>{
  const n=Math.max(0,Math.floor(t*100))
  return [Math.floor(n/6000),Math.floor(n/100)%60].map(x=>String(x).padStart(2,'0')).join(':')+(decimal?'.'+String(n%100).padStart(2,'0'):'')
}

function canvas(id){
  const el=$(id),dpr=Math.min(devicePixelRatio||1,2)
  const w=el.clientWidth,h=el.clientHeight
  if(el.width!==Math.round(w*dpr)||el.height!==Math.round(h*dpr)){
    el.width=Math.round(w*dpr);el.height=Math.round(h*dpr)
  }
  const c=el.getContext('2d')
  c.setTransform(dpr,0,0,dpr,0,0)
  c.clearRect(0,0,w,h)
  return [c,w,h]
}
function line(c,x,y,u,v,color,width=1){
  c.beginPath();c.moveTo(x,y);c.lineTo(u,v)
  c.strokeStyle=color;c.lineWidth=width;c.stroke()
}
function rect(c,x,y,w,h,color,r=3){
  c.beginPath();c.roundRect(x,y,w,h,r);c.fillStyle=color;c.fill()
}
function label(c,text,x,y,color='#abb4c6',size=11,align='center'){
  c.fillStyle=color;c.textBaseline='middle';c.textAlign=align
  c.font=size+'px "Cascadia Mono",Consolas,monospace'
  c.fillText(text,x,y)
}
export function waveform(grid,m,sec,range){
  const [c,w,h]=canvas('wave')
  if(!w||!h)return
  const x=t=>w*t/m.duration,now=x(sec),mid=(h+17)/2
  let prior=-100
  for(const [i,[t]] of grid.bars.entries()){
    if(x(t)-prior>54 && x(t)+8*String(i+1).length+9<w){
      label(c,'B'+(i+1),x(t)+1,7,'#acb8c7',10,'left')
      line(c,x(t),17,x(t),h,'#373d46');prior=x(t)
    }else line(c,x(t),18,x(t),h,'#ffffff0c')
  }
  let a=0,b=w
  if(range){
    a=x(range.from);b=Math.min(w-1,x(range.to))
    c.fillStyle='#c7afff14';c.fillRect(a,16,b-a,h-16)
    for(const u of [a,b])line(c,u,16,u,h,'#c7afffaa',1.5)
  }
  for(let i=0;i<w;i+=2.75){
    const peak=m.waveform[Math.floor(i/w*m.waveform.length)]
    const amp=Math.max(1,peak*(h-19)*.005)
    rect(c,i,mid-amp,1.85,2*amp,i<a||i>b?'#393f48':i<=now?'#9feedb':'#818b9c',.92)
  }
  for(const t of m.cuts)rect(c,x(t)-1,h-4,2,4,colors.slide,1)
  line(c,now,12,now,h,'#ebf9df',1.5)
  c.beginPath();c.moveTo(now-5,12);c.lineTo(now+5,12);c.lineTo(now,19);c.fillStyle='#fff';c.fill()
}
