// Offline, server-backed retrieval. User-supplied chart text is never HTML.
export function mountSegments({$,host,call,el,button,pins,when,link,timingDiagram,valid}){
  const nav=el('div','','kbRow segNav'), catalog=el('section'), panel=el('section')
  panel.id='segPanel'
  while(host.firstChild && host.firstChild!==$('kbPins'))catalog.append(host.firstChild)
  host.prepend(nav,catalog,panel)
  panel.hidden=true
  const explorer=el('div'), guide=el('div')
  panel.append(explorer,guide)
  guide.id='sgGuide'
  explorer.innerHTML=
    '<div id="sgStats"></div>'+
    '<div class="kbRow kbFilters"><input id="sgSearch" aria-label="谱面检索" placeholder="曲名、别名、曲师或谱师">'+
    '<select id="sgDifficulty" aria-label="难度"><option value="">全部难度</option><option value="basic">BASIC</option><option value="advanced">ADVANCED</option><option value="expert">EXPERT</option><option value="master">MASTER</option><option value="remaster">Re:MASTER</option></select>'+
    '<select id="sgType" aria-label="谱型"><option value="">全部谱型</option><option value="utage">宴</option><option value="dx">DX</option><option value="std">STD</option></select>'+
    '<input id="sgLevel" maxlength="5" aria-label="等级" placeholder="如 13+">'+
    '<select id="sgOrder" aria-label="排序"><option value="relevance">按相关性</option><option value="random">随机参考</option></select>'+
    '<button type="button" class="primary" id="sgGo">查询</button><button type="button" class="secondary" id="sgReset">清空</button></div>'+
    '<div class="kbRow kbFilters"><select id="sgTag" aria-label="添加配置标签"></select>'+
    '<input id="sgShape" aria-label="Simai 路径" placeholder="路径或组合，如 1V35、pp、- p、- * -">'+
    '<div class="kbRow" id="sgQuick"></div></div>'+
    '<div class="kbRow"><label class="sgWhole"><input type="checkbox" id="sgWhole"> 仅完整路径</label><label id="sgWeakLabel" class="sgWhole" hidden><input type="checkbox" id="sgWeak"> 含仅启动拍异键的弱候选</label><div class="kbRow" id="sgSelected"></div></div><div id="sgStatus" role="status"></div>'+
    '<div class="kbSplit"><section><div id="sgPager" class="kbRow"></div><div id="sgList"></div></section>'+
    '<section id="sgDetail"></section></div>'
  let tags=['一笔画'],index=null,ticket=0,detail=0,seed=null,present=false,guideTicket=0
  const status=s=>{$('sgStatus').textContent=s}
  const err=e=>{if(valid())status(e.message)}
  function tab(which){
    panel.hidden=which==='catalog'
    catalog.hidden=!panel.hidden
    explorer.hidden=which!=='segments'
    guide.hidden=which!=='guide'
    for(const b of nav.children)b.classList.toggle('kbOn',b.dataset.view===which)
    if(which==='guide')showGuide()
    if(which==='segments'&&!present)init().catch(err)
  }
  for(const [key,title] of [['catalog','整谱目录'],['segments','片段检索'],['guide','星星图鉴']]){
    const b=button(title,()=>tab(key),key==='catalog'?'kbOn':'')
    b.dataset.view=key;nav.append(b)
  }
  const short=s=>s.difficulty==='remaster'?'Re:MASTER':s.difficulty.toUpperCase()
  const num=x=>x.toLocaleString('zh-CN')
  function selected(){
    const box=$('sgSelected')
    $('sgWeakLabel').hidden=!tags.includes('错位')
    box.replaceChildren(el('small',tags.length?'共同事件':'不限标签'))
    for(const t of tags)box.append(button(t+' ×',()=>{tags=tags.filter(x=>x!==t);selected();search()},'kbOn'))
    box.append(el('small','最多 4 个标签 · 同一事件需有各项证据 · 路径可留空'))
  }
  async function init(){
    index=await call('segment_info')
    if(!valid())return
    present=true
    const s=index.stats
    $('sgStats').textContent=num(s.sheets)+' 张谱 · '+num(s.passages)+' 条片段候选 · '+num(s.paths)+' 条星星路径　自动识别，支持交叠与嵌套'
    const list=$('sgTag')
    list.replaceChildren(new Option('＋ 添加标签',''))
    for(const k of ['配置','属性','名誉']){
      const opt=el('optgroup');opt.label=k
      for(const item of index.labels.filter(x=>x.kind===k)){
        const option=new Option(item.tag+' · '+(item.n?num(item.n):'暂无自动证据'),item.tag)
        option.title=[item.alias,item.note].filter(Boolean).join(' · ');opt.append(option)
      }
      list.append(opt)
    }
    list.onchange=()=>{
      const t=list.value;list.value=''
      if(!t||tags.includes(t))return
      if(tags.length>=4)return status('最多查询 4 个配置标签')
      tags.push(t);selected();search()
    }
    for(const s of ['-','^','>','<','v','V','p','q','pp','qq','s','z','w','连接','分支','同押','接续']){
      $('sgQuick').append(button(s,()=>{$('sgShape').value=s;search()},'secondary'))
    }
    selected();search()
  }
  function reset(){
    for(const id of ['sgSearch','sgShape','sgType','sgLevel','sgDifficulty'])$(id).value=''
    tags=[];$('sgWhole').checked=false;$('sgWeak').checked=false;selected()
  }
  function browse(shape,whole=false){
    reset();$('sgShape').value=shape;$('sgWhole').checked=whole
    const ready=present
    tab('segments');if(ready)search()
  }
  async function showGuide(shape=''){
    const seq=++guideTicket
    try{
      const r=await call('shapes',{shape})
      if(!valid()||seq!==guideTicket)return
      const top=el('div','','kbRow')
      top.append(el('strong','Simai 路径图鉴'),el('small','单形按路径计数，组合按出现次数计数'),el('div','','fill'),link(r.reference,'Simai 语法'))
      if(shape)top.append(button('全部形状',()=>showGuide(),'secondary'))
      const cards=el('div','','sgCards')
      for(const x of r.shapes){
        const box=el('article'),head=el('div','','kbRow')
        head.append(el('code',x.token),el('strong',x.name),el('div','','fill'),el('small',num(x.n)+' 条'))
        box.append(head)
        if(x.geometry?.length)box.append(curve(x.geometry))
        box.append(el('p',x.tip))
        const actions=el('div','','kbRow')
        actions.append(button('查 '+x.token,()=>browse(x.token),'kbOn'),button(x.example,()=>browse(x.example,true),'secondary'),button('常见搭配',()=>showGuide(x.token)))
        box.append(actions)
        cards.append(box)
      }
      guide.replaceChildren(top,cards,el('small',r.syntax['时间']))
      for(const key of ['连接','分支','同押','接续']){
        const list=el('div','','kbRow')
        for(const x of r.common[key]||[]){
          const b=button(x.shape+'　'+num(x.count)+' 次',()=>browse(x.shape,key==='连接'),'secondary')
          b.title=x.charts+' 张谱 · 查看实例';list.append(b)
        }
        guide.append(el('p',key+'　'+r.syntax[key]),list)
      }
      guide.append(el('p',r.scope,'kbCaption'));guide.scrollTop=0
    }catch(e){if(valid())guide.textContent=e.message}
  }
  function curve(routes){
    const canvas=el('canvas');canvas.width=canvas.height=360;canvas.className='sgCurve'
    canvas.setAttribute('aria-label','MiaCode 滑行路径与外圈键位')
    const g=canvas.getContext('2d')
    const point=([x,y])=>[180+129*x,180+129*y]
    g.strokeStyle='#526273';g.lineWidth=2;g.beginPath();g.arc(180,180,129,0,Math.PI*2);g.stroke()
    for(const r of routes){
      const color=['#94efd9','#75c8ff','#ffc58d','#d7a3ff'][routes.indexOf(r)%4]
      g.strokeStyle=color;g.fillStyle=color;g.lineJoin='round';g.lineWidth=5
      g.beginPath();r.points.forEach((p,i)=>i?g.lineTo(...point(p)):g.moveTo(...point(p)));g.stroke()
      g.beginPath();g.arc(...point(r.points[0]),7,0,Math.PI*2);g.fill()
      const [x,y]=point(r.points.at(-1)),[u,v]=point(r.points.at(-3)||r.points[0])
      g.save();g.translate(x,y);g.rotate(Math.atan2(y-v,x-u));g.beginPath();g.moveTo(2,0);g.lineTo(-16,-10);g.lineTo(-16,10);g.fill();g.restore()
    }
    g.font='bold 21px system-ui';g.textAlign='center';g.textBaseline='middle';g.fillStyle='#d9e4ef'
    for(let i=1;i<=8;i++){
      const a=Math.PI*(i-.5)/4;g.fillText(String(i),180+155*Math.sin(a),180-155*Math.cos(a))
    }
    return canvas
  }
  async function open(row,at){
    const seq=++detail
    try{
      const req={clip:row.clip,focus:row.focus,id:row.id,tag:row.tag,at,includeWeak:tags.includes('错位')&&$('sgWeak').checked}
      const r=await call('study',req)
      if(!valid()||seq!==detail)return
      const s=r.sheet,box=$('sgDetail'),top=el('div','','kbRow')
      top.append(el('h3',s.title),el('span',[s.type.toUpperCase(),short(s),s.level].join(' · '),'kbMeta'),
        el('div','','fill'),link(s.url,'DXRating'),link(s.playerUrl,s.transcription||'mai-notes'))
      box.replaceChildren(top,el('small',s.artist+'　谱师 '+s.designer+'　#'+r.clip))
      const why=el('div','','kbReason')
      if(r.geometry.length)why.append(curve(r.geometry))
      why.append(el('strong',(r.match.range||[when(row.start),when(row.end)]).join(' – ')+'　'+(row.path||row.tag)),
        el('p',row.why),el('small',[...new Set([...row.tags,...r.tags])].join(' · ')||'单条路径参考'))
      if(r.geometry.length)why.append(el('p','实线为所示起星组轨迹，圆点为起点。','kbCaption'))
      if(row.combination)why.append(el('p','组合　'+row.combination))
      box.append(why)
      if(r.overlaps?.length){
        const detail=el('details')
        detail.append(el('summary','同一事件关联的片段 · '+r.overlaps.length))
        for(const other of r.overlaps)detail.append(el('p',other.tag+'　'+(other.range||[when(other.start),when(other.end)]).join(' – ')+'　'+other.why))
        box.append(detail)
      }
      const bar=el('div','','kbRow kbBar'),time=el('input')
      time.value=r.position||r.at;time.setAttribute('aria-label','转录谱位置')
      const pin=button('固定参考',async()=>{
        try{const x=await call('pin',req);if(valid()){pins(x.pins);status('已固定参考。开启参考学习后，规划阶段可见。')}}catch(e){err(e)}
      },'primary')
      pin.id='sgPin'
      bar.append(time,button('定位',()=>open(row,time.value),'secondary'),
        button('回到命中',()=>open(row),'secondary'),el('div','','fill'),pin)
      box.append(bar,el('small','转录谱 · 未校准录音 · 每次显示至多 16 个事件，蓝线只连接滑行首尾'),timingDiagram(r,el))
      const table=el('table');table.className='sgTable'
      const header=el('tr')
      for(const title of ['小节:拍','累计拍','行:列','Simai 原格','动作','启动 / 结束'])header.append(el('th',title))
      table.append(header)
      for(const x of r.events){
        const tr=el('tr');if(x.t>=row.start&&x.t<=row.end)tr.className='hit'
        for(const v of [x.position||when(x.t),x.beat.toFixed(2),x.line+':'+x.col,x.cell||'·',x.k+' '+x.p,
          x.finish?x.begin+' / '+x.finish:x.end===undefined?'':(x.move!==undefined?x.move.toFixed(3)+' / ':'')+x.end.toFixed(3)])tr.append(el('td',v))
        table.append(tr)
      }
      box.append(table);box.scrollTop=0
    }catch(e){if(seq===detail)err(e)}
  }
  async function search(offset=0){
    const seq=++ticket;detail++
    const list=$('sgList'),box=$('sgDetail'),pager=$('sgPager')
    status('正在检索本地片段…');list.replaceChildren();box.replaceChildren();pager.replaceChildren()
    const random=$('sgOrder').value==='random'
    $('sgGo').textContent=random?'换一批':'查询'
    try{
      const r=await call('segments',{tags,includeWeak:tags.includes('错位')&&$('sgWeak').checked,whole:$('sgWhole').checked,shape:$('sgShape').value.trim(),query:$('sgSearch').value.trim(),
        type:$('sgType').value,level:$('sgLevel').value.trim(),difficulty:$('sgDifficulty').value,offset,
        sort:$('sgOrder').value,seed:offset&&random?seed:undefined})
      if(!valid()||ticket!==seq)return
      seed=r.seed
      const back=button('上一页',()=>search(offset-12)),next=button('下一页',()=>search(offset+12))
      back.disabled=!offset;next.disabled=offset+12>=r.total
      pager.append(el('strong',num(r.total)+' 条'),el('div','','fill'),back,el('small',Math.floor(offset/12)+1+' / '+Math.max(1,Math.ceil(r.total/12))),next)
      status(r.results.length?'':'当前组合暂无自动证据。请尝试减少标签，或只输入路径符号。')
      for(const x of r.results){
        const b=button('',()=>{
          list.querySelector('.active')?.classList.remove('active');b.classList.add('active');open(x)
        },'kbEntry')
        b.append(el('b',x.title),el('small',short(x)+' · '+x.level+'　片段 #'+x.clip),
          el('div',(x.weak?'弱候选 · ':'')+(x.combination||x.path||x.tag)+(x.path&&x.tag!=='路径'?' · '+x.tag:''),'kbMeta'))
        list.append(b)
      }
      list.firstChild?.click()
    }catch(e){if(ticket===seq)err(e)}
  }
  $('sgGo').onclick=()=>search()
  $('sgReset').onclick=()=>{reset();search()}
  for(const id of ['sgDifficulty','sgType','sgOrder','sgWhole','sgWeak'])$(id).onchange=()=>search()
  for(const id of ['sgSearch','sgLevel','sgShape'])$(id).onkeydown=e=>{
    if(e.key==='Enter'){e.preventDefault();search()}
  }
}
