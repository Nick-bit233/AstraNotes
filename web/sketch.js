// Strokes stay in this tab. Only a confirmed batch is rasterized for the chat turn.
import {field,lanes} from './timeline.js'

const size=784
const palette=[['青蓝','#59ecff'],['粉红','#ff88bc'],['金黄','#ffda65'],['薄荷','#75f6b0'],['白色','#ffffff']]
const blank=(bar,span=1,half=0)=>({bar,span,half,description:'',strokes:[]})
const shortName=({bar,half,span})=>'B'+bar+(span===.5?(half?' 后':' 前'):span===2?'–'+(bar+1):'')

function bounds(grid,{bar,half,span}){
  const row=grid.bars[bar-1]
  if(!row||span===2&&!grid.bars[bar])throw Error('请检查起始小节，范围不能超出最后一小节')
  const [,beat,length]=row
  const start=grid.label(grid.seconds(beat+half*length/2))
  const last=span===2?grid.bars[bar]:row
  const end=grid.label(grid.seconds(last[1]+(span===.5&&!half ? .5 : 1)*last[2]))
  if(start==='曲末'||start===end)throw Error('曲末不足半小节，请选择前半或调整起点')
  return {start,end}
}

function backdrop(){
  const canvas=document.createElement('canvas')
  canvas.width=canvas.height=size
  const c=canvas.getContext('2d')
  c.setTransform(size/560,0,0,size/560,size/2,size/2)
  field(c)
  c.textAlign='center';c.textBaseline='middle';c.font='bold 15px sans-serif'
  c.fillStyle='#9487b8';c.fillText('C',0,0)
  lanes.forEach(([x,y],i)=>{
    c.beginPath();c.arc(260*x,260*y,13,0,2*Math.PI)
    c.fillStyle='#51446f';c.fill()
    c.fillStyle='#faf7ff';c.fillText(i+1,260*x,260*y)
  })
  return canvas
}

function ink(c,{color,width,points},start=0){
  c.strokeStyle=c.fillStyle=color;c.lineWidth=width
  c.lineJoin=c.lineCap='round'
  c.beginPath()
  c.moveTo(...points[start])
  if(points.length===1){
    c.arc(...points[0],width/2,0,Math.PI*2);c.fill()
  }else{
    for(let i=start+1;i<points.length;i++)c.lineTo(...points[i])
    c.stroke()
  }
}

function paint(canvas,bg,page,caption){
  const c=canvas.getContext('2d')
  c.setTransform(canvas.width/size,0,0,canvas.width/size,0,0)
  c.drawImage(bg,0,0)
  if(caption){
    c.fillStyle='#c7b6ef';c.font='bold 24px monospace'
    c.fillText('#'+String(caption.image).padStart(2,'0'),24,42)
    c.fillText(caption.start,24,size-24)
    c.textAlign='right';c.fillText('→ '+caption.end,size-24,size-24);c.textAlign='left'
  }
  for(const stroke of page.strokes)ink(c,stroke)
}

const layout=`
<div id="sketchbook">
  <section class="skPaper">
    <div class="skPens">
      <div id="skColors" role="group" aria-label="画笔颜色"></div>
      <select id="skWidth" aria-label="笔触粗细">
        <option value="5">细笔</option><option value="10" selected>中笔</option><option value="18">粗笔</option>
      </select>
      <div class="fill"></div>
      <button type="button" id="skUndo" title="撤销 Ctrl+Z">撤销</button>
      <button type="button" id="skRedo" title="重做 Ctrl+Y">重做</button>
      <button type="button" id="skClear">清空</button>
    </div>
    <canvas id="skCanvas" width="${size}" height="${size}" tabindex="0" aria-label="舞萌草图画板，点击画点，拖动画线"></canvas>
  </section>
  <section class="skControls">
    <div class="skTop"><b id="skTitle"></b><small id="skCount"></small></div>
    <div class="skLine">
      <label for="skBar">起始小节</label>
      <button type="button" id="skPrev" aria-label="上一小节">−</button>
      <input type="number" min="1" id="skBar" required>
      <button type="button" id="skNext" aria-label="下一小节">＋</button>
    </div>
    <div class="skLine"><span>每张覆盖</span>
      <div class="skTabs" id="skSpan" role="group" aria-label="每张覆盖的小节数">
        <button type="button" value="0.5">半小节</button>
        <button type="button" value="1">1 小节</button>
        <button type="button" value="2">2 小节</button>
      </div>
    </div>
    <div class="skTabs" id="skHalf" role="group" aria-label="半小节位置">
      <button type="button" value="0">前半</button>
      <button type="button" value="1">后半</button>
    </div>
    <div id="skRange" role="status"></div>
    <label for="skNote">本张说明 <small>可选</small></label>
    <textarea id="skNote" rows="3" maxlength="500" placeholder="例如，蓝线是右手滑动轨迹，粉点是左手跟鼓点。"></textarea>
    <div class="skTop"><b>本组草图</b><button type="button" id="skRemove">删除本张</button></div>
    <div id="skThumbs"></div>
    <button type="button" id="skAdd" class="secondary">＋ 添加下一张</button>
    <small>点按或拖动画笔，可自由表示音符和动作。仅修改标注的拍位，终点不含在内。</small>
  </section>
</div>`

export function sketchbook({$,dialog,modal,button,stop,toast,limit,scoreKey,location,changed}){
  let key,batch,bg
  function current(){
    const next='ndua.sketch.'+scoreKey()
    if(next!==key){
      key=next;batch=null
      try{batch=JSON.parse(sessionStorage.getItem(key))}catch{}
    }
    return batch
  }
  function save(value){
    batch=value
    try{
      sessionStorage.removeItem(key)
      if(batch)sessionStorage.setItem(key,JSON.stringify(batch))
    }catch{toast('草图仅保留在当前页面，刷新前请先发送')}
    changed()
  }
  function payload(){
    const {grid}=location()
    const canvas=document.createElement('canvas')
    canvas.width=canvas.height=size
    bg??=backdrop()
    return current().pages.map((page,i)=>{
      const {bar,span,half,description}=page
      const range=bounds(grid,page)
      paint(canvas,bg,page,{image:i+1,...range})
      return {bar,span,half,...range,description,image:canvas.toDataURL('image/png')}
    })
  }

  function open(){
    stop()
    const {grid,bar}=location(),score=scoreKey()
    const {pages,active}=structuredClone(current()||{pages:[blank(bar)],active:0})
    let index=active,page=pages[index],color=palette[0][1],pointer=null
    const history=new Map()
    function edits(){
      if(!history.has(page))history.set(page,{undo:page.strokes.map(stroke=>({stroke})),redo:[]})
      return history.get(page)
    }
    bg??=backdrop()
    function commit(attached){
      if(scoreKey()!==score)throw Error('谱面版本已变化，请重新打开画板')
      save({pages,active:index,attached})
    }
    dialog('草图转谱',layout,'附到对话',()=>{
      for(const [i,row] of pages.entries()){
        try{
          bounds(grid,row)
          if(!row.strokes.length)throw Error('请先绘制笔迹，或删除这张空白草图')
        }catch(ex){
          select(i)
          throw Error('第 '+(i+1)+' 张 · '+ex.message)
        }
      }
      commit(true)
      modal.addEventListener('close',()=>$('message').focus(),{once:true})
    })
    const canvas=$('skCanvas'),barInput=$('skBar'),note=$('skNote'),thumbs=$('skThumbs')
    const count=grid.bars.length
    barInput.max=count
    $('buttons').prepend(button('仅暂存',()=>{
      try{commit(false);modal.close()}catch(ex){$('error').textContent=ex.message}
    }))
    $('buttons').prepend(Object.assign(document.createElement('small'),{
      className:'skPrivacy',textContent:'暂存仅限当前标签页。发送时，草图与说明将传给所选模型。'
    }))
    function select(i){
      pointer=null
      index=i;page=pages[i]
      barInput.value=page.bar;note.value=page.description
      $('skTitle').textContent='草图 '+String(i+1).padStart(2,'0')
      $('skCount').textContent=pages.length+' / '+limit+' 张'
      $('skRemove').disabled=pages.length===1
      $('skAdd').disabled=pages.length>=limit
      thumbs.replaceChildren(...pages.map((row,j)=>{
        const b=button('',()=>select(j))
        b.setAttribute('aria-pressed',j===i)
        const thumb=document.createElement('canvas')
        thumb.width=thumb.height=104
        paint(thumb,bg,row)
        b.append(thumb,document.createElement('span'))
        labelThumb(b,row,j)
        return b
      }))
      updateRange()
    }
    function labelThumb(b,row,i){
      b.lastChild.textContent=shortName(row)
      b.title='第 '+(i+1)+' 张 · '+shortName(row)+(row.description?' · '+row.description:'')
    }
    function refreshInk(){
      $('skClear').disabled=!page.strokes.length
      $('skUndo').disabled=!edits().undo.length
      $('skRedo').disabled=!edits().redo.length
      paint(thumbs.children[index].firstChild,bg,page)
    }
    function updateRange(){
      $('error').textContent=''
      $('skPrev').disabled=page.bar<=1
      $('skNext').disabled=page.bar>=count
      $('skHalf').hidden=page.span!==.5
      for(const b of $('skSpan').children)b.setAttribute('aria-pressed',+b.value===page.span)
      for(const b of $('skHalf').children)b.setAttribute('aria-pressed',+b.value===page.half)
      labelThumb(thumbs.children[index],page,index)
      let caption
      try{
        caption={image:index+1,...bounds(grid,page)}
        $('skRange').textContent=caption.start+' → '+caption.end
      }catch(ex){$('skRange').textContent=ex.message}
      paint(canvas,bg,page,caption)
      refreshInk()
    }
    barInput.oninput=()=>{page.bar=Number(barInput.value);updateRange()}
    function step(n){
      barInput.value=Math.max(1,Math.min(count,page.bar+n))
      barInput.oninput()
    }
    $('skPrev').onclick=()=>step(-1)
    $('skNext').onclick=()=>step(1)
    for(const b of $('skSpan').children)b.onclick=()=>{
      page.span=+b.value;page.half=0;updateRange()
    }
    for(const b of $('skHalf').children)b.onclick=()=>{page.half=+b.value;updateRange()}
    note.oninput=()=>{
      page.description=note.value
      labelThumb(thumbs.children[index],page,index)
    }
    $('skAdd').onclick=()=>{
      if(pages.length>=limit)return
      let range
      try{range=bounds(grid,page)}catch(ex){$('error').textContent=ex.message;return}
      const half=page.span===.5&&!page.half&&range.end!=='曲末'?1:0
      const start=range.end==='曲末'?page.bar:page.bar+(half?0:Math.ceil(page.span))
      pages.push(blank(start,start===count&&page.span===2?1:page.span,half))
      select(pages.length-1)
    }
    $('skRemove').onclick=()=>{
      if(pages.length===1)return
      history.delete(page);pages.splice(index,1);select(Math.min(index,pages.length-1))
    }
    for(const [name,hex] of palette){
      const b=button('',()=>{
        color=hex
        for(const pen of $('skColors').children)pen.setAttribute('aria-pressed',pen===b)
      })
      b.title=name;b.setAttribute('aria-label',name+'画笔');b.setAttribute('aria-pressed',hex===color)
      b.style.setProperty('--pen',hex);$('skColors').append(b)
    }
    function apply(change){
      edits().undo.push(change)
      if(change.stroke)page.strokes.push(change.stroke)
      else page.strokes=[]
    }
    $('skClear').onclick=()=>{
      if(pointer!==null)return
      edits().redo=[];apply({before:page.strokes});updateRange()
    }
    $('skUndo').onclick=()=>{
      if(pointer!==null)return
      const {undo,redo}=edits(),change=undo.pop()
      if(change.stroke)page.strokes.pop()
      else page.strokes=change.before
      redo.push(change);updateRange()
    }
    $('skRedo').onclick=()=>{
      if(pointer!==null)return
      apply(edits().redo.pop());updateRange()
    }
    $('sketchbook').onkeydown=e=>{
      if(!(e.ctrlKey||e.metaKey)||e.target.matches('input,textarea'))return
      const key=e.key.toLowerCase()
      if(key==='z'||key==='y'){
        e.preventDefault()
        $(key==='y'||e.shiftKey?'skRedo':'skUndo').click()
      }
    }
    function point(e){
      const r=canvas.getBoundingClientRect()
      return [Math.round((e.clientX-r.left)*size/r.width),Math.round((e.clientY-r.top)*size/r.height)]
    }
    canvas.onpointerdown=e=>{
      if(pointer!==null||e.button!==0)return
      canvas.focus({preventScroll:true})
      $('error').textContent=''
      pointer=e.pointerId;canvas.setPointerCapture(pointer)
      const stroke={color,width:+$('skWidth').value,points:[point(e)]}
      edits().redo=[];apply({stroke})
      ink(canvas.getContext('2d'),stroke)
    }
    canvas.onpointermove=e=>{
      if(pointer!==e.pointerId)return
      const stroke=page.strokes.at(-1),p=point(e),last=stroke.points.at(-1)
      if(last[0]===p[0]&&last[1]===p[1])return
      stroke.points.push(p)
      ink(canvas.getContext('2d'),stroke,stroke.points.length-2)
    }
    canvas.onpointerup=canvas.onpointercancel=canvas.onlostpointercapture=e=>{
      if(pointer!==e.pointerId)return
      if(e.type==='pointerup')canvas.onpointermove(e)
      pointer=null;refreshInk()
    }
    select(index)
  }
  $('sketch').onclick=open
  return {
    get attached(){return current()?.attached?batch.pages:[]},
    get count(){return current()?.pages.length||0},
    detach:()=>save({...current(),attached:false}),
    clear:()=>save(null),payload,open
  }
}
