// 剪辑跟看：Agent 每改一步，这里列出步骤、播这一步的预览、标出改过的片段。
// 人选中片段或时间段，在画面上画框、画箭头，写一句发给 Agent；也可以暂停 Agent。
// 这个文件拼页面、存共用的状态、管顶栏和轮询。其余一块一个文件，各自带着自己的模板、事件和收尾：
// pick.js 选中的东西和撤销，stage.js 画面，lanes.js 时间线，transport.js 播放条，talk.js 右侧对话和写意见，steps.js 左侧步骤，keys.js 快捷键。
// 共用的东西都挂在 cut 上。会变的值每次用都写 cut.字段，取出来存成变量就不会跟着变了。
import {$,api,esc,enc,toast,dialog} from './common.js'
import {agentSetup,loadAgent,guide,bindGuide} from './start.js'
import {length} from './clips.js'
import {mountPick} from './pick.js'
import {stageHtml,mountStage} from './stage.js'
import {lanesHtml,mountLanes} from './lanes.js'
import {transportHtml,mountTransport} from './transport.js'
import {talkHtml,mountTalk} from './talk.js'
import {stepsHtml,mountSteps} from './steps.js'
import {mountKeys} from './keys.js'
import {mountPanes} from './panes.js'
import {sheet} from './sheet.js'

const ago=s=>{
  const sec=Math.max(0,(Date.now()-new Date(s).getTime())/1000)
  return sec<60?Math.round(sec)+' 秒前':sec<3600?Math.round(sec/60)+' 分钟前':s.slice(5,16).replace('T',' ')
}

// opts.step：从「历史版本」点进来时要看的那一步。
export async function cutPage(root,wanted,go,opts={}){
  const projects=(await api('/api/timeline/projects')).projects.sort((a,b)=>b.updated.localeCompare(a.updated))
  if(!projects.length){
    const draw=()=>{root.innerHTML=`<section class="cutEmpty"><h1>还没有剪辑工程</h1><p>Agent 开始剪以后，这里会显示它做的每一步。</p>${guide()}</section>`;bindGuide(root)}
    await loadAgent();draw()
    // Agent 新建了工程就换成那个工程。它一般会调 show 打开，没调也能自己换过去。
    let left=false,timer=setTimeout(async function look(){
      const found=await api('/api/timeline/projects').then(r=>r.projects.length,()=>0)
      if(left)return
      if(found)return go('cut')
      timer=setTimeout(look,2000)
    },2000)
    return Object.assign(async()=>{left=true;clearTimeout(timer)},{agentChanged:draw})
  }
  const id=[wanted,localStorage.getItem('lastCut')].find(x=>projects.some(p=>p.id===x))||projects[0].id
  localStorage.setItem('lastCut',id)
  history.replaceState(null,'','#cut/'+id)
  const draft=await api('/api/state/cut-'+id).catch(()=>({}))
  root.innerHTML=`<div class="room cut">
  <div class="bar row"><select id="cutProject" aria-label="剪辑工程">${projects.map(p=>`<option value="${esc(p.id)}" ${p.id===id?'selected':''}>${esc(p.name)}</option>`).join('')}</select>
   <span class="pill" id="cutState"></span><span class="spacer"></span>
   <button id="cutImport" title="把新的一版成片记成新的一步">导入新版本</button><button id="cutPause">暂停 Agent</button><button id="cutSheet" title="把意见连同画面截图导出成 Markdown，交给别人照着改">导出修改单</button><button id="cutSetup" title="把 INKing Studio 接到 Agent" hidden>接入 Agent</button><button id="cutExport" class="primary" title="把正在看的这一步导出成 MP4，记进「历史版本」">导出成片</button></div>
  ${stepsHtml}
  <section class="center">${stageHtml}
   ${transportHtml}</section>
  ${talkHtml}
  ${lanesHtml}</div>`
  mountPanes($('.room',root),'cut')
  const v=$('#film'),cache=new Map(),leaving=[]
  let busy=false,hand=false,exporting=null,asked=''
  const cut={
    // 从头到尾不变的
    id,v,pic:$('.picture'),stage:$('.stage'),lanes:$('#lanes'),canvas:$('#marks'),overlap:$('#overlap'),
    // 工程：步骤、意见、正在看的那一步的时间线。detail 是左侧选中那一步的全部内容，提醒和命令从这里取。
    steps:[],notes:[],info:{},shown:null,viewing:null,detail:null,compare:false,closed:false,tl:null,fps:30,dur:0,change:{marks:new Map()},
    // 跟着最新一步走。去看旧步骤就停，回到最新一步接着跟。back 是打开时先停在哪一步，有没发出去的意见才有。
    following:true,back:null,
    // 选中的东西，见 pick.js
    sels:[],focus:null,ranges:[],looping:false,marks:[],adjust:{},
    // 画面：箭头开关、回看意见时的旧笔画、这一刻的各层、示意图、正在拖的东西。cancel 是时间线上拖到一半时用来作废的
    arrow:false,old:[],layers:[],sprite:null,drag:null,cancel:null,
    // 换预览时片子要重新加载，want 记着加载完该停在哪；这期间点时间线也算数。
    // peek 是预览轴指着的时间，这时播放器停在别处，浮标的位置记在 rest。next 是正在跳转时又要去的地方，见 seekTo。
    want:null,peek:null,rest:0,next:null,scrubbing:false,
    // 离开这一页时要收拾的，各文件自己登记
    onLeave:f=>leaving.push(f)
  }
  const msg=t=>$('#stageMsg').textContent=t
  const now=()=>cut.want??(cut.peek==null?cut.next??(v.currentTime||0):cut.rest)
  // 播放器同一时间只跳一次：跳转还没完成又要跳，记下最后一个目标，跳完再去。
  // Chrome 里跳转中接连改位置（预览轴划过去、点下去先回浮标、再跳到点的地方）有时再也跳不完，浮标不动，空格也放不了。
  // 一次跳转等了两秒还没完，就在原地再跳一次，卡住的播放器这样能恢复。每次只补一下，慢的片子不会被反复打断。
  let stall=0,kicked=false
  const seekTo=t=>{if(v.seeking)cut.next=t;else{cut.next=null;v.currentTime=t}}
  // 这个监听要排在各文件的 seeked 前面。
  v.addEventListener('seeked',()=>{
    clearTimeout(stall);kicked=false
    const t=cut.next;cut.next=null
    if(t!=null&&Math.abs(v.currentTime-t)>1e-6)v.currentTime=t
  })
  v.addEventListener('seeking',()=>{
    if(kicked)return
    clearTimeout(stall)
    stall=setTimeout(()=>{if(v.seeking&&!cut.closed){kicked=true;v.currentTime=v.currentTime}},2000)
  })
  // 换片子时没跳完的就作废了
  v.addEventListener('emptied',()=>{clearTimeout(stall);kicked=false;cut.next=null})
  cut.onLeave(()=>clearTimeout(stall))
  const flags={compare:'',peek:'',speed:''}
  const flag=(k,text)=>{flags[k]=text;$('#flag').textContent=flags.peek||flags.speed||flags.compare}
  const frameOf=t=>Math.round(t*cut.fps)
  const clipById=cid=>{for(const t of cut.tl?.tracks||[])for(const c of t.clips)if(c.id===cid)return [t,c];return [null,null]}
  const kindOf=(t,c)=>'text' in c?'text':t.kind==='audio'?'audio':cut.tl.media[c.media]?.kind||'video'
  const trackLabel=t=>t.main?'主轨':t.kind==='text'?'文字':t.kind==='audio'?'音频':'画面'
  const nameOf=c=>c.label||('text' in c?c.text.split('\n')[0]:cut.tl.media[c.media]?.label||c.media)
  async function step(n){
    if(n==null||n<0)return null
    if(!cache.has(n))cache.set(n,api('/api/timeline/step?id='+enc(id)+'&n='+n).catch(e=>{cache.delete(n);throw e}))
    return cache.get(n)
  }
  const allClips=()=>(cut.tl?.tracks||[]).flatMap(t=>t.clips.map(c=>({t,c,a:c.at,b:c.at+length(c)})))
  Object.assign(cut,{now,seekTo,frameOf,step,clipById,allClips,kindOf,trackLabel,nameOf,msg,flag,poll})
  // 按这个顺序装：keys.js 装的时候就要用到前面几个文件给的函数。
  for(const mount of [mountPick,mountStage,mountLanes,mountTransport,mountTalk,mountSteps,mountKeys])mount(cut)
  // 手上正拖着东西时先不轮询，重画时间线会打断拖动。
  for(const el of [cut.lanes,cut.canvas]){
    el.addEventListener('gotpointercapture',()=>{hand=true})
    el.addEventListener('lostpointercapture',()=>{hand=false})
  }

  async function poll(){
    if(busy||hand||cut.closed)return
    busy=true
    try{
      const f=await api('/api/timeline/follow?id='+enc(id))
      if(cut.closed||hand)return
      // 导出完多了一个版本，步骤上要标出来，也算变了
      const before=JSON.stringify([cut.steps,cut.notes,cut.info.versions])
      cut.info=f
      cut.keepDraft(true)
      cut.steps=f.steps;cut.notes=f.notes
      const name=$('#cutProject').selectedOptions[0],last=cut.steps[cut.steps.length-1]
      if(name.textContent!==f.title)name.textContent=f.title
      $('#cutProject').title=f.title
      $('#cutState').textContent=f.file_error?f.file_error:f.paused?'已暂停 Agent'+(f.pause_text?'：'+f.pause_text:''):`共 ${cut.steps.length-1} 步 · 最近一步 ${ago(last.created)}`
      $('#cutState').title=$('#cutState').textContent
      $('#cutState').classList.toggle('warn',!!(f.paused||f.file_error))
      $('#cutPause').textContent=f.paused?'让 Agent 继续':'暂停 Agent'
      $('#cutPause').classList.toggle('on',f.paused)
      $('#cutSetup').hidden=f.agent_idle!=null
      if(document.activeElement!==$('#cutClarity'))$('#cutClarity').value=f.clarity
      // 按钮上只写人自己导出的进度，Agent 导出时不变
      const e=f.export
      $('#cutExport').textContent=e?.state==='rendering'&&e.by==='human'?`导出中 ${e.done}/${e.total}`:'导出成片'
      if(exporting&&e&&e.started===exporting.started&&e.state!=='rendering'){toast(e.state==='ready'?`已导出 V${e.v}，记在「历史版本」里　${e.path}`:'导出失败：'+e.error,8000);exporting=null}
      const changed=before!==JSON.stringify([cut.steps,cut.notes,f.versions]),newest=cut.newestReady(),need=last.n+' '+f.clarity
      if(changed)cut.renderTalk()
      // 意见写到一半、正在对比时不换画面，写完发出去再跟上。
      const live=cut.following&&!cut.compare,chase=live&&!cut.drafting(),target=chase?Math.max(newest??last.n,cut.shown??0):cut.shown??(cut.back<=last.n?cut.back:null)??newest??last.n
      // 渲染完之前关掉过软件，或者直接改了文件，最后一步就没有在渲染。补一次，不然会一直停在前一步。没请求成的过几秒再试。
      // 步骤号大的先渲染，会插到正在看的那一步前面，所以停在旧步骤上时不补，手头这一步还没渲染好时也先不补。
      if(live&&(chase||cut.steps.find(s=>s.n===cut.viewing)?.preview==='ready')&&['none','skipped'].includes(last.preview)&&asked!==need){
        asked=need
        api('/api/timeline/preview',{id,step:last.n}).catch(()=>setTimeout(()=>{asked=''},5000))
      }
      if(target!==cut.shown)cut.choose(target,false)
      else if(changed){
        const s=cut.steps.find(s=>s.n===cut.viewing)
        if(s?.path!==v.dataset.path)cut.show(cut.viewing)
        else{cut.renderSteps();cut.drawLanes();cut.stageText(s)}
      }
    }catch(e){$('#cutState').textContent=e.message}
    finally{busy=false}
  }

  $('#cutProject').onchange=e=>{localStorage.setItem('lastCut',e.target.value);go('cut',e.target.value)}
  $('#cutPause').onclick=()=>api('/api/timeline/pause',{id,paused:!cut.info.paused}).then(poll).catch(e=>toast(e.message))
  // 导出成片：像剪辑软件那样出一版，每次导出记成一个版本（V1、V2…），在「历史版本」里看。
  $('#cutExport').onclick=()=>{
    const e=cut.info.export
    if(e?.state==='rendering')return toast(e.by==='human'?'上一个导出还没完成':'Agent 正在导出，等它导完再点')
    const n=cut.shown,next=(cut.info.versions?.at(-1)?.v||0)+1
    const d=dialog('导出成片',`<label>文件名<input id="xName" maxlength="80" value="${esc((cut.info.title||'成片').replace(/[\\/:*?"<>|]+/g,'_').slice(0,60)+'_V'+next)}"></label>
     <label>画质<select id="xQuality"><option value="standard">标准</option><option value="high">高（慢一些）</option><option value="draft">草稿（快）</option></select></label>
     <p>导出第 ${n} 步，尺寸照工程的画布。存在工程文件夹的 exports 里，记成 V${next}。</p><div class="cerror"></div><button class="primary cprimary">开始导出</button>`,'cForm')
    $('.cprimary',d).onclick=async()=>{
      try{exporting=await api('/api/timeline/export',{id,by:'human',step:n,name:$('#xName',d).value.trim(),quality:$('#xQuality',d).value});d.close();toast('开始导出第 '+n+' 步',4000);poll()}
      catch(e){$('.cerror',d).textContent=e.message}
    }
  }
  // 导入新版本：成片改好了一版，记成新的一步，按 V 和上一步对比。
  $('#cutImport').onclick=()=>{
    const d=dialog('导入新版本',`<p>选改好的那一版成片，记成新的一步。这一步的时间线上只有这段成片，画布跟着它的尺寸。原件只读取，不改动也不搬走。</p>
     <div class="row"><button id="iPick">选视频</button></div><label>也可以粘贴本机路径<input id="iPath" placeholder="本地视频"></label>
     <div class="cerror"></div><button class="primary cprimary">导入</button>`,'cForm')
    $('#iPick',d).onclick=async()=>{const r=await api('/api/pick',{video:true});if(r.path)$('#iPath',d).value=r.path}
    $('.cprimary',d).onclick=async e=>{
      e.target.disabled=true
      try{
        const r=await api('/api/timeline/version',{id,path:$('#iPath',d).value.trim().replace(/^"|"$/g,'')})
        d.close();toast(`已记成第 ${r.step.n} 步`);cut.following=true;poll()
      }catch(err){$('.cerror',d).textContent=err.message}
      finally{e.target.disabled=false}
    }
  }
  $('#cutSetup').onclick=()=>agentSetup().catch(e=>toast(e.message))
  $('#cutSheet').onclick=()=>sheet(cut)
  if(draft.picked)cut.takeDraft(draft)
  cut.refresh()
  // 从「历史版本」点进来的停在那一步，不跟着最新一步走
  if(opts.step!=null){cut.following=false;cut.back=opts.step}
  await poll()
  const timer=setInterval(poll,1000)
  addEventListener('pagehide',cut.keepDraft);cut.onLeave(()=>removeEventListener('pagehide',cut.keepDraft))
  // 正在发的等它有了结果再存，发走的才不会又当成没发的。存要赶在播放器收掉之前，停在哪一刻才对。
  async function close(){
    await cut.sending()
    const kept=cut.keepDraft()
    cut.closed=true;clearInterval(timer);leaving.forEach(f=>f())
    await kept
  }
  let closing=null
  return Object.assign(()=>closing??=close(),{busyWriting:cut.busyWriting})
}
