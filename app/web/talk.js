// 剪辑页右侧：上面是和 Agent 的对话，下面写意见：选中了什么、怎么改、不要动什么、想要的参数。
import {$,$$,api,esc,tc,toast} from './common.js'
import {openMenu,copy} from './menu.js'
import {spansOf,spansText,startOf} from './spans.js'
import {clamp,get,fmt} from './clips.js'

const STATUS={new:'等 Agent 读取',seen:'Agent 已读',done:''}
// 旧版本发出的意见带着范围，照原话显示。
const SCOPES={one:'只改这一处',check:'只改这一处，同类的也检查一下',all:'勾选的同类一起改'}
// 调参数：字段、名称、范围、步长。和 timeline.py 的字段一致。
const PARAMS={x:['水平位置',-1,1,.01],y:['垂直位置',-1,1,.01],scale:['大小',.05,4,.01],rotate:['旋转',-180,180,1],opacity:['不透明度',0,1,.01],
  size:['字号',.01,.3,.005],speed:['速度',.25,4,.05],volume:['音量',0,2,.05]}
const PARAMS_FOR={video:['x','y','scale','rotate','opacity','speed','volume'],image:['x','y','scale','rotate','opacity'],text:['x','y','size'],audio:['volume','speed']}
const MARK={rect:'框',arrow:'箭头'}
// 选中的片段多于 MOST 段时先列 FEW 段。
const MOST=8,FEW=6
// 回复里可能是片段编号的词。前后还连着字母、数字的不算，文件名里的也不算。
const WORD=/((?<![\w\\-])[A-Za-z][\w-]*(?![\w-]|\.\w))/

export const talkHtml=`<aside class="right"><div id="cutTalk"></div>
   <div id="cutWrite"><div class="fields"><div id="cutPicked"></div><button id="cutSame" class="flink" hidden></button>
     <textarea id="cutText" rows="3" maxlength="2000" aria-label="怎么改" placeholder="例如　主体往左移一点，避开字幕。Ctrl+Enter 发送"></textarea>
     <div class="row"><label for="cutKeep">不要动</label><input id="cutKeep" class="grow" maxlength="300" placeholder="配色、运镜、字幕位置…"></div>
     <details id="cutAdjust" hidden><summary>调参数</summary><div id="cutParams"></div><button id="cutReset" class="flink">恢复原值</button></details></div>
    <button class="primary" id="cutSend">发给 Agent</button></div></aside>`

// 内容没变就不动，返回换没换。换掉时键盘焦点还在原来那个按钮上，它没了就落到同一位置的下一个。
function redraw(box,html){
  if(box.html===html)return false
  const was=document.activeElement,i=$$('button',box).indexOf(was),same=i<0?'':was.outerHTML
  box.innerHTML=box.html=html
  if(i>=0){
    const all=$$('button',box)
    ;(all.find(b=>b.outerHTML===same)||all[Math.min(i,all.length-1)])?.focus({preventScroll:true})
  }
  return true
}

export function mountTalk(cut){
  const {id,v,now,clipById,allClips,kindOf,trackLabel,nameOf}=cut
  const talk=$('#cutTalk'),picks=$('#cutPicked'),same=$('#cutSame'),words=$('#cutText'),keeps=$('#cutKeep'),adjust=$('#cutAdjust'),params=$('#cutParams'),button=$('#cutSend')
  const r3=x=>Math.round(x*1000)/1000,span=r=>r.map(tc).join('～')
  // 浮标不在这几段里时，跳到最早那一段的开头。
  function visit(ids){
    const got=allClips().filter(x=>ids.includes(x.c.id)),t=now()
    if(got.length&&!got.some(x=>t>=x.a&&t<x.b))cut.seek(startOf([Math.min(...got.map(x=>x.a))],cut.fps))
  }

  // ---------- 已选列表 ----------
  let full=false
  function renderPicked(){
    const on=new Set(cut.sels),clips=allClips().filter(x=>on.has(x.c.id)),twice=new Map()
    for(const x of clips)twice.set(nameOf(x.c),twice.has(nameOf(x.c)))
    if(clips.length<=MOST)full=false
    const few=full||clips.length<=MOST?clips:clips.slice(0,FEW),when=x=>twice.get(nameOf(x.c))?' '+tc(x.a):''
    const chip=(kind,at,title,name,time='',lit='',more='')=>`<span class="chip${lit}" data-chip="${kind}" ${at} title="${esc(title)}"><button class="go"><span>${esc(name)}</span>${time}</button>${more}<button class="drop" aria-label="去掉 ${esc(name+time)}">✕</button></span>`
    const all=[
      ...few.map(x=>chip('clip',`data-id="${esc(x.c.id)}"`,`${x.c.id}　${nameOf(x.c)}　${x.t.id} ${trackLabel(x.t)}　${span([x.a,x.b])}`,nameOf(x.c),when(x),clips.length>1&&x.c.id===cut.focus?' on':'',cut.adjust[x.c.id]?'<small>已调</small>':'')),
      ...Object.keys(MARK).flatMap(k=>cut.marks.filter(m=>m.type===k).map(m=>chip(k,`data-n="${m.n}"`,tc(m.t)+' 的画面',MARK[k]+' '+m.n))),
      ...cut.ranges.map((r,i)=>chip('range',`data-i="${i}"`,'时间段　'+span(r),span(r)))
    ]
    const top=$('.chips',picks)?.scrollTop
    if(redraw(picks,all.length?`<div class="chips">${all.join('')}</div>`+(few.length<clips.length?`<button id="cutMore" class="flink">还有 ${clips.length-FEW} 段</button>`:'')+(all.length>1?'<button id="cutClear" class="flink">清空</button>':''):'')){
      fold()
      if(top&&all.length)$('.chips',picks).scrollTop=top
    }
    const alike=cut.sameAsFocus()
    same.hidden=alike.every(x=>on.has(x.c.id))
    if(!same.hidden)same.textContent='text' in alike[0].c?`全选这一轨的 ${alike.length} 段文字`:`全选同素材的 ${alike.length} 段`
    const lit=clips.find(x=>x.c.id===cut.focus)
    renderParams(lit&&clips.length>1?'　'+nameOf(lit.c)+when(lit):'')
  }
  // 三行放得下时，“还有 N 段”和“清空”接在后面。放不下就只让小块自己滚动，那两个留在外面，一直看得见。
  function fold(){
    const box=$('.chips',picks)
    if(!box)return
    picks.classList.add('tall')
    picks.classList.toggle('tall',box.scrollHeight>box.clientHeight)
  }
  addEventListener('resize',fold);cut.onLeave(()=>removeEventListener('resize',fold))
  picks.onclick=e=>{
    const b=e.target.closest('button')
    if(!b)return
    if(b.id==='cutClear')return cut.clearPicks()
    if(b.id==='cutMore'){full=true;return renderPicked()}
    const {chip:kind,id,n,i}=b.parentElement.dataset
    if(b.className==='drop')return kind==='clip'?cut.toggleClip(id):kind==='range'?cut.setRanges(cut.ranges.filter((_,k)=>k!==+i)):cut.dropMark(kind,+n)
    if(kind==='range')return cut.seek(startOf(cut.ranges[i],cut.fps))
    if(kind!=='clip')return cut.seek(cut.marks.find(m=>m.type===kind&&m.n===+n).t)
    visit([id]);cut.focusClip(id)
  }
  same.onclick=()=>cut.selectClips([...cut.sels,...cut.sameAsFocus().map(x=>x.c.id)])

  // ---------- 调参数 ----------
  function renderParams(name){
    const [t,c]=cut.focus?clipById(cut.focus):[]
    adjust.hidden=!c
    // 展开时在画面上拖是挪片段，不是画框，所以什么都没选时收起来，下次从头开始。
    if(!cut.focus)adjust.open=false
    if(!c)return
    const k=kindOf(t,c)
    $('summary',adjust).textContent='调参数'+name
    // 滑杆旁边就是数字框，用 Tab 只走数字框。
    // 控件没变就只更新数值，正在拖的滑杆和正在输的数字才不会断。原来的值超出范围时，把范围放宽到它。
    redraw(params,(k==='audio'?'':'<p class="muted">也可以在画面上拖动，拖四角改大小</p>')+PARAMS_FOR[k].map(p=>{
      const [label,lo,hi,step]=PARAMS[p],at=`min="${Math.min(lo,get(c,p))}" max="${Math.max(hi,get(c,p))}" step="${step}" data-k="${p}" aria-label="${label}`
      return `<label class="param"><span>${label}</span><input type="range" tabindex="-1" ${at}"><input type="number" ${at}数值"></label>`
    }).join(''))
    for(const el of $$('input',params))if(el.type==='range'||el!==document.activeElement)el.value=fmt(valueOf(c,el.dataset.k))
    $('#cutReset').disabled=!cut.adjust[c.id]
  }
  const valueOf=(c,k)=>cut.adjust[c.id]?.[k]??get(c,k)
  // 数字框空着，或者只输到“0.”“-”时读出来是空的，先不算。输完、离开时再把真正生效的数写回去。
  const settle=({target:el})=>{const [,c]=clipById(cut.focus);if(c)el.value=fmt(valueOf(c,el.dataset.k))}
  params.oninput=({target:el})=>{if(el.value!=='')cut.setParam(el.dataset.k,clamp(+el.value,+el.min,+el.max))}
  params.onchange=e=>{cut.endDrag();settle(e)}
  params.addEventListener('focusout',settle)
  adjust.ontoggle=()=>{
    cut.loadSprite();cut.draw()
    const box=adjust.parentElement
    if(adjust.open)box.scrollTop=Math.max(box.scrollTop,Math.min(adjust.offsetTop,adjust.offsetTop+adjust.offsetHeight-box.clientHeight))
  }
  $('#cutReset').onclick=cut.resetParams
  // 滑杆拖到一半按 Esc，这次调的不算。换上新的滑杆，手里的拖动才会断。
  function dropSlide(el){
    params.html=''
    cut.cancelDrag(`${cut.focus} ${el.dataset.k}`);renderPicked()
  }

  // ---------- 对话 ----------
  // rows 是 意见编号 → {el, done}，done 是看到过的回复时间。stuck 是停在最下面，有新内容时跟着走。
  const rows=new Map()
  let loaded=false,stuck=true,size=''
  const measure=()=>talk.clientHeight+' '+talk.scrollHeight
  const toEnd=()=>{talk.scrollTop=talk.scrollHeight;size=measure()}
  const check=()=>{stuck=talk.scrollHeight-talk.scrollTop-talk.clientHeight<8;size=measure()}
  // 高度变了带出来的滚动不是人翻的。
  talk.onscroll=()=>stuck&&size!==measure()?toEnd():check()
  const observer=new ResizeObserver(()=>{if(stuck)toEnd()})
  observer.observe(talk);cut.onLeave(()=>observer.disconnect())

  // 回复拆成一小段一小段，编号单独成一段。c3-c7 这样连着写的也拆开。
  const pieces=(text,here)=>text.split(WORD).flatMap((s,i)=>i%2&&!here.has(s)?s.split(/(-)/):s)
  const mentioned=(text,here)=>[...new Set(pieces(text,here).filter(s=>here.has(s)))]
  const named=()=>new Map(allClips().map(x=>[x.c.id,nameOf(x.c)]))
  const label=(x,c)=>x.refs?.[c]?.label||c
  // 旧意见的笔画没记时间和编号，编号按同类先后数。
  const marksOf=x=>{const n={rect:0,arrow:0};return (x.marks||[]).map(m=>({t:x.frame??x.t,n:++n[m.type],...m}))}
  const brief=(list,unit)=>list.length>3||new Set(list).size<list.length?`${list[0]} 等 ${list.length} ${unit}`:list.join('、')
  // 一项一块，放不下时整块换行。
  const bits=(list,gap)=>list.map((s,i)=>`<span>${esc(s)+(i<list.length-1?gap:'')}</span>`).join('')
  const where=x=>bits([brief((x.clips||[]).map(c=>label(x,c)),'段'),brief(marksOf(x).map(m=>MARK[m.type]+' '+m.n),'笔'),
    spansOf(x).length?spansText(spansOf(x)):x.t!=null&&tc(x.t),`第 ${x.step} 步`].filter(Boolean),'　')
  const changed=(x,w)=>esc(label(x,w.clip))+'：'+bits(Object.entries(w.set).map(([k,val])=>`${PARAMS[k]?.[0]||k} ${w.was?.[k]==null?'':fmt(w.was[k])+'→'}${fmt(val)}`),'，')
  // 编号是按钮，浏览器会在它后面断行，把跟着的标点和它包在一起，标点才不会落到行首。
  function noteHtml(x,here){
    const said=x.text||x.kind,facts=[x.keep&&esc('不要动：'+x.keep),...(x.wants||(x.want?[x.want]:[])).map(w=>changed(x,w)),
      x.scope&&esc((SCOPES[x.scope]||x.scope)+(x.also?.length?'：'+x.also.join('、'):'')),x.under?.length&&esc('框里有 '+x.under.map(c=>label(x,c)).join('、'))].filter(Boolean)
    const ids=mentioned(x.reply||'',here),status=x.origin==='审片'?'审片时记的':STATUS[x.status]
    return `<div class="say me"><b>你</b>${said?`<p>${esc(said)}</p>`:''}${facts.map(f=>`<p class="facts">${f}</p>`).join('')}
      <button class="flink" data-jump="${esc(x.id)}">${where(x)}</button>${status?` <small>${status}</small>`:''}</div>`+
      (x.reply?`<div class="say agent"><b>Agent</b><p>${pieces(x.reply,here).map(s=>here.has(s)?`<button class="flink" data-ref="${esc(s)}" title="${esc(here.get(s))}">${esc(s)}</button>`:esc(s)).join('').replace(/(<button[^>]*>[^<]*<\/button>)([，。、；：！？）」』”,.;:!?)])/g,'<span>$1$2</span>')}</p>
      ${ids.length>1?`<button class="flink" data-pick="${esc(x.id)}">选中这 ${ids.length} 段</button> `:''}${x.done_step!=null?`<button class="flink" data-done="${x.done_step}">第 ${x.done_step} 步</button>`:''}</div>`:'')
  }
  // 换步骤、出新的渲染进度时都会调。只重写变了的那几条，选着的字和滚动位置才留得住。
  function renderTalk(){
    const list=cut.notes,here=named(),fresh=[]
    if(rows.size>list.length){rows.clear();loaded=false}
    if(!rows.size)talk.innerHTML=list.length?'':'<p class="muted">还没有意见。看到要改的地方就停下来，点中片段或在画面上拖个框，写一句发给 Agent。不选也能发。</p>'
    // 翻上去看旧的时，最上面看得见的那一条留在原处。
    const held=stuck?null:[...rows.values()].find(r=>r.el.offsetTop+r.el.offsetHeight>talk.scrollTop)?.el,from=held?.offsetTop
    for(const x of list){
      let r=rows.get(x.id)
      if(!r){
        rows.set(x.id,r={el:document.createElement('article')})
        r.el.className='note';r.el.dataset.note=x.id;talk.append(r.el)
      }
      redraw(r.el,noteHtml(x,here))
      if(loaded&&x.reply&&r.done!==x.done)fresh.push(x)
      r.done=x.done
    }
    loaded=true
    if(stuck)toEnd()
    else if(held)talk.scrollTop+=held.offsetTop-from
    for(const x of fresh)flash(rows.get(x.id).el,'fresh')
    // Agent 常用同一句话回复几条意见，看得见其中一条就不用再提示。
    const seen=fresh.filter(x=>inView(rows.get(x.id).el)).map(x=>x.reply),missed=fresh.filter(x=>!seen.includes(x.reply)).sort((a,b)=>a.done.localeCompare(b.done))
    if(missed.length){
      const s=missed.at(-1).reply.replace(/\s+/g,' '),several=missed.some(x=>x.reply!==missed[0].reply)
      toast('Agent 回复了'+(several?` ${missed.length} 条意见，最后一条：`:'　')+(s.length>60?s.slice(0,60)+'…':s),6000)
    }
  }
  // 回复露出来一行以上，也没被放大看或对话框盖住。
  function inView(el){
    const a=$('.agent',el).getBoundingClientRect(),b=talk.getBoundingClientRect(),y=Math.max(a.top,b.top)+24
    return y<=Math.min(a.bottom,b.bottom)&&talk.contains(document.elementFromPoint(a.left+a.width/2,y-12))
  }
  function flash(el,name){el.classList.remove(name);void el.offsetWidth;el.classList.add(name)}
  talk.onanimationend=e=>e.target.classList.remove('fresh','lit')
  function reveal(el){
    const top=el.offsetTop,end=top+el.offsetHeight
    if(top<talk.scrollTop||el.offsetHeight>talk.clientHeight)talk.scrollTop=top
    else if(end>talk.scrollTop+talk.clientHeight)talk.scrollTop=end-talk.clientHeight
    check()
  }
  const note=k=>cut.notes.find(n=>n.id===k)
  talk.onclick=e=>{
    const d=e.target.closest('button')?.dataset
    if(!d)return
    if(d.jump)return jump(note(d.jump))
    if(d.done)return cut.choose(+d.done)
    const ids=d.ref?[d.ref]:mentioned(note(d.pick).reply,named())
    visit(ids);cut.selectClips(ids)
  }
  // 回到写这条意见的那一刻。正写着别的意见时只跳过去看，不动已经选好的东西。
  async function jump(x){
    const writing=drafting(),spans=spansOf(x),look=x.frame??x.t,el=rows.get(x.id)?.el
    if(el){reveal(el);flash(el,'lit')}
    v.pause()
    await cut.choose(x.step)
    if(cut.closed||cut.shown!==x.step)return
    // 只记了时间段时，t 是时间段的起点，要落进那一帧里面。
    if(look!=null)cut.seek(x.frame==null&&spans.length?startOf(spans[0],cut.fps):look)
    cut.old=marksOf(x)
    if(!writing)cut.edit(()=>{cut.setRanges(spans);cut.selectClips((x.clips||[]).filter(c=>clipById(c)[1]))})
    cut.draw()
  }
  const noteMenu=(e,x)=>openMenu(e,[{label:'看这里',run:()=>jump(x)},{label:'复制意见',run:()=>copy(x.text||x.kind||$$('.facts',rows.get(x.id).el).map(e=>e.innerText).join('\n'))}])
  talk.oncontextmenu=e=>{
    const el=e.target.closest('.note')
    if(el&&!String(getSelection()).trim())noteMenu(e,note(el.dataset.note))
  }

  // ---------- 发送 ----------
  let sending=null,sentAt=-1e3
  const send=()=>sending??=post().finally(()=>{sending=null;button.removeAttribute('aria-disabled')})
  async function post(){
    // 刚回到这一页、时间线还没读到时，选好的片段还没放回来。
    if(!cut.tl)return
    const typed=[words.value,keeps.value],[text,keep]=typed.map(s=>s.trim())
    // 对比上一步时，那一步里没有的片段不在列表上，也就不发。
    const clips=cut.sels.filter(c=>clipById(c)[1]),marks=cut.marks,wants=clips.filter(c=>cut.adjust[c]).map(clip=>({clip,set:cut.adjust[clip]}))
    if(!text&&!keep&&!wants.length){
      // 连按两下，后一下正好在发完之后，就不提示了。
      if(performance.now()-sentAt>800)toast('写一句要改什么')
      return
    }
    // 选了一段时间写 t 和 end，选了几段写 ranges；frame 是选了时间段、又有片段或框和箭头时，画面停的那一刻。
    const spans=cut.ranges.map(r=>r.map(r3)),one=spans.length===1,look=marks[0]?.t??r3(now()),sent=cut.outgoing()
    button.setAttribute('aria-disabled',true)
    try{
      await api('/api/timeline/note',{id,step:cut.viewing??cut.shown,t:spans.length?spans[0][0]:look,end:one?spans[0][1]:undefined,ranges:spans.length>1?spans:undefined,
        frame:spans.length&&(marks.length||clips.length)?look:undefined,text,keep:keep||undefined,
        marks:marks.length?marks:undefined,clips:clips.length?clips:undefined,wants:wants.length?wants:undefined})
      sentAt=performance.now()
      const away=!cut.info.paused&&(cut.info.agent_idle==null||cut.info.agent_idle>90)
      toast(cut.info.paused?'已记下。写完意见后点「让 Agent 继续」':away?'已记下。Agent 现在没在剪，去对它说一句「看一下 INKing Studio 里的新意见」':'已发给 Agent，它下一次调用工具时会收到',away?9000:3500)
      if(cut.closed)return
      // 等结果的时候人可能接着写了，只清掉发出去的那些。
      ;[words,keeps].forEach((el,i)=>{if(typed[i]&&el.value.startsWith(typed[i]))el.value=el.value.slice(typed[i].length).trimStart()})
      cut.old=[];sent();keepDraft()
      stuck=true;toEnd()
      cut.poll()
    }catch(e){toast(e.message)}
  }
  button.onclick=send
  $('#cutWrite').onkeydown=e=>{if(e.key==='Enter'&&e.ctrlKey&&!e.isComposing){e.preventDefault();send()}}
  // 写到一半：有字、画了框或箭头、调过参数。这时画面不自动换到新的一步。
  const drafting=()=>!!(words.value.trim()||keeps.value.trim()||cut.marks.length||cut.tuned())
  // 有没发出的内容时，不让窗口自动跳到别的工程。
  const busyWriting=()=>drafting()||cut.sels.length>1

  // ---------- 没发出去的 ----------
  // 写着的时候每秒看一次，变了就存，离开这一页、换工程、关掉窗口时再存一次。
  // 回来停在原来那一步、那一刻接着写，发出去就清掉。
  // stored 是这个窗口上次存的那份，没变就不再存。不然另一个窗口里发出去、清掉了的，这边一离开又存回去。
  let stored='{}',at=0,saving=Promise.resolve()
  function takeDraft(d){
    stored=JSON.stringify(d);words.value=d.text;keeps.value=d.keep
    cut.following=d.following;cut.back=d.step;cut.want=d.t;cut.unpack(d)
  }
  // 只点中了一段不算，在时间线上单击一下就会选中。返回的是存好没有，一次存完再存下一次。
  // live 是还在写着，片子正播着就不记播到哪儿，不然每秒都要存。
  function keepDraft(live){
    if(live!==true||v.paused)at=now()
    const hand=cut.pack(),[sels,,ranges]=hand.picked,any=drafting()||sels.length>1||ranges.length>0
    const body=JSON.stringify(any?{step:cut.shown??cut.back,t:at,following:cut.following,text:words.value,keep:keeps.value,...hand}:{})
    if(body!==stored){
      stored=body
      // 关窗口时页面不等结果就没了，keepalive 才送得到。
      saving=saving.then(()=>fetch('/api/state/cut-'+id,{method:'POST',keepalive:true,headers:{'Content-Type':'application/json','X-Studio':'INK'},body}))
        .then(r=>{if(!r.ok)throw 0}).catch(()=>{stored='';toast('没发出去的意见没能存下来，请检查本机服务')})
    }
    return saving
  }

  // 放大看和全屏时右栏被盖着，先退出来，写了什么才看得见。全屏没退完，焦点也进不了输入框。
  async function enter(box){
    if(document.fullscreenElement)await document.exitFullscreen().catch(()=>{})
    if($('.center').classList.contains('focus'))$('#cutFocus').click()
    box.focus()
  }
  // 剪辑由 Agent 动手，所以常用的剪辑键和右键菜单都是替人把话写好，看过再发。
  // 照打字的方式填进去，在输入框里按 Ctrl+Z 才退得回来。
  async function draft(text,caret=false,box=words){
    await enter(box)
    // 怎么改里已经有这句就不再写；不要动按顿号分开看，不然有了 c12 就写不进 c1。
    const had=box.value.trimEnd(),there=box===words?had:had.split('、')
    box.setSelectionRange(had.length,box.value.length)
    if(text&&!there.includes(text))document.execCommand('insertText',false,had?(box===words?'\n':'、')+text:text)
    if(!caret)toast('写好了，按 Ctrl+Enter 发给 Agent')
  }
  const target=()=>{const n=cut.picked().length;return n>1?`选中的 ${n} 段`:'这一段'}
  // 没选片段时，切开和裁掉指的是浮标下面的主轨片段。
  function underHead(){
    const t=now(),hit=x=>x.a<=t+1e-6&&t<x.b
    if(!cut.picked().some(hit)){
      const got=allClips().filter(hit),x=got.find(x=>x.t.main)||got[0]
      if(!x){toast('浮标下面没有片段');return false}
      cut.selectClip(x.c.id)
    }
    return true
  }
  const ask={
    note(){enter(words)},
    remove(){
      // 对比上一步时，选中的可能是只有新一步才有的片段。
      if(!cut.picked().length)return toast(cut.sels.length?'选中的片段不在这一步里，按 V 回到新的一步':'先选中要删的片段')
      draft(`把${target()}删掉`)
    },
    split(){if(underHead())draft(`在 ${tc(now())} 这里切开${target()}`)},
    left(){if(underHead())draft(`把${target()}在 ${tc(now())} 之前的部分删掉`)},
    right(){if(underHead())draft(`把${target()}在 ${tc(now())} 之后的部分删掉`)},
    swap(){draft(`把${target()}换成别的素材：`,true)},
    words(){draft('文字改成：',true)},
    // 写编号和名字，之后又选了别的也不会指错。写进去的从选中里去掉，不然又是只改它，又是别动它。
    // back 为真时，选中的是点右键带出来的，写完退回原来选好的。
    keep(back){
      const got=cut.picked(),had=keeps.value.split('、').map(s=>s.trim().split(' ')[0]),fresh=got.filter(x=>!had.includes(x.c.id))
      // 菜单开着的时候，这一段可能正好被删掉。
      if(!got.length)return toast('选中的片段已经不在这一步里了')
      const short=s=>{const a=[...s];return a.length>20?a.slice(0,19).join('')+'…':s},room=keeps.maxLength-keeps.value.length-1
      const text=[x=>x.c.id+' '+short(nameOf(x.c)),x=>x.c.id].map(f=>fresh.map(f).join('、')).find(s=>s.length<=room)
      const full=text==null&&fresh.length
      if(back)cut.undo();else if(!full)cut.selectClips(cut.sels.filter(c=>!got.some(x=>x.c.id===c)))
      if(full){enter(keeps);return toast('段数太多，写不下编号，在「不要动」里写一句就行')}
      draft(text||'',false,keeps)
    }
  }
  Object.assign(cut,{renderPicked,renderTalk,dropSlide,drafting,busyWriting,takeDraft,keepDraft,sending:()=>sending,ask,jump,noteMenu})
}
