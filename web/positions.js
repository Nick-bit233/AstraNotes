// The server supplies the Simai tempo changes, meter boundaries and judgement order.
function preceding(rows,value,key){
  let lo=0,hi=rows.length
  while(lo<hi){
    const i=(lo+hi)>>1
    if(key(rows[i])<=value+1e-7)lo=i+1
    else hi=i
  }
  return lo
}
export function positions({tempo,bars,combos},duration){
  const beat=t=>{
    const [s,q,bpm]=tempo[Math.max(0,preceding(tempo,t,r=>r[0])-1)]
    return q+(t-s)*bpm/60
  }
  const seconds=q=>{
    const [s,b,bpm]=tempo[Math.max(0,preceding(tempo,q,r=>r[1])-1)]
    return s+(q-b)*60/bpm
  }
  const combo=t=>preceding(combos,t,n=>n)
  const bar=t=>Math.max(1,preceding(bars,+beat(t).toFixed(4),r=>r[1]))
  const label=t=>{
    if(t<tempo[0][0]-1e-6)return '首拍前'
    if(t>=duration-1e-7)return '曲末'
    const n=bar(t)
    return 'B'+n+':'+Number((1+beat(t)-bars[n-1][1]).toFixed(4))
  }
  function resolve(value,end=false){
    const ref=String(value).toUpperCase().trim()
    if(['曲首','START','首拍前'].includes(ref))return 0
    if(['曲末','END'].includes(ref))return duration
    let match=ref.match(/^C([1-9]\d*)$/),t
    if(match){
      const n=Number(match[1])
      if(n>combos.length)throw Error('Combo 超出范围')
      t=combos[n-1]
      if(end)t=Math.min(duration,combos[combo(t)]??duration,seconds(beat(t)+1))
    }else if(match=ref.match(/^B?([1-9]\d*):(\d+(?:\.\d+)?)$/)){
      const n=Number(match[1]),b=Number(match[2])
      if(end&&n===bars.length+1&&b===1)return duration
      if(!bars[n-1]||b<1||b>=bars[n-1][2]+1)throw Error('小节或拍号超出范围')
      t=seconds(bars[n-1][1]+b-1)
    }else if(ref)t=Number(ref)
    if(!(t>=0&&t<=duration&&(end||t<duration)))throw Error('请检查位置，例如 B2:1 或 C8')
    return t
  }
  function range(a,b){
    const from=resolve(a),to=resolve(b,true)
    if(from>=to||(/^C\d+$/i.test(a)&&/^C\d+$/i.test(b)&&+a.slice(1)>+b.slice(1)))throw Error('请检查起止位置')
    return {refs:[a,b],from,to,start:bar(from),end:bar(Math.max(from,to-.0001))}
  }
  return {bars,combos,bar,beat,seconds,combo,label,resolve,range}
}
