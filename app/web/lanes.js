// 剪辑页的时间线：画轨道和片段，拖浮标、选时间段、框选，预览轴，时间线上的右键菜单。缩放、滚动和吸附在 rail.js。
import {$,$$,api,esc,enc,tc,media} from './common.js'
import {openMenu,reveal} from './menu.js'
import {viewport} from './rail.js'
import {pref,keep} from './prefs.js'
import {spansOf,spanAt,spanPicker,bars} from './spans.js'
import {clamp,length,rowsOf,within,reach,nearest} from './clips.js'

export const lanesHtml=`<section class="timeline"><div class="row"><strong>时间线</strong><span class="spacer"></span>
   <button id="cutSnap" title="拖浮标、选时间段时贴住剪接点 N">吸附</button><button id="cutAxis" title="鼠标划过时间线就看到那一刻的画面，不挪动浮标 S">预览轴</button><button id="cutKeys" title="快捷键 F1">快捷键</button>
   <button id="cutOut" title="缩小时间尺度 Ctrl+-">−</button><input id="cutScale" type="range" tabindex="-1" min="0" max="100" step="1" value="0" aria-label="时间尺度" title="时间尺度　Ctrl+滚轮"><button id="cutIn" title="放大时间尺度 Ctrl+=">＋</button><button id="cutFit" title="整条片子铺满窗口 Shift+Z">适应</button></div>
   <div id="rail"><div id="lanes"></div></div></section>`

export function mountLanes(cut){
  const {id,v,lanes,canvas,now,clipById,allClips,kindOf,trackLabel,nameOf,flag}=cut
  const thumbs=new Map()
  const rail=$('#rail'),view=viewport(rail,lanes,{dur:()=>cut.dur,fps:()=>cut.fps,changed:()=>{$('#cutScale').value=view?.level??0}})
  // 框选的途中先描边，还没算选中，这时给 ids。
  const showSel=(ids=cut.sels)=>{const on=new Set(ids);lanes.querySelectorAll('.clip[data-clip]').forEach(el=>el.classList.toggle('sel',on.has(el.dataset.clip)))}

  const pct=t=>clamp(t/Math.max(cut.dur,.001)*100,0,100)
  function drawLanes(){
    if(!cut.tl)return
    const color={video:2,image:2,audio:1,text:3}
    const marksHtml=(cut.tl.markers||[]).map(k=>`<i class="cutMark" style="left:${pct(k.at)}%" title="${esc(k.label)}　${tc(k.at)}"></i>`).join('')
    let firstAudio=true
    const rows=rowsOf(cut.tl).map(t=>{
      const cls=t.main?' main':t.kind==='audio'?(firstAudio?(firstAudio=false,' audio first'):' audio'):''
      return `<div class="lane${cls}" data-track="${esc(t.id)}"><div class="trackname" title="${esc(t.id+' '+trackLabel(t))}">${esc(t.name||t.id)} <small>${trackLabel(t)}</small>${t.hidden?' · 隐藏':''}${t.muted?' · 静音':''}</div>${t.clips.map(c=>{
        const a=pct(c.at),w=pct(c.at+length(c))-a,ch=cut.change.marks.get(c.id),k=kindOf(t,c)
        return `<div class="clip c${color[k]}${ch?' chg':''}${c.transition?' tr':''}${cut.sels.includes(c.id)?' sel':''}${k==='video'||k==='image'?' film':''}" data-clip="${esc(c.id)}" data-t="${c.at}" title="${esc(c.id+'　'+nameOf(c))}　${tc(c.at)}–${tc(c.at+length(c))}${c.transition?'　转场 '+esc(c.transition.type):''}" style="left:${a}%;width:max(${w}%,3px)"><span>${esc(nameOf(c))}</span></div>`}).join('')}</div>`}).join('')
    const pins=cut.notes.filter(x=>x.t!=null).flatMap(x=>(spansOf(x).length?spansOf(x):[[x.t]]).map(([a,b])=>`<div class="clip c4${x.status==='done'?' done':''}" data-t="${a}" data-note="${esc(x.id)}" title="${esc(x.id+'　'+(x.text||x.kind||(x.keep?'不要动：'+x.keep:'调参数')))}" style="left:${pct(a)}%;width:max(${b?pct(b)-pct(a):.4}%,4px)"></div>`)).join('')
    lanes.innerHTML=`<div id="ruler"><b class="corner"></b><div class="spans"></div>${marksHtml}</div>${rows}${pins?`<div class="lane"><div class="trackname">意见</div>${pins}</div>`:''}<div id="timeSelection" class="spans" hidden></div><div id="peek" hidden></div><div id="playhead"></div>`
    view.layout();showRange();cut.sync();loadThumbs()
  }
  // 视频和图片片段用素材开头的一帧当缩略图，按素材和入点缓存，换步骤不重取。
  let thumbQueue=[],thumbBusy=0
  function loadThumbs(){
    thumbQueue=[]
    for(const el of lanes.querySelectorAll('.clip.film')){
      const [,c]=clipById(el.dataset.clip),key=c.media+'|'+c.in+'|'+JSON.stringify(c.crop||0)
      if(thumbs.has(key)){if(thumbs.get(key))el.style.backgroundImage=`url("${thumbs.get(key)}")`;continue}
      thumbQueue.push([el,c,key])
    }
    for(let i=thumbBusy;i<2;i++)nextThumb()
  }
  function nextThumb(){
    const job=thumbQueue.shift()
    if(!job||cut.closed)return
    const [el,c,key]=job,n=cut.viewing
    thumbBusy++
    api(`/api/timeline/clip_frame?id=${enc(id)}&step=${n}&clip=${enc(c.id)}&width=160`).then(r=>{thumbs.set(key,media(r.path));el.style.backgroundImage=`url("${media(r.path)}")`}).catch(()=>thumbs.set(key,''))
      .finally(()=>{thumbBusy--;nextThumb()})
  }
  function showRange(){
    const html=bars(cut.ranges,pct)
    for(const el of $$('.spans',lanes)){el.hidden=!cut.ranges.length;el.innerHTML=html}
  }

  // 预览轴：鼠标划过时间线时看那一刻的画面，移开就回到浮标的位置。
  let axis=pref('cut.axis',false),snapping=pref('cut.snap',true)
  // 指针指着的那一帧，时间落在帧里面：帧号、画面和发给 Agent 的时间才是同一帧。
  const inFrame=t=>(Math.floor(t*cut.fps+1e-6)+.22)/cut.fps
  function peekAt(x){
    if(!v.paused||cut.want!=null||cut.scrubbing||cut.jog.on||v.readyState<1)return
    if(cut.peek==null)cut.rest=now()
    cut.peek=clamp(inFrame(view.timeAt(x)),0,Math.max(0,(v.duration||cut.dur)-.001))
    const el=$('#peek',lanes)
    el.hidden=false;el.style.left=cut.peek/Math.max(cut.dur,.001)*100+'%'
    canvas.style.visibility='hidden';flag('peek','预览 '+tc(cut.peek))
    cut.seekTo(cut.peek)
  }
  function unpeek(){
    if(cut.peek==null)return
    cut.peek=null;cut.seekTo(cut.rest)
    const el=$('#peek',lanes)
    if(el)el.hidden=true
    canvas.style.visibility='';flag('peek','')
  }
  function switches(){
    $('#cutAxis').classList.toggle('on',axis);$('#cutSnap').classList.toggle('on',snapping)
    $('#cutAxis').setAttribute('aria-pressed',axis);$('#cutSnap').setAttribute('aria-pressed',snapping)
  }
  const flipAxis=()=>{axis=!axis;if(!axis)unpeek();switches();keep({'cut.axis':axis})},flipSnap=()=>{snapping=!snapping;switches();keep({'cut.snap':snapping})}
  const snap=(t,free)=>snapping&&!free?view.snap(t,[0,cut.dur,...allClips().flatMap(x=>[x.a,x.b])]):t

  // 按住 Shift 从哪里选起：高亮的那一段，它很长时算在里面离浮标最近的地方。没有高亮的就是浮标，算在 row 这条轨道上。
  function anchor(row){
    const [t,c]=cut.focus?clipById(cut.focus):[]
    return c?{t:within(c,now()),row:rowsOf(cut.tl).indexOf(t),id:c.id}:{t:now(),row}
  }
  // 从 from 选到 to 是哪些片段。keep 为真时原来选中的也留着。
  const reachTo=(from,to,keep)=>[...new Set([...(keep?cut.sels:[]),...reach(rowsOf(cut.tl),from,to)])]
  // 选中 ids。从高亮的那一段选起的，高亮的还是它，接着按 Shift 点别处就重新拉；别的就高亮 near 里离 p 最近的一段。
  const take=(ids,p,near=ids)=>cut.selectClips(ids,p.id??nearest(rowsOf(cut.tl),near,p))
  // 选到 cid 这一段，t 是点在它的哪一刻。
  function reachClip(cid,keep,t=now()){
    const [track,c]=clipById(cid),row=rowsOf(cut.tl).indexOf(track),from=anchor(row)
    take(reachTo(from,{t:within(c,t),row},keep),from)
  }
  // 指针在第几条轨道，不在轨道上就取最近的一条。次序和 rowsOf 一样。
  function rowAt(y){
    const far=$$('.lane[data-track]',lanes).map(el=>{const r=el.getBoundingClientRect();return Math.max(r.top-y,y-r.bottom,0)})
    return Math.max(0,far.indexOf(Math.min(...far)))
  }
  const picker=spanPicker()

  // 时间线：拖浮标逐帧看；在刻度上拖是选时间段，在轨道上拖是框选片段；点片段选中并跳过去，点意见跳到那条意见。
  // 单击一下就取消时间段，点在哪儿都一样；拖浮标不影响时间段。
  // 按住 Shift 是从上一个位置选到这里。按住 Ctrl 是加减：没选的加上，选了的去掉。两个键一起按，同 Shift，原来选的也留着。
  // 按着这两个键不挪浮标，浮标也不挡着它下面的东西。
  lanes.onpointerdown=e=>{
    unpeek()
    if(e.button||e.target.closest('.trackname,.corner'))return
    const {ctrlKey:ctrl,shiftKey:shift}=e,onHead=e.target.id==='playhead',head=onHead&&!ctrl&&!shift,time=m=>view.timeAt(m.clientX)
    // 按在浮标上又没拖动，等于点它下面的东西。
    const hit=onHead?document.elementsFromPoint(e.clientX,e.clientY).find(x=>x!==e.target):e.target
    const from=now(),onRuler=!!hit.closest('#ruler'),cid=hit.dataset.clip,at={t:time(e),row:rowAt(e.clientY)},t0=head?at.t:snap(at.t,e.altKey),drag='拖动 '+e.timeStamp
    // 不是拖浮标时三样里有一样：在刻度上选时间段，按住 Shift 选片段，框选片段。
    const ranges=onRuler&&!head?picker.press(e,cut.ranges,t0,[cut.headEdge(-1),cut.headEdge(1)]):null,start=!onRuler&&shift?anchor(at.row):null
    const click=()=>{
      const note=hit.dataset.note
      if(note)return cut.jump(cut.notes.find(n=>n.id===note))
      if(shift){
        if(ranges){cut.setRanges(ranges(t0));picker.done(cut.ranges)}
        else if(cid)reachClip(cid,ctrl,at.t)
        else take(reachTo(start,at,ctrl),start)
      }else if(ctrl){
        const i=onRuler?spanAt(cut.ranges,at.t):-1
        if(cid)cut.toggleClip(cid)
        else if(i>=0)cut.setRanges(cut.ranges.filter((_,k)=>k!==i))
      }else cut.edit(()=>{
        cut.old=[];cut.dropRange();cut.seek(inFrame(at.t))
        if(cid)cut.selectClip(cid)
        else if(!onRuler)cut.selectClip(null)
      })
    }
    // 片段边拖边描边，松手才算选中。got 是到这会儿选中的，fresh 是其中新框进来的。
    const had=ctrl?cut.sels:[],was=new Set(had)
    let got=had,fresh=[],moved=false,last=e
    const frame=head||ranges||start?null:view.marquee(e,ids=>{
      const on=new Set(ids)
      fresh=ids.filter(x=>!was.has(x));showSel(got=[...had.filter(x=>!on.has(x)),...fresh])
    },()=>take(got,at,fresh))
    // 拖浮标、拖出时间段，或者按住 Shift 拖着选片段。
    const go=()=>{
      if(head){cut.scrubbing=true;cut.seek((Math.round(snap(clamp(from+time(last)-t0,0,cut.dur),last.altKey)*cut.fps)+.22)/cut.fps);cut.sync()}
      else if(ranges)cut.setRanges(ranges(snap(time(last),last.altKey)),drag)
      else showSel(got=reachTo(start,{t:time(last),row:rowAt(last.clientY)},ctrl))
    }
    const edge=frame||view.follow(go,!!start)
    lanes.setPointerCapture(e.pointerId)
    lanes.onpointermove=m=>{
      moved||=Math.abs(m.clientX-e.clientX)>3||!!(frame||start)&&Math.abs(m.clientY-e.clientY)>3
      if(!moved)return
      last=m;edge.move(m)
      if(!frame)go()
    }
    const over=()=>{lanes.onpointermove=lanes.onpointerup=lanes.onpointercancel=lanes.onlostpointercapture=cut.cancel=null;cut.scrubbing=false}
    // 拖到一半按 Esc：浮标、时间段和选中的都回到拖之前。
    cut.cancel=()=>{
      over();edge.stop();cut.cancelDrag(drag);showSel()
      if(head&&moved)cut.seek(from)
    }
    // 切走窗口时只有 lostpointercapture，正常松手时它在 pointerup 后面。
    lanes.onpointerup=lanes.onpointercancel=lanes.onlostpointercapture=m=>{
      over()
      if(!moved){if(m.type==='pointerup')click();return}
      if(frame)return frame.end()
      edge.stop()
      if(head){if(!v.seeking)cut.settle()}
      else if(ranges){cut.setRanges(cut.ranges);picker.done(cut.ranges)}
      else take(got,start)
    }
  }
  // 指着滚动条时不算在看时间线。
  rail.addEventListener('pointermove',e=>{
    if(!axis||e.buttons||e.target.closest('.trackname,.corner'))return
    const r=rail.getBoundingClientRect()
    if(e.clientX-r.left<rail.clientWidth&&e.clientY-r.top<rail.clientHeight)peekAt(e.clientX);else unpeek()
  })
  rail.addEventListener('pointerleave',unpeek)

  let tall=pref('cut.tall',1)
  rail.style.setProperty('--tall',tall)
  const height=k=>{tall=clamp(tall*k,.8,2.4);rail.style.setProperty('--tall',tall);keep({'cut.tall':tall})}
  $('#cutSnap').onclick=flipSnap;$('#cutAxis').onclick=flipAxis
  $('#cutIn').onclick=()=>view.zoom(1.5);$('#cutOut').onclick=()=>view.zoom(1/1.5);$('#cutFit').onclick=()=>view.fit()
  $('#cutScale').oninput=e=>{view.level=+e.target.value}
  switches()

  function clipMenu(e,cid){
    // 点在选好的几段里时换它高亮，“全选同素材”才是按点中的这一段算。
    const other=!cut.sels.includes(cid)
    if(other)cut.selectClip(cid);else if(cut.focus!==cid)cut.focusClip(cid)
    const [t,c]=clipById(cid),n=cut.picked().length,one=n===1,text='text' in c,at=now(),inside=c.at<at&&at<c.at+length(c)
    const same=cut.sameAsFocus(),src=text?null:cut.tl.media[c.media]?.path
    openMenu(e,[
      one?c.id+' · '+nameOf(c):`选中了 ${n} 段`,
      {label:'写意见',key:'M',run:cut.ask.note},
      {label:'请 Agent 删掉',key:'Del',run:cut.ask.remove},
      one&&inside?{label:'请 Agent 在浮标处切开',key:'Ctrl+B',run:cut.ask.split}:undefined,
      text?one?{label:'请 Agent 改文字',run:cut.ask.words}:undefined:{label:'请 Agent 换素材',run:cut.ask.swap},
      {label:'这里不要再改',run:()=>cut.ask.keep(other)},null,
      {label:one?'循环播放这一段':'循环播放这几段',run:cut.playPicked},
      {label:'定成时间段',key:'Shift+X',run:cut.rangeOfPicked},
      same.some(x=>!cut.sels.includes(x.c.id))?{label:text?`全选这一轨的 ${same.length} 段文字`:`全选同素材的 ${same.length} 段`,run:()=>cut.selectClips([...cut.sels,...same.map(x=>x.c.id)])}:undefined,
      {label:'选中这条轨道的片段',run:()=>cut.selectClips(t.clips.map(x=>x.id))},null,
      one&&src?{label:'在文件夹中显示素材',run:()=>reveal(src)}:undefined,
      {label:'复制片段信息',key:'Ctrl+C',run:cut.copyPicked}
    ])
  }
  rail.oncontextmenu=e=>{
    unpeek()
    if(!cut.tl)return e.preventDefault()
    const under=e.target.id==='playhead'?document.elementsFromPoint(e.clientX,e.clientY).find(x=>x!==e.target):e.target
    const cid=under.dataset.clip,note=cut.notes.find(n=>n.id===under.dataset.note),name=under.closest('.trackname')?.parentElement.dataset.track
    if(cid)return clipMenu(e,cid)
    if(note)return cut.noteMenu(e,note)
    if(name){const t=cut.tl.tracks.find(t=>t.id===name);return openMenu(e,[{label:'选中这条轨道的片段',off:!t.clips.length,run:()=>cut.selectClips(t.clips.map(x=>x.id))},null,{label:'轨道加高',key:'Ctrl+Alt+=',run:()=>height(1.2)},{label:'轨道变矮',key:'Ctrl+Alt+-',run:()=>height(1/1.2)}])}
    const t=snap(view.timeAt(e.clientX)),n=cut.ranges.length,on=spanAt(cut.ranges,view.timeAt(e.clientX)),these=n>1?`这 ${n} 段时间`:'这段时间'
    openMenu(e,[
      ...(n?[{label:`给${these}写意见`,key:'M',run:cut.ask.note},{label:cut.looping?'停止循环':`循环播放${these}`,key:'Shift+L',run:cut.toggleLoop},
        {label:`选中${these}里的片段`,run:()=>cut.selectClips(allClips().filter(x=>cut.ranges.some(([a,b])=>x.a<b-1e-6&&x.b>a+1e-6)).map(x=>x.c.id))},
        n>1&&on>=0?{label:'只去掉这一段时间',run:()=>cut.setRanges(cut.ranges.filter((_,i)=>i!==on))}:undefined,
        {label:n>1?'取消全部时间段':'取消时间段',key:'Alt+X',run:cut.dropRange},null]:[]),
      {label:'时间段从这里开始',key:'I',run:()=>cut.rangeFrom(t)},{label:'时间段到这里结束',key:'O',run:()=>cut.rangeTo(t)},
      n&&on<0?{label:'从这里再加一段时间',key:'Ctrl+I',run:()=>cut.rangeFrom(t,true)}:undefined,null,
      {label:'选中全部片段',key:'Ctrl+A',run:()=>cut.selectClips(allClips().map(x=>x.c.id))},null,
      {label:'整条片子铺满窗口',key:'Shift+Z',run:view.fit},{label:'吸附',key:'N',on:snapping,run:flipSnap},{label:'预览轴',key:'S',on:axis,run:flipAxis}
    ])
  }
  cut.onLeave(()=>view.close())
  Object.assign(cut,{showSel,showRange,view,unpeek,drawLanes,height,flipSnap,flipAxis,reachClip})
}
