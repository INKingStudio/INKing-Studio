// 剪辑页里选中了什么：片段、时间段、画的框和箭头、调过的参数。改它们只走这里的函数，撤销才记得住。
// cut.sels 是选中的片段编号，cut.focus 是其中高亮的一段，调参数和“全选同素材”对它生效。
// cut.ranges 是按先后排好、互不重叠的时间段。cut.marks 每笔带自己的时间 t 和编号 n。cut.adjust 是 {片段编号:{参数:值}}。
import {$,tc,toast} from './common.js'
import {copy} from './menu.js'
import {merge,moveEdge} from './spans.js'
import {fmt,get} from './clips.js'

// 和 timeline.py 一致。
const MOST_MARKS=20

export function mountPick(cut){
  const {overlap,now,allClips,clipById,kindOf,nameOf}=cut
  const r3=x=>Math.round(x*1000)/1000
  // 框和箭头换步骤时不动，别的会去掉这一步里没有的。whole 是去掉之前的整份，没去掉过就是 null，见 fitStep。
  let past=[],open=false,last=null,whole=null
  const core=()=>JSON.stringify([cut.sels,cut.focus,cut.ranges,cut.adjust])
  const load=x=>{[cut.sels,cut.focus,cut.ranges,cut.adjust]=x}
  // 撤销的一步。hand 是手上的；整份也记着，回到有那些片段的一步才放得回来。
  const entry=()=>({whole,hand:core(),marks:JSON.stringify(cut.marks)}),alike=(x,y)=>x.hand===y.hand&&x.marks===y.marks

  // 改一次记一步撤销。fn 里接着调别的入口，合起来只算一步。
  // drag 是同一次拖动的记号，记号相同的连着几次也只算一步；拖完了调 endDrag。
  function edit(fn,drag=null){
    if(open)return fn()
    const before=entry()
    open=true
    try{return fn()}finally{
      open=false
      const after=entry()
      if(before.hand!==after.hand)whole=null
      if(!alike(before,after)){
        if(!drag||drag!==last)past.push(before)
        last=drag
        // 拖回了原样等于没拖，再拖开会重新记。
        const top=past.at(-1)
        if(drag&&alike(top,after)){whole=top.whole;past.pop();last=null}
        if(past.length>100)past.shift()
      }
      refresh()
    }
  }
  const endDrag=()=>{last=null}
  // 拖到一半不要了：退回拖之前的样子。同一次拖动只记了一步，就是最上面那个。
  const cancelDrag=drag=>{if(last===drag)restore(past.pop())}
  // 选中的东西变了，各处跟着更新。
  function refresh(){
    cut.showSel();cut.showRange();cut.showLoop();cut.renderPicked();cut.draw();cut.loadSprite()
    $('#cutUndo').disabled=!canUndo()
    if(cut.sels.length)cut.refreshLayers()
  }
  // 只留 keep 认的片段。高亮的没了换成最后一段，参数跟着片段走。
  function only([sels,focus,ranges,adjust],keep){
    sels=sels.filter(keep)
    return [sels,sels.includes(focus)?focus:sels.at(-1)??null,ranges,Object.fromEntries(Object.entries(adjust).filter(([k])=>sels.includes(k)))]
  }
  // 去掉这一步里没有的片段，时间段收进片长以内。
  function fit(x){
    const here=new Set(allClips().map(x=>x.c.id)),[sels,focus,ranges,adjust]=only(x,c=>here.has(c))
    return [sels,focus,merge(ranges.map(r=>r.map(t=>Math.min(t,cut.dur))),.5/cut.fps),adjust]
  }
  // 退了也看不出变化的不退。看旧步骤、对比上一步时，手上有些片段不在这一步里，退掉了人不知道。
  // 对比时不去掉片段，按手上的退，不会带出没显示过的。
  const full=x=>JSON.parse(cut.compare?x.hand:x.whole??x.hand),visible=x=>JSON.stringify(fit(full(x)))+x.marks
  const canUndo=()=>{const top=past.at(-1);return !!top&&visible(top)!==visible(entry())}
  const undo=()=>{if(canUndo())restore(past.pop())}
  function restore(x){
    load(full(x));cut.marks=JSON.parse(x.marks)
    whole=cut.compare?x.whole:null;last=null
    fitStep()
  }
  // 换了步骤，只留这一步里有的。对比上一步只是看一眼，不动选好的东西。
  // 去掉之前的整份留着，没重新选过，回到有它们的那一步就都放回来。
  function fitStep(){
    if(!cut.compare){
      const all=whole??core()
      load(fit(JSON.parse(all)))
      whole=core()===all?null:all
    }
    if(!cut.ranges.length)cut.looping=false
    refresh()
  }
  // 离开这一页时把手上的整份交出去，回来再放回来。那时时间线还没读到，先放在 whole 里，读到以后由 fitStep 放到手上。
  const pack=()=>({picked:JSON.parse(whole??core()),marks:cut.marks}),unpack=x=>{whole=JSON.stringify(x.picked);cut.marks=x.marks}
  // 要发出去的先记下来，返回的函数等发成功了再调：只去掉发走的，撤销从头记。
  // 等结果的时候新选的、又调过的还没发；看旧步骤时先去掉的也没发，都留着。
  function outgoing(){
    const had=new Map(picked().map(({c})=>[c.id,JSON.stringify(cut.adjust[c.id])])),spans=cut.ranges.map(String),starts=cut.ranges.map(r=>r[0]),marks=cut.marks.map(m=>JSON.stringify(m))
    const rest=(s,gone)=>{
      const x=JSON.parse(s),left=only(x,c=>!had.has(c)||had.get(c)!==JSON.stringify(x[3][c]))
      left[2]=left[2].filter(r=>!gone(r))
      return left
    }
    return ()=>{
      // 整份里的时间段没有收短过，按起点认。
      if(whole)whole=JSON.stringify(rest(whole,r=>starts.includes(r[0])))
      load(rest(core(),r=>spans.includes(String(r))))
      cut.marks=cut.marks.filter(m=>!marks.includes(JSON.stringify(m)))
      past=[];last=null;overlap.hidden=true
      fitStep()
    }
  }
  // 有没有调过参数。停在旧步骤上、时间线还没读到时，不在手上的也算；跟着最新一步走时只算看得见的，不然会停住又看不出为什么。
  const tuned=()=>Object.keys(whole&&(!cut.following||!cut.tl)?JSON.parse(whole)[3]:cut.adjust).length>0

  // ---------- 片段 ----------
  // 不指定高亮哪段时，原来高亮的还在就不变，不在了换成最后一段。片段去掉时，它调过的参数一起去掉。
  function selectClips(ids,focus){
    edit(()=>{
      overlap.hidden=true
      // 已经选中的留在原来的次序上，重选同样几段就不多记一步撤销。
      cut.sels=[...new Set([...cut.sels.filter(c=>ids.includes(c)),...ids])]
      cut.focus=focus??(cut.sels.includes(cut.focus)?cut.focus:cut.sels.at(-1)??null)
      for(const k of Object.keys(cut.adjust))if(!cut.sels.includes(k))delete cut.adjust[k]
    })
  }
  const selectClip=cid=>selectClips(cid?[cid]:[],cid)
  const toggleClip=cid=>cut.sels.includes(cid)?selectClips(cut.sels.filter(x=>x!==cid)):selectClips([...cut.sels,cid],cid)
  // 换高亮不算一步撤销。去掉之前的整份也跟着换，回到那一步才不会变回原来的。
  function focusClip(cid){
    cut.focus=cid
    if(whole){const x=JSON.parse(whole);x[1]=cid;whole=JSON.stringify(x)}
    refresh()
  }
  // 和高亮那一段同素材、同种类的片段，含它自己；文字按同一条轨道算。
  function sameAsFocus(){
    const [t,c]=cut.focus?clipById(cut.focus):[]
    if(!c)return []
    return allClips().filter(x=>'text' in c?'text' in x.c&&x.t===t:x.c.media===c.media&&kindOf(x.t,x.c)===kindOf(t,c))
  }
  // 选中的片段里，正在看的这一步有的那些，和已选列表上列出来的一样。
  const picked=()=>{const on=new Set(cut.sels);return allClips().filter(x=>on.has(x.c.id))}
  const side=d=>{const t=now(),got=allClips().filter(x=>d<0?x.a<t-1e-6:x.b>t+1e-6);selectClips(got.map(x=>x.c.id))}
  const facts=x=>{
    const src='text' in x.c?'文字「'+x.c.text.replace(/\n/g,' ')+'」':`素材 ${cut.tl.media[x.c.media]?.path||x.c.media}　${fmt(x.c.in)}–${fmt(x.c.out)} 秒`
    return `${x.c.id}　${nameOf(x.c)}　第 ${cut.viewing} 步 ${x.t.id}　时间线 ${tc(x.a)}–${tc(x.b)}　${src}`
  }
  const copyPicked=()=>{const got=picked();return copy(got.map(facts).join('\n'),`已复制 ${got.length} 段的信息，可以粘贴给 Agent`)}

  // ---------- 时间段 ----------
  // 还在拖的时候给 drag，一时没有时间段不算取消，循环照旧。
  function setRanges(list,drag=null){
    edit(()=>{
      cut.ranges=merge(list,.5/cut.fps)
      if(!cut.ranges.length&&!drag)cut.looping=false
    },drag)
  }
  const dropRange=()=>setRanges([])
  function rangeOfPicked(){
    const got=picked()
    if(!got.length)return toast('先选中片段')
    setRanges(got.map(x=>[x.a,x.b]))
  }
  // add 是另加一段，不碰已经选好的。I 和 O 从浮标所在那一帧的开头、结尾算。
  const rangeFrom=(t,add)=>setRanges(moveEdge(cut.ranges,-1,t,cut.dur,1/cut.fps,add)),rangeTo=(t,add)=>setRanges(moveEdge(cut.ranges,1,t,0,1/cut.fps,add))
  const headEdge=side=>Math.min(cut.dur,(Math.floor(now()*cut.fps+.01)+(side>0?1:0))/cut.fps)

  // ---------- 框、箭头和参数 ----------
  // 编号每种各自往后数，去掉中间一笔不重排，意见里写的“框 2”才一直是那一笔。
  function addMark(m){
    if(cut.marks.length>=MOST_MARKS)return toast(`一条意见最多画 ${MOST_MARKS} 笔`)
    edit(()=>{cut.marks=[...cut.marks,{...m,t:r3(now()),n:1+Math.max(0,...cut.marks.filter(x=>x.type===m.type).map(x=>x.n))}]})
  }
  const dropMark=(type,n)=>edit(()=>{cut.marks=cut.marks.filter(x=>x.type!==type||x.n!==n)})
  // 改高亮那一段的参数，改回原值就不算调过。
  function setParam(k,val,drag=`${cut.focus} ${k}`){
    const [,c]=cut.focus?clipById(cut.focus):[]
    if(!c||!Number.isFinite(val))return
    edit(()=>{
      const mine={...cut.adjust[cut.focus]}
      if(Math.abs(r3(val)-get(c,k))<1e-9)delete mine[k];else mine[k]=r3(val)
      if(Object.keys(mine).length)cut.adjust[cut.focus]=mine;else delete cut.adjust[cut.focus]
    },drag)
  }
  const resetParams=()=>edit(()=>{delete cut.adjust[cut.focus]})
  // 清空已选列表，写好的字不动。
  const clearPicks=()=>edit(()=>{cut.sels=[];cut.focus=null;cut.ranges=[];cut.looping=false;cut.marks=[];cut.adjust={};overlap.hidden=true})

  Object.assign(cut,{edit,endDrag,cancelDrag,refresh,undo,outgoing,fitStep,pack,unpack,tuned,picked,selectClips,selectClip,toggleClip,focusClip,sameAsFocus,side,copyPicked,
    setRanges,dropRange,rangeOfPicked,rangeFrom,rangeTo,headEdge,addMark,dropMark,setParam,resetParams,clearPicks})
}
