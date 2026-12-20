const TAU=Math.PI*2
export const lanes=Array.from({length:8},(_,i)=>{
  const a=(i+.5)*TAU/8
  return [Math.sin(a),-Math.cos(a)]
})
export function circle(c,x,y,r,color,width=0){
  c.beginPath();c.arc(x,y,r,0,TAU)
  if(width){c.lineWidth=width;c.strokeStyle=color;c.stroke()}
  else{c.fillStyle=color;c.fill()}
}
export function line(c,x,y,u,v,color,width){
  c.beginPath();c.moveTo(x,y);c.lineTo(u,v)
  c.lineWidth=width;c.strokeStyle=color;c.stroke()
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
