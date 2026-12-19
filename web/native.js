// WebView2 only relays layout and transport. MiaCode owns the GPU surface,
// audio clock, SFX, media decode and judgement animations.
export function nativePreview({slot,detail,modal,project,clock,toggle}){
  const bridge=window.chrome.webview
  const send=(op,body={})=>bridge.postMessage({op,session,...body})
  let session='',serial=0,prior='',loaded=false
  const holder=document.createElement('div')
  holder.id=slot.id;holder.setAttribute('aria-label','MiaCode 原生全曲预览')
  holder.hidden=true;slot.replaceWith(holder)
  function layout(){
    const rect=holder.getBoundingClientRect()
    const clip=document.fullscreenElement?{top:0,height:innerHeight}:detail.getBoundingClientRect()
    const size=Math.min(rect.width,rect.height)
    const msg={show:loaded&&size>0&&!modal.open&&!document.hidden,scale:devicePixelRatio,
      x:rect.x+(rect.width-size)/2,y:rect.y+(rect.height-size)/2,size,top:clip.top,height:clip.height}
    const key=JSON.stringify(msg)
    if(key!==prior){send('bounds',msg);prior=key}
  }
  const observer=new ResizeObserver(layout)
  observer.observe(holder);observer.observe(detail)
  new MutationObserver(layout).observe(modal,{attributes:true,attributeFilter:['open']})
  for(const ev of ['resize','visibilitychange','fullscreenchange','scroll'])
    window.addEventListener(ev,layout,true)
  bridge.addEventListener('message',({data})=>{
    if(data.type==='toggle'){toggle();return}
    if(data.type!=='clock'||data.session!==session)return
    if(loaded!==data.ready){loaded=data.ready;layout()}
    clock(data)
  })
  return {
    begin(){
      loaded=false;session=project+':'+(++serial);layout()
    },
    load(state,at,duration,rate,sound){
      send('load',{project,body:state.simai,first:state.first,title:state.title,
        artist:state.artist,designer:state.designer,difficulty:state.difficulty,at,duration,rate,sound})
    },
    seek:at=>send('seek',{at}),play:()=>send('play'),pause:()=>send('pause'),
    rate:value=>send('rate',{value}),sound:value=>send('sound',{value}),layout
  }
}
