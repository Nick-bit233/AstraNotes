// This plot is an observation aid. Lines join endpoints, not the physical path.
function timingDiagram(r,el){
  const canvas=el('canvas')
  if(!r.events.length)return canvas
  canvas.width=1440;canvas.height=342;canvas.className='kbTiming'
  const g=canvas.getContext('2d')
  const start=Math.min(r.at,...r.events.map(e=>e.t)),end=Math.max(start+.4,...r.events.map(e=>e.end??e.t))
  const x=t=>66+1316*(t-start)/(end-start)
  const y=p=>/^[1-8]$/.test(p)?38+27*(Number(p)-1):254
  const dot=(px,py,c,size)=>{g.fillStyle=c;g.beginPath();g.arc(px,py,size,0,2*Math.PI);g.fill()}
  const line=(x0,y0,x1,y1,c,w,dash=[])=>{
    g.lineWidth=w;g.strokeStyle=c;g.setLineDash(dash);g.beginPath();g.moveTo(x0,y0);g.lineTo(x1,y1);g.stroke()
  }
  g.fillStyle='#0e1419';g.fillRect(0,0,1440,342)
  if(r.match){g.fillStyle='#1b2c29';g.fillRect(x(r.match.start),18,x(r.match.end)-x(r.match.start),253)}
  g.font='20px Consolas, monospace';g.textAlign='right';g.textBaseline='middle'
  for(const key of ['1','2','3','4','5','6','7','8','T']){
    g.fillStyle='#afbdcf';g.fillText(key,39,y(key))
    line(53,y(key),1401,y(key),'#2d3946',1)
  }
  g.textAlign='center'
  let lastLabel=-100
  const marks=r.position?r.events.map(e=>[e.t,e.position]):Array.from({length:6},(_,i)=>{
    const t=start+(end-start)*i/5;return [t,t.toFixed(3)]
  })
  for(const [t,label] of marks){
    if(x(t)-lastLabel<130)continue
    lastLabel=x(t)
    line(x(t),25,x(t),266,'#33414a',1,[4,7]);g.fillStyle='#b7c2ce';g.fillText(label,x(t),290)
  }
  for(const e of r.events){
    const px=x(e.t),py=y(e.p),slide=e.move!==undefined
    if(slide){
      line(px,py,x(e.move),py,'#7ebcfa',3,[9,5])
      line(x(e.move),py,x(e.end),y(e.tail),'#7ebcfa',6)
      dot(x(e.move),py,'#d5ecff',5);dot(x(e.end),y(e.tail),'#7ebcfa',7)
    }else if(e.end!==undefined)line(px,py,x(e.end),py,'#fac589',9)
    dot(px,py,slide?'#7ebcfa':e.end!==undefined?'#fac589':'#94efd9',8)
  }
  g.textAlign='left';g.font='19px "Microsoft YaHei UI",sans-serif'
  for(const [offset,label,c] of [[60,'● 击打 / 触摸','#94efd9'],[245,'━ 长按','#fac589'],[376,'┄ 等待　━ 滑行起点至终点','#7ebcfa'],[771,'T = 触摸区　斜线只表示时间与首尾键位','#9eafbf']]){
    g.fillStyle=c;g.fillText(label,offset,322)
  }
  canvas.setAttribute('aria-label','选段时间轴，外键按编号纵向排列，横轴为谱面位置')
  return canvas
}

// Read-only chart study in the current project. Render all imported text with textContent.
import {mountSegments} from './segments.js'
export function mountLibrary({$,post,dialog,el,button,desk,modal,stop,locate,toast,stamp}){
  const call=(op,body={})=>post('knowledge',{...body,op})
  const sourceLabel={dx:'官谱',maj:'自制',local:'本地'}
  const when=x=>Number(x).toFixed(3)+'s'
  const keyName=s=>[sourceLabel[s.source],s.type==='dx'||s.type==='std'?s.type.toUpperCase():'',s.difficulty.toUpperCase(),s.level].filter(Boolean).join(' · ')
  function link(href,title){
    const a=el('a',title+' ↗');a.href=href;a.target='_blank';a.rel='noreferrer noopener';return a
  }
  $('knowledge').onclick=async()=>{
    stop()
    dialog('配置资料库','<section id="kb">'+
      '<div class="kbRow kbHeader"><span id="kbStats">读取本地索引…</span><div class="fill"></div><button type="button" class="secondary" id="kbAudit">分析当前谱面</button><button type="button" class="secondary" id="kbBring">导入转录谱</button><button type="button" class="secondary" id="kbSync">同步目录</button></div>'+
      '<div class="kbRow kbFilters"><input id="kbQuery" aria-label="曲名或谱师" placeholder="曲名、别名、曲师或谱师"><select aria-label="资料来源" id="kbSource"><option value="all">全部来源</option><option value="dx">官谱 · DXRating</option><option value="maj">自制 · Majdata</option><option value="local">本地导入</option></select>'+
      '<select id="kbKind" aria-label="谱型"><option value="">全部谱型</option><option value="dx">DX</option><option value="std">STD</option><option value="utage">宴</option></select>'+
      '<select id="kbDiff" aria-label="难度"><option value="">全部难度</option><option value="master" selected>MASTER</option><option value="remaster">Re:MASTER</option><option value="expert">EXPERT</option><option value="advanced">ADVANCED</option><option value="basic">BASIC</option></select>'+
      '<input id="kbLevel" aria-label="等级" placeholder="如 13+" maxlength="5"><button id="kbGo" type="button" class="primary">查询</button></div>'+
      '<div id="kbTags" class="kbRow"></div><div class="kbRow kbOptions"><label><input type="checkbox" id="kbJoin">同时匹配所有标签</label><label><input type="checkbox" id="kbCached">只看已读取的谱面</label><label><input type="checkbox" id="kbNetwork">允许联网查询自制谱标签、下载自制谱和读取谱面转录</label></div>'+
      '<div id="kbConcept"></div><div id="kbNotice" role="status"></div>'+
      '<div class="kbSplit"><section><div class="kbRow" id="kbPager"></div><div id="kbList"></div></section><section id="kbView">选择左侧条目查看来源、位置与动作时间。</section></div>'+
      '<div class="kbRow" id="kbPins"></div><small>Data from DXRating (dxrating.net) · mai-notes 社区转录 · Majdata Net 自制谱。标签由社区提供，定位结果须复核。</small></section>')
    const host=$('kb')
    let tags=['错位'],page=0,seq=0,sel=0,summary=null
    const valid=()=>host.isConnected&&modal.open
    const say=t=>{if(valid)$('kbNotice').textContent=t}
    const report=e=>say(e.message)
    function pins(rows){
      desk.studyPins=rows
      const list=$('kbPins');list.replaceChildren(el('b','工程参考 '+rows.length+' / 4'))
      for(const p of rows)list.append(button(p.title+' · '+(p.position||when(p.time))+' ×',async()=>{
        try{const r=await call('remove',{pin:p});if(valid())pins(r.pins)}catch(e){report(e)}
      },'secondary'))
      if(!rows.length)list.append(el('small','固定参考片段后，在「生成全曲草稿」里选择参考来源。'))
    }
    function chips(){
      const group=$('kbTags');group.replaceChildren()
      const sorted=[...new Set(['错位','一笔画','扫键','交互','纵连','转圈','连接滑动',...summary.tags.map(x=>x.tag)])]
      for(const tag of ['不限',...sorted]){
        const b=button(tag,()=>{
          if(tag==='不限')tags=[]
          else if(!$('kbJoin').checked)tags=[tag]
          else if(tags.includes(tag))tags=tags.filter(x=>x!==tag)
          else if(tags.length>=4)return say('最多选择四个标签')
          else tags.push(tag)
          chips();search()
        },(tags.includes(tag)||(!tags.length&&tag==='不限'))?'kbOn':'')
        b.dataset.tag=tag
        const n=summary.tags.find(x=>x.tag===tag)?.n
        if(n)b.title='DXRating · 全难度 '+n+' 张'
        group.append(b)
      }
    }
    function stats(){
      $('kbStats').textContent=summary.sheets+' 张官谱 · '+summary.tagged+' 张有社区标签 · '+summary.indexed+' 张已建片段索引 · '+summary.maj+' 条自制 · '+summary.cached+' 张已读'
    }
    async function init(){
      summary=await call('info')
      if(!valid())return
      stats();chips();pins(summary.pins);await search()
    }
    function showInfo(s){
      const box=$('kbView')
      const title=el('div','','kbRow')
      title.append(el('h3',s.title),el('span',keyName(s),'kbMeta'));box.replaceChildren(title)
      box.append(el('p',[s.artist,s.designer&&'谱师 '+s.designer,s.bpm&&s.bpm+' BPM',s.counts&&s.counts.total+' 判定'].filter(Boolean).join(' · ')))
      const links=el('div','','kbRow')
      if(s.url)links.append(link(s.url,s.source==='maj'?'Majdata Net':'DXRating'))
      if(s.playerUrl)links.append(link(s.playerUrl,s.transcription||'mai-notes'))
      if(s.scope)links.append(el('small',s.scope))
      box.append(links,el('p',s.tags.join(' · ')||'无社区标注'))
      if(s.maiTags?.length)box.append(el('small','mai-notes　'+s.maiTags.join(' · ')))
      return box
    }
    async function study(s,tag=tags[0]||'',index=0,at=undefined){
      const ticket=++sel
      const box=showInfo(s)
      if(!s.cached&&!s.player&&!s.majId){box.append(el('p','未找到谱面'));return}
      if(!s.cached&&!$('kbNetwork').checked){box.append(el('p','未找到谱面缓存，请允许在线读取并重试'));return}
      box.append(el('p','用 MiaCode 核对并定位…'))
      try{
        const req={id:s.id,tag,index,at}
        const r=await call('study',{...req,online:$('kbNetwork').checked})
        if(ticket!==sel||!valid())return
        if(!s.cached){s.cached=true;summary.cached++;stats()}
        showInfo(s);box.scrollTop=0
        const tabs=el('div','','kbRow kbTabs')
        for(const [k,n] of Object.entries(r.detected))tabs.append(button(k+' '+n,()=>study(s,k),tag===k?'kbOn':''))
        box.append(tabs)
        const bar=el('div','','kbRow kbBar')
        const selector=el('select');selector.setAttribute('aria-label','候选片段')
        if(r.candidates.length){
          r.candidates.forEach((m,i)=>selector.append(new Option('#'+(i+1)+'　'+(m.range?.[0]||when(m.start)),i)))
          selector.selectedIndex=at===undefined?r.index:-1
          selector.onchange=()=>study(s,tag,selector.selectedIndex)
          bar.append(selector)
        }
        const t=el('input');t.value=r.position||r.at;t.title=r.position?'转录谱小节:拍':'旧缓存时间（秒）'
        const go=button('定位',()=>study(s,tag,0,t.value),'secondary')
        const save=button('设为工程参考',async()=>{
          try{const x=await call('pin',req);if(valid()){pins(x.pins);say('已设置参考片段。注意：需要启用参考谱工程以让模型接收参考片段')}}catch(e){report(e)}
        },'primary')
        save.id='kbPin'
        bar.append(t,go,save);box.append(bar)
        box.append(el('p',r.scope+' · '+r.clock+' · 末物件 '+(r.lastPosition||when(r.last)),'kbCaption'))
        if(r.match)box.append(el('div',r.match.why,'kbReason'))
        if(r.warnings)box.append(el('p','MiaCode 解析提示 '+r.warnings+' 条，请对照源页面。','warning'))
        box.append(timingDiagram(r,el))
        const table=el('table');table.id='kbEvents'
        const head=el('tr')
        for(const name of [r.position?'小节:拍':'起点 / s','原格','动作','启动 → 结束'])head.append(el('th',name))
        table.append(head)
        for(const e of r.events){
          const row=el('tr')
          if(r.match&&e.t>=r.match.start-.0001&&e.t<=r.match.end+.0001)row.className='hit'
          for(const value of [e.position||e.t.toFixed(3),e.cell||(e.path||[]).join(' + ')||'·',e.k+' '+e.p,e.finish?e.begin+' → '+e.finish:e.end!==undefined?(e.move??e.t).toFixed(3)+' → '+e.end.toFixed(3):''])row.append(el('td',value))
          row.title='原谱第 '+e.line+' 行'
          table.append(row)
        }
        box.append(table)
      }catch(e){if(ticket===sel&&valid()){showInfo(s);box.append(el('p',e.message,'warning'))}}
    }
    async function search(offset=0){
      const id=++seq;sel++
      say('正在检索…')
      try{
        const req={tags:[...tags],source:$('kbSource').value,query:$('kbQuery').value,type:$('kbKind').value,
          difficulty:$('kbDiff').value,level:$('kbLevel').value,cachedOnly:$('kbCached').checked,online:$('kbNetwork').checked,offset}
        const r=await call('search',req)
        if(id!==seq||!valid())return
        page=offset
        const guide=$('kbConcept');guide.replaceChildren()
        for(const x of r.concepts){
          const line=el('div')
          line.append(el('strong',x.tag+'　'),document.createTextNode(x.observe||x.description||'检测到整谱标签，请打开片段核对具体位置'))
          if(x.caution)line.append(el('small','　'+x.caution))
          guide.append(line)
        }
        guide.hidden=!r.concepts.length
        const pager=$('kbPager'),list=$('kbList')
        list.replaceChildren()
        const back=button('‹',()=>search(page-12)),next=button('›',()=>search(page+12))
        back.disabled=!page;next.disabled=page+12>=r.total
        pager.replaceChildren(el('b',r.total+' 张'),el('div','','fill'),back,el('small',Math.floor(page/12)+1+' / '+Math.max(1,Math.ceil(r.total/12))),next)
        for(const entry of r.results){
          const b=button('',()=>{
            list.querySelector('.active')?.classList.remove('active');b.classList.add('active')
            study(entry,tags[0]||r.concepts[0]?.tag||'')
          },'kbEntry')
          b.append(el('b',entry.title),el('small',keyName(entry)+(entry.cached?'　已读':entry.player||entry.majId?'　可读取':'　目录')))
          list.append(b)
        }
        $('kbView').textContent='没有符合全部筛选条件的结果。可以取消难度或谱型限制。'
        if(r.results.length)list.firstChild.click()
        say(r.warnings.join(' '))
      }catch(e){if(id===seq)report(e)}
    }
    $('kbGo').onclick=()=>search()
    for(const id of ['kbQuery','kbLevel'])$(id).onkeydown=e=>{if(e.key==='Enter'){e.preventDefault();search()}}
    for(const id of ['kbSource','kbKind','kbDiff','kbCached'])$(id).onchange=()=>search()
    $('kbJoin').onchange=()=>{if(!$('kbJoin').checked){tags=tags.slice(0,1);chips();search()}}
    $('kbNetwork').onchange=()=>say('点击「查询」更新所有的自制谱标签')
    $('kbSync').onclick=async()=>{
      $('kbSync').disabled=true
      say('正在同步 DXRating 与 mai-notes 目录…')
      try{await call('refresh');if(valid())await init()}catch(e){report(e)}finally{if(valid())$('kbSync').disabled=false}
    }
    $('kbBring').onclick=()=>{
      seq++;sel++
      const box=$('kbView')
      box.innerHTML='<h3>导入本地转录</h3><p>仅选择你可使用的 UTF-8 maidata.txt 或 Simai 正文。将加入本机共享资料库。启用参考学习的工程可引用短片段。</p><input type="file" accept=".txt" id="kbFile"><label>难度槽<select id="kbSlot"><option value="5">Master</option><option value="6">Re:Master</option><option value="4">Expert</option><option value="3">Advanced</option><option value="2">Basic</option><option value="7">Original</option></select></label><label>人工标签（逗号分隔）<input id="kbManual"></label>'
      $('kbManual').value=tags.join(',')
      const save=button('解析并加入资料库',async()=>{
        const file=$('kbFile').files[0]
        if(!file||file.size>1200000)return say('请选择不超过 1.2 MB 的文本')
        try{
          save.disabled=true
          const row=await call('import',{raw:await file.text(),slot:Number($('kbSlot').value),tags:$('kbManual').value})
          if(!valid())return
          tags=row.tags;$('kbSource').value='local';$('kbKind').value='';$('kbDiff').value=row.difficulty
          $('kbQuery').value='';$('kbLevel').value=''
          await init()
        }catch(e){report(e)}finally{save.disabled=false}
      },'primary')
      box.append(save)
    }
    $('kbAudit').onclick=async()=>{
      seq++;sel++
      say('正在观察当前工程保存版…')
      try{
        const r=await call('audit')
        if(!valid())return
        const box=$('kbView');box.replaceChildren(el('h3','本谱观察 · v'+desk.revision))
        for(const [name,rows] of Object.entries(r.located)){
          box.append(el('p',name+' · 最多展示 12 处'))
          for(const item of rows)box.append(button(stamp(item.start)+'　'+item.why,()=>{modal.close();locate(item.start)},'kbEntry'))
        }
        say('仅作候选，不能当成创作任务完成度。')
      }catch(e){report(e)}
    }
    mountSegments({$,host,call,el,button,pins,when,link,timingDiagram,valid})
    try{await init()}catch(e){report(e)}
  }
}
