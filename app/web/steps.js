// 剪辑页左侧的步骤：列出每一步，换到某一步并播它的预览，和上一步对比，回到某一步。提醒和命令放在选中那一步的下面。
import {$,api,esc,tc,toast,media} from './common.js'
import {openMenu,copy} from './menu.js'
import {clamp,total,diff} from './clips.js'

const BY={agent:'Agent',file:'改了文件',app:'软件',human:'人',import:'导入'}
const PREVIEW={ready:'',rendering:'渲染中',queued:'排队',skipped:'未渲染',none:'未渲染',empty:'空',error:'渲染出错'}

export const stepsHtml=`<aside class="left"><div class="tabs"><button class="on">步骤</button></div><button id="cutLatest" hidden>看最新一步</button><div class="listpane" id="cutSteps"></div></aside>`

export function mountSteps(cut){
  const {id,v,now,step,msg,flag}=cut
  const hold=$('#hold')
  async function show(n,retry=false){
    cut.viewing=n
    const s=cut.steps.find(x=>x.n===n)
    if(!s)return
    const [cur,prev]=await Promise.all([step(n),n>0?step(n-1):null])
    if(cut.closed||cut.viewing!==n)return
    cut.tl=cur.timeline;cut.fps=cut.tl.canvas.fps;cut.dur=total(cut.tl);cut.layout()
    if(!cut.compare)cut.detail=cur
    cut.change=diff(cut.tl,prev?.timeline)
    $('#cutHead').textContent=`第 ${n} 步　${cur.title}`
    const parts=[cut.change.added.length&&'新增 '+cut.change.added.join('、'),cut.change.changed.length&&'改了 '+cut.change.changed.join('、'),cut.change.removed.length&&'删了 '+cut.change.removed.join('、')].filter(Boolean)
    $('#cutChanges').textContent=(BY[cur.by]||cur.by)+' · '+cur.created.slice(11)+(parts.length?'　'+parts.join('　'):'')
    $('#cutDur').textContent='/ '+tc(cut.dur)
    flag('compare',cut.compare?`对比中：正在看第 ${n} 步，再按 V 回到第 ${cut.shown} 步`:'')
    cut.drawLanes();renderSteps();cut.renderTalk();cut.fitStep()
    // 出错的只在人点它时重渲，自动跟看不反复重试。
    if(['none','skipped'].includes(s.preview)||retry&&s.preview==='error'){s.preview='queued';delete s.error;api('/api/timeline/preview',{id,step:n}).catch(e=>msg(e.message))}
    stageText(s)
    if(s.preview==='ready'){
      if(v.dataset.path!==s.path){
        const playing=!v.paused
        cut.jog.stop();cut.unpeek();cut.want=now()
        freeze()
        v.dataset.path=s.path
        v.src=media(s.path)
        v.addEventListener('loadedmetadata',()=>{if(cut.want!=null)cut.seekTo(Math.min(cut.want,Math.max(0,v.duration-.001)));cut.want=null;v.playbackRate=parseFloat($('#cutRate').value);if(playing)v.play().catch(()=>{})},{once:true})
      }else cut.settle()
    }
  }
  // 换预览的那一下播放器是空的，先把当前画面定住，新的一帧出来再撤掉。
  function freeze(){
    if(v.readyState>=2&&v.videoWidth){
      hold.width=v.videoWidth;hold.height=v.videoHeight
      hold.getContext('2d').drawImage(v,0,0);hold.hidden=false
    }
  }
  v.addEventListener('seeked',()=>{if(cut.want==null)hold.hidden=true})
  v.addEventListener('error',()=>{hold.hidden=true})
  function stageText(s){
    msg(s.preview==='ready'?'':s.preview==='empty'?`第 ${s.n} 步的时间线是空的`:s.preview==='error'?`第 ${s.n} 步的预览没渲染出来，再点一次左边的这一步会重新渲染。原因：${s.error||'未知'}`:
      `第 ${s.n} 步的预览正在渲染${s.progress?` ${s.progress[0]}/${s.progress[1]}`:''}${v.dataset.path?'，画面还是之前的':''}`)
  }
  // 人点了旧的一步就不再跟着走，点了最新的一步又跟上。
  function choose(n,byUser=true){
    byHand=byUser
    // 回看意见时留在画面上的框，人换了步骤就收掉。
    if(byUser){cut.following=n>=(newestReady()??cut.steps.at(-1)?.n??0);cut.old=[]}
    cut.compare=false;$('#cutCompare').classList.remove('on')
    cut.shown=n
    return show(n,byUser)
  }
  const newestReady=()=>[...cut.steps].reverse().find(s=>s.preview==='ready')?.n
  // 比正在看的更新、已经渲染好的一步。人停在旧步骤上、更新的又都没渲染好时（刚换过清晰度）算最后一步。
  const ahead=()=>{const n=newestReady(),last=cut.steps.at(-1)?.n;return n>cut.shown?n:!cut.following&&last>cut.shown?last:null}

  // 渲染进度每秒在变，所以逐块更新，内容没变的不重写：展开的命令滚到哪儿、键盘焦点在哪儿才留得住。
  const list=$('#cutSteps'),rows=new Map(),more=document.createElement('div'),back=document.createElement('button')
  more.className='stepMore';back.id='cutRevert';back.textContent='回到这一步';back.title='把时间线改回这一步，记成新的一步'
  // byHand 是人自己换的步骤，at 是已经露出来过的那一步。
  let opsOpen=false,byHand=false,at=null
  const write=(el,html)=>el.html!==html&&(el.innerHTML=el.html=html,true)
  // 要滚多少才整块露出来，0 是已经看得全。
  const hiddenBy=el=>{const a=list.getBoundingClientRect(),b=el.getBoundingClientRect();return b.top<a.top?b.top-a.top:Math.max(0,b.bottom-a.bottom)}
  // 让选中的步骤和它下面的内容露出来，放不下时先顾步骤。
  const reveal=()=>{for(const el of [more,rows.get(cut.shown)])if(el.isConnected)list.scrollTop+=hiddenBy(el)}
  function renderSteps(){
    $('#cutLatest').hidden=ahead()==null
    const old=at!==cut.shown&&rows.get(at),near=!old||Math.abs(hiddenBy(old))<old.offsetHeight,held=old&&document.activeElement===old
    for(const s of cut.steps){
      const mine=cut.notes.filter(x=>x.step===s.n).length
      const small=[PREVIEW[s.preview]&&(PREVIEW[s.preview]+(s.progress?` ${s.progress[0]}/${s.progress[1]}`:'')),s.warnings&&s.warnings+' 条提醒',mine&&mine+' 条意见'].filter(Boolean).join(' · ')
      let b=rows.get(s.n)
      if(!b){rows.set(s.n,b=document.createElement('button'));b.className='item';b.dataset.step=s.n;list.prepend(b)}
      // 这一步导出过成片，标上版本号
      const vs=(cut.info.versions||[]).filter(x=>x.step===s.n).map(x=>`<b class="stepVer" title="导出的成片">V${x.v}</b>`).join('')
      write(b,`<time>第 ${s.n} 步 · ${esc(BY[s.by]||s.by)} · ${esc(s.created.slice(11))} · ${tc(s.duration).slice(0,5)}</time><span>${vs}${esc(s.title)}</span>${small?`<small>${small}</small>`:''}`)
      b.classList.toggle('current',s.n===cut.shown)
    }
    const here=rows.get(cut.shown),d=cut.detail?.n===cut.shown?cut.detail:null
    if(write(more,d?details(d):'')&&$('#cutOps',more))$('#cutOps',more).open=opsOpen
    // “回到这一步”单独加减：看着最后一步时来了新的一步，上面展开的命令不用重写。
    if(!d||d.n===cut.steps.at(-1).n)back.remove();else if(!more.contains(back))more.append(back)
    if(!more.firstChild)more.remove();else if(here.nextSibling!==more)here.after(more)
    if(at===cut.shown||!d)return
    at=cut.shown
    // 跟着最新一步走时，人正翻着列表别处就不拉回来。
    if(byHand||near)reveal()
    if(held)here.focus({preventScroll:true})
  }
  // 选中那一步的提醒和命令。
  const details=d=>(d.warnings.length?`<p class="warn">${d.warnings.map(w=>`<span>${esc(w)}</span>`).join('')}</p>`:'')+
    (d.ops.length?`<details id="cutOps"><summary>命令 ${d.ops.length} 条</summary><div tabindex="0">${d.ops.map((o,i)=>`<pre class="source">${esc(JSON.stringify(o))}${d.results[i]?'\n→ '+esc(JSON.stringify(d.results[i])):''}</pre>`).join('')}</div></details>`:'')
  list.onclick=e=>{const b=e.target.closest('[data-step]');if(b)choose(+b.dataset.step)}
  back.onclick=revert
  // 换步骤时照旧展开也会来一次 toggle，那次和 opsOpen 相同，不算人点的。
  list.addEventListener('toggle',e=>{if(e.target.open!==opsOpen&&(opsOpen=e.target.open))reveal()},true)
  // 命令框要能用 Tab 走进去滚动。鼠标点它是选文字，松手就去掉焦点，不然翻页键换不了步骤；按下时就去掉会选不了字。
  list.addEventListener('focusin',e=>{if(e.target.matches('#cutOps div:not(:focus-visible)'))addEventListener('pointerup',()=>e.target.blur(),{once:true})})

  async function revert(){
    const n=cut.shown
    if(n==null||n===cut.steps.at(-1)?.n)return toast('已经是最新一步')
    if(!confirm(`把时间线改回第 ${n} 步？会记成新的一步，之后的步骤都还在。`))return
    try{
      const made=(await api('/api/timeline/revert',{id,step:n,by:'human'})).step.n
      // 先停掉跟随，不然轮询会先换到改回之前的最后一步，画面闪一下。
      cut.following=false;await cut.poll()
      if(!cut.closed)choose(made)
    }catch(e){toast(e.message)}
  }
  $('#cutLatest').onclick=()=>choose(ahead()??cut.shown)
  function toggleCompare(){
    if(cut.shown==null||cut.shown<1)return toast('第 0 步之前没有可对比的')
    cut.compare=!cut.compare;$('#cutCompare').classList.toggle('on',cut.compare)
    show(cut.compare?cut.shown-1:cut.shown)
  }
  $('#cutCompare').onclick=toggleCompare
  const goStep=d=>{const i=cut.steps.findIndex(s=>s.n===cut.shown),n=cut.steps[clamp(i+d,0,cut.steps.length-1)]?.n;if(n!=null&&n!==cut.shown)choose(n)}

  list.oncontextmenu=e=>{
    const n=+e.target.closest('[data-step]')?.dataset.step,s=cut.steps.find(x=>x.n===n)
    if(!s)return
    openMenu(e,[
      {label:'看这一步',run:()=>choose(n)},{label:'和上一步对比',key:'V',off:n<1,run:async()=>{if(n!==cut.shown)choose(n);toggleCompare()}},null,
      {label:'导出这一步…',run:()=>{choose(n);$('#cutExport').click()}},
      {label:'回到这一步',off:n===cut.steps.at(-1).n,run:()=>{choose(n);revert()}},null,
      {label:'复制步骤信息',run:()=>copy(`第 ${s.n} 步　${s.title}`)}
    ])
  }
  Object.assign(cut,{toggleCompare,show,choose,goStep,newestReady,renderSteps,stageText})
}
