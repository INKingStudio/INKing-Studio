import {PACKS,enabled,toggle} from './features.js'
import {$,$$,api,esc as h,toast,dialog,file,enc,tc,markdown,VERSION} from './common.js'
import {agent,agentSetup,agentState,guide,bindGuide} from './start.js'
import {openMenu,copy} from './menu.js'
let nav,info
export function connectNavigation(go){nav=go}
const doIt=async(d,fn)=>{
 const error=$('.cerror',d),btn=$('.cprimary',d)
 if(error)error.textContent=''
 if(btn)btn.disabled=true
 try{await fn()}catch(e){if(error)error.textContent=e.message;else toast(e.message)}
 finally{if(btn)btn.disabled=false}
}
const refresh=()=>nav('home')
function folder(where){return api('/api/reveal',{where})}
export function mount(root,c,recent,go,info,cuts=[]){
 nav=go;info=c
 const last=Object.keys(recent.recent).find(id=>c.items.some(x=>x.id===id))
 // 剪辑工程排在前面，点开进「剪辑」页。其余是还没转成剪辑工程的旧审片工程（原件离线，或者没转成），只能重连原件再转；转好的旧记录不列。
 const edits=new Map(cuts.sort((a,b)=>b.updated.localeCompare(a.updated)).map(e=>[e.id,e]))
 const cards=c.items.filter(p=>!p.merged).sort((a,b)=>edits.has(b.id)-edits.has(a.id)||(edits.has(a.id)?[...edits.keys()].indexOf(a.id)-[...edits.keys()].indexOf(b.id):Number(b.id===last)-Number(a.id===last)))
 const has=cards.length>0,cutting=edits.size>0,scroll=root.scrollTop
 const cover=p=>{
  const e=edits.get(p.id)
  if(e)return e.preview?`<img src="/thumb?path=${enc(e.preview)}&t=${Math.min(1,e.duration/2)}&s=${enc(e.updated)}" alt="${h(p.name)}">`:'<b>还没有预览</b>'
  const m=p.media.find(x=>x.v===p.latest&&x.full)||p.media.find(x=>!p.withdrawn.includes(x.v))
  return m?`<img src="/thumb?path=${enc(m.path)}&t=${p.homeTime||0}&s=${enc(m.stamp)}" alt="${h(p.name)}">`:`<b>${p.offline?'等待重连':'暂无预览'}</b>`
 }
 const card=(p,i)=>{
  const e=edits.get(p.id),note=recent.recent[p.id]
  if(e)return `<article data-project="${i}" data-edit="${h(p.id)}"><button class="cShot" data-open>${cover(p)}<small>第 ${e.head} 步</small></button><div class="cBody"><strong>${h(p.name)}</strong><span>${e.imported?'导入的成片':'Agent 剪辑'}</span><p>时长 ${tc(e.duration).slice(0,5)}${e.versions.length?'　·　V'+e.versions.at(-1).v:''}　·　最近改动 ${h(e.updated.slice(5,16).replace('T',' '))}</p>
 <div><button data-open>看剪辑</button><button data-manage>管理</button></div></div></article>`
  return `<article data-project="${i}"><button class="cShot" data-open>${cover(p)}<small>${h(p.latest)}</small>${note?.fps?`<time>F${note.frame}　·　${note.notes} 条批注</time>`:''}</button><div class="cBody"><strong>${h(p.name)}</strong><span>${p.offline?'等待重连':p.mergeFailed?'没转成':'读不出来'}</span><p>${p.offline?'原件不在原来的位置，重连后接着用':p.mergeFailed?'没能转成剪辑工程，重连原件再试一次':'工程文件夹里的记录读不出来，可以在管理里打开文件夹看看'}</p>
 <div><button data-link>重连</button><button data-meta>资料</button><button data-manage>管理</button></div></div></article>`
 }
 root.innerHTML=`<section class="cHome">
 <div class="cTop"><div><span class="cap">INKing Studio　 ${VERSION}</span><h1>${cutting?'我的项目':agent().connected?'可以开始剪了':'第一步，接入你的 AI 助手'}<i></i></h1>
 ${cutting?'':'<p>INKing Studio 由 AI 动手剪视频。对它说想要什么片子，在这里看着它剪，哪里不对就指出来。</p>'}</div><span class="cLocal">●　离线使用　　仅保存在本机</span></div>
 ${cutting?`<div class="cAgentBar"><span class="gLamp${agent().connected?' on':''}"><i></i>${h(agentState())}</span><span class="cHint">要剪新片子，直接告诉你的 AI 助手。换了新对话，先把提示词发给它。</span><button class="primary" data-copyprompt>复制接入提示词</button></div>`:guide()}
 ${c.warnings.map(x=>'<p class="cerror">'+h(x)+'</p>').join('')}
 ${has?`<div class="cLabel"><b>最近的工程　${cards.length}</b><small>原件只读，不会改动</small></div>
 <div class="cGrid">${cards.map(card).join('')}</div>`:''}
 <div class="cLabel"><b>新工程</b><small>不接入 AI 也能导入成片，逐帧看、写意见、导出带图的修改单</small></div>
 <div class="cStarts">
 <button class="cStart make" id="blank"><div class="cFolder"><b>＋</b></div><strong>新建空白工程　→</strong><span>先建一个空工程，之后再导入视频</span></button>
 <button class="cStart load" id="bring"><div class="cFilm"><b>▷</b><i></i><i></i></div><strong>导入视频或文件夹　→</strong><span>只读取，不改动也不搬走原件</span></button>
 </div>
 <details class="cRecent"><summary>本机导出记录　${recent.exports.length}</summary><div>${recent.exports.map(f=>file(f,f)).join('')||'导出修改单后会列在这里。'}</div></details></section>`
 bindGuide(root)
 root.scrollTop=scroll
 $('#bring').onclick=()=>importFilm()
 $('#blank').onclick=()=>create(c)
 $$('[data-project]').forEach(el=>el.onclick=e=>{
  const p=cards[+el.dataset.project]
  if(el.dataset.edit&&e.target.closest('[data-open]'))return go('cut',p.id)
  if(!el.dataset.edit&&e.target.closest('[data-link],[data-open]'))return bring(p)
  if(e.target.closest('[data-meta]'))return info(p,recent.recent[p.id]?.decisions)
  if(e.target.closest('[data-manage]'))manage(p,!!el.dataset.edit)
 })
 $$('[data-project]').forEach(el=>el.oncontextmenu=e=>{
  const p=cards[+el.dataset.project],cut=el.dataset.edit
  if(String(getSelection()).trim())return
  openMenu(e,[p.name,
   cut?{label:'看剪辑',run:()=>go('cut',p.id)}:{label:'重连原件',run:()=>bring(p)},
   cut?undefined:{label:'资料',run:()=>info(p,recent.recent[p.id]?.decisions)},{label:'管理',run:()=>manage(p,!!cut)},null,
   {label:'打开工程文件夹',off:p.offline,run:()=>api('/api/reveal',{id:p.id})},{label:'复制文件夹路径',run:()=>copy(p.folder)}])
 })
}
const picker=async(d,video)=>{
 const r=await api('/api/pick',{video})
 if(r.path){$('#cPath',d).value=r.path;$('#cPath',d).dispatchEvent(new Event('input'))}
}
const opened=async id=>{localStorage.setItem('lastCut',id);await nav('cut',id)}
// 导入成片：新建剪辑工程，一个视频一步；文件夹里的按版本号排成几步。
function importFilm(){
 const d=dialog('导入视频或文件夹',`<p>选一个视频，导进来是第 1 步。选文件夹时，里面的视频按文件名里的版本号（V1、V2…）排成几步。原件只读取，不改动也不搬走。</p>
 <div class="row"><button id="cVideo">选视频</button><button id="cDir">选文件夹</button></div>
 <label>也可以粘贴本机路径<input id="cPath" placeholder="本地视频或文件夹"></label>
 <section id="cPreview"></section><div class="cerror" role="alert"></div><button class="cprimary primary">查看导入范围</button>`,'cForm')
 let choice
 $('#cVideo',d).onclick=()=>picker(d,true);$('#cDir',d).onclick=()=>picker(d,false)
 const b=$('.cprimary',d),path=$('#cPath',d),panel=$('#cPreview',d)
 path.oninput=()=>{choice=null;panel.replaceChildren();b.textContent='查看导入范围'}
 b.onclick=()=>doIt(d,async()=>{
  if(!choice){
   choice=await api('/api/timeline/films?path='+enc(path.value))
   const n=choice.films.length
   panel.innerHTML=`<label>项目名称<input id="cName" value="${h(choice.name)}" maxlength="60"></label>
   <div class="cPanel"><b>${n>1?`排成 ${n} 步，按 V 和上一版对比`:'导进来是第 1 步'}</b>　共 ${(choice.bytes/1048576).toFixed(2)} MB<ol>${choice.films.map(f=>'<li>'+h(f)+'</li>').join('')}</ol></div>`
   b.textContent='确认导入'
   return
  }
  b.textContent='正在导入…'
  try{
   const r=await api('/api/timeline/import',{path:choice.path,name:$('#cName',d).value})
   d.close();await opened(r.id)
  }catch(e){b.textContent='确认导入';throw e}
 })
}
// 旧审片工程的原件挪走了，重新选到以后会转成剪辑工程。
function bring(old){
 const d=dialog('重连原件',`<p>单视频仅读取所选文件。目录会索引其下的本地素材和可读源码，不执行脚本。</p>
 ${old?'<p class="cerror">原位置　'+h(old.entry)+'<br>请核对工程与版本，重连后复用批注。</p>':''}
 <div class="row"><button id="cVideo">选视频</button><button id="cDir">选目录</button></div>
 <label>也可以粘贴本机路径<input id="cPath" placeholder="本地视频或工程目录"></label>
 <section id="cPreview"></section><div class="cerror" role="alert"></div><button class="cprimary primary">查看导入范围</button>`,'cForm')
 let choice
 $('#cVideo',d).onclick=()=>picker(d,true);$('#cDir',d).onclick=()=>picker(d,false)
 const b=$('.cprimary',d),path=$('#cPath',d),panel=$('#cPreview',d)
 path.oninput=()=>{choice=null;panel.replaceChildren();b.textContent='查看导入范围'}
 b.onclick=()=>doIt(d,async()=>{
  if(!choice){
   choice=await api('/api/preview',{path:path.value})
   const x=choice
   panel.innerHTML=`<label>项目名称<input id="cName" value="${h(old?.name||x.name)}" ${old?'readonly':''}></label>
   <div class="cPanel"><b>${x.single?'只授权这个文件':'授权整个目录及其子目录'}</b>　${(x.bytes/1048576).toFixed(2)} MB · 原位读取
   <p>${Object.entries(x.counts).map(([k,n])=>h(k)+' '+n).join('　')||'空目录'}</p>
   ${x.manifest?'发现 studio.json，导入时校验。':'未发现分层清单，只能圈选。'}${x.counts['音频']?'':' 未见独立音频。'}
   <p>${x.videos.map(h).join('<br>')||'未发现预览，可稍后加入。'}</p></div>
   ${x.single&&!old?'<label><input id="cFull" type="checkbox"> 我确认这份视频是整片</label>':''}`
   b.textContent=old?'确认重连':'确认只读导入'
  }else{
   await api('/api/register',{path:choice.path,signature:choice.signature,id:old?.id,name:$('#cName',d).value,full:!!$('#cFull',d)?.checked})
   d.close();await refresh();toast('已重连，转成了剪辑工程')
  }
 })
}
function create(c){
 const d=dialog('新建空白工程',`<label>项目名称<input id="cName" maxlength="60"></label><label>放在哪个目录<input id="cPath" value="${h(c.newFolder)}"></label><button id="cDir">另选目录</button>
 <p>新建一个空的剪辑工程，不会覆盖同名工程。之后在剪辑页导入视频，或者让 Agent 往里剪。</p><div class="cerror"></div><button class="primary cprimary">确认新建</button>`,'cForm')
 $('#cDir',d).onclick=()=>picker(d,false)
 $('.cprimary',d).onclick=()=>doIt(d,async()=>{
  const r=await api('/api/timeline/create',{name:$('#cName',d).value,parent:$('#cPath',d).value})
  d.close();await opened(r.id)
 })
}
const size=n=>n>=1073741824?(n/1073741824).toFixed(2)+' GB':n>=1048576?(n/1048576).toFixed(1)+' MB':Math.ceil(n/1024)+' KB'
const few=list=>list.slice(0,6).map(h).join('、')+(list.length>6?' 等':'')
// 彻底删除：先列出工程文件夹里有什么，人确认后整个删掉（不进回收站），再从项目页移除。删了返回 true。
function wipe(p){
 return api('/api/contents',{id:p.id}).then(x=>new Promise(done=>{
  // 面板按原样换行，一行一项
  const rest=x.exists?x.others.filter(f=>!x.originals.includes(f)):[],lines=x.exists&&[`<b>${h(x.folder)}</b>　${x.files} 个文件，${size(x.bytes)}`,
   x.exports.length&&`导出的成片 ${x.exports.length} 个，一起删：${few(x.exports)}`,
   x.originals.length&&`<span class="warn">导入的原片就在这个文件夹里，一起删：${few(x.originals)}</span>`,
   rest.length&&`其他文件 ${rest.length} 个，一起删：${few(rest)}`,
   x.source&&`<span class="muted">原片在 ${h(x.source)}，不删。</span>`].filter(Boolean).join('\n')
  const body=!x.exists?`<p>工程文件夹已经不在原来的位置，只从项目页移除。</p>`:`<p>整个工程文件夹直接删掉，不进回收站，删了找不回来。项目页上也不再列出。</p><div class="cPanel">${lines}</div>`
  const d=dialog('彻底删除　/　'+p.name,body+`<div class="cerror"></div><button id="keep">取消</button> <button class="danger cprimary" id="sure">彻底删除</button>`,'cForm cWipe')
  let gone=false
  d.addEventListener('close',()=>done(gone))
  $('#keep',d).onclick=()=>d.close()
  $('#sure',d).onclick=()=>doIt(d,async()=>{
   const r=await api('/api/delete',{id:p.id,key:x.key})
   if(localStorage.getItem('lastCut')===p.id)localStorage.removeItem('lastCut')
   gone=true;d.close();toast(r.left?'删掉了，有几个文件删不掉，留在 '+r.left:x.exists?'已删除':'已从项目页移除')
  })
 }))
}
export function manage(p,cut=false){
 if(cut){
  const d=dialog('管理工程　/　'+p.name,`<p>${h(p.folder)}<br>工程 ID　${h(p.id)}</p><div class="cerror"></div><hr><button id="openFolder">打开工程文件夹</button> <button id="disconnect">从项目页移除</button> <button id="wipe">彻底删除</button>`,'cForm cManager')
  $('#openFolder',d).onclick=()=>api('/api/reveal',{id:p.id}).catch(e=>toast(e.message))
  $('#disconnect',d).onclick=async()=>{if(confirm('从项目页移除这个剪辑工程？工程文件夹和原件都留在本机。')){await api('/api/unlink',{id:p.id});d.close();await refresh()}}
  $('#wipe',d).onclick=()=>doIt(d,async()=>{if(await wipe(p)){d.close();await refresh()}})
  return
 }
 const files=p.media.filter(m=>m.key)
 const d=dialog('管理工程　/　'+p.name,`<p>${h(p.entry)}<br>工程 ID　${h(p.id)}</p>
 ${files.length?`<p>版本名决定分组与撤审范围。同版分支如需分别撤审，请起不同的版本名。仅修改个人索引。</p>
 <div class="cTable"><div>文件</div><div>版本</div><div>分支</div><div>整片</div><div>当前</div><div>底版</div><div>撤审</div>
 ${files.map((m,i)=>`<div title="${h(m.rel)}">${h(m.rel)}${m.map?.length?' · 已映射':''}</div><input aria-label="版本" value="${h(m.v)}" data-version><input aria-label="分支" value="${h(m.branch)}" data-branch><input type="checkbox" data-full ${m.full?'checked':''}><input type="radio" name="latest" value="${i}" ${p.latest===m.v?'checked':''}><input type="radio" name="base" value="${i}" ${p.base===m.v?'checked':''}><input type="checkbox" data-deny ${p.withdrawn.includes(m.v)?'checked':''}>`).join('')}</div>
 <label><input type="radio" value="-1" name="base" ${!p.base?'checked':''}> 暂无底版</label>　<label><input type="radio" value="-1" name="latest"> 自动列出可看版本</label>
 <button class="primary cprimary">保存版本</button>`:''}
 <div class="cerror"></div>
 <hr><button id="reconnect">重连原件</button> <button id="disconnect">从项目页移除</button>`,'cForm cManager')
 if(files.length)$('.cprimary',d).onclick=()=>doIt(d,async()=>{
  const rows=files.map((m,i)=>({key:m.key,version:$$('[data-version]',d)[i].value,branch:$$('[data-branch]',d)[i].value,full:$$('[data-full]',d)[i].checked,withdrawn:$$('[data-deny]',d)[i].checked}))
  await api('/api/versions',{id:p.id,key:p.key,latest:+$('[name=latest]:checked',d).value,base:+$('[name=base]:checked',d).value,rows})
  d.close();await refresh()
 })
 $('#reconnect',d).onclick=()=>{d.close();bring(p)}
 $('#disconnect',d).onclick=async()=>{if(confirm('撤销这份工程的索引授权？保留原件与本机记录，重新导入会获得新的项目 ID。')){await api('/api/unlink',{id:p.id});d.close();await refresh()}}
}
const waiting=n=>n?'还有 '+n+' 条建议等 Agent 来取':''
export async function feedback(){
 // 先读好旧草稿再开窗口。开了窗再填，会把这期间写的字盖掉。
 const [old,queue]=await Promise.all([api('/api/state/suggestion'),api('/api/feedback')])
 const d=dialog('提建议',`<p>写下用着不顺手的地方，预览后发给你接入的 Agent，由它帮你在 GitHub 上提成 issue。issue 是公开的：只发预览里的文字，不带工程名、日志或画面，请勿写入私人资料。</p><label>我在做什么<textarea id="doing" rows="2" maxlength="2000"></textarea></label>
 <label>我希望怎样改<textarea id="wish" maxlength="2000" rows="3"></textarea></label>
 <label>希望保留什么<textarea id="stay" maxlength="2000" rows="2"></textarea></label>
 <label><input id="diag" type="checkbox"> 附软件版本和系统类型</label>
 <p class="muted" id="cSaved">本机草稿</p><div class="cReview" hidden><pre id="reviewText"></pre><button id="cCopy">复制</button></div><div class="cerror"></div><button id="look">预览反馈单</button> <button class="primary cprimary" disabled>发给 Agent</button><p class="muted" id="cResult">${waiting(queue.waiting)}</p>`,'cForm')
 const fields=['doing','wish','stay'],btn=$('.cprimary',d),box=$('.cReview',d),pre=$('#reviewText',d)
 fields.forEach(k=>$('#'+k,d).value=old[k]||'')
 let chain=Promise.resolve()
 const keep=()=>{
  const row=Object.fromEntries(fields.map(k=>[k,$('#'+k,d).value]))
  chain=chain.catch(()=>{}).then(()=>api('/api/state/suggestion',row)).then(()=>$('#cSaved',d).textContent='草稿已保存在本机').catch(()=>$('#cSaved',d).textContent='草稿保存失败，请重试')
  return chain
 }
 d.oninput=()=>{box.hidden=true;btn.disabled=true;keep()}
 $('#look',d).onclick=()=>{
  const [a,b,c]=fields.map(k=>$('#'+k,d).value.trim())
  if(!a&&!b)return $('.cerror',d).textContent='请先说说你的体验或建议'
  $('.cerror',d).textContent=''
  pre.textContent=['# 工作台建议',a&&'## 我在做什么\n\n'+a,b&&'## 我希望怎样改\n\n'+b,c&&'## 希望保留什么\n\n'+c,$('#diag',d).checked&&'软件 '+VERSION+' · Windows'].filter(Boolean).join('\n\n')
  box.hidden=false;btn.disabled=false
 }
 $('#cCopy',d).onclick=()=>copy(pre.textContent,'已复制反馈单').catch(()=>toast('复制失败，请选中文字后按 Ctrl+C'))
 btn.onclick=async()=>{
  await doIt(d,async()=>{
   const r=await api('/api/feedback',{text:pre.textContent})
   // 发出去的清掉，和剪辑页发意见一样。
   fields.forEach(k=>$('#'+k,d).value='');$('#diag',d).checked=false;box.hidden=true;keep()
   const a=agent()
   $('#cResult',d).textContent=(a?.busy?'已发给 Agent，它下一次调用工具时会收到，提好 issue 后会把链接告诉你。':a?.connected?'已发出。Agent 现在没在用，去对它说一句「看一下 INKing Studio 里的新建议」。':'已发出，先存在本机。还没有接入 Agent，接入后它会收到。')+(r.waiting>1?'　'+waiting(r.waiting):'')
  })
  btn.disabled=box.hidden
 }
}
async function help(name,title){
 try{const r=await api('/api/help?doc='+name);dialog(title,markdown(r.text),'cForm cHelp')}
 catch(e){toast(e.message)}
}
export function settings(c,go,clean){
 const d=dialog('设置与帮助　/　版本 '+VERSION,`<b>仅在本机运行 · 不联网</b>
 <p>只在本机保存项目索引、草稿和导出。没有账户、自动更新、上报或派单。</p>
 <div class="cPanel">${h(c?.home)}<p><button data-where="exports">打开导出</button> <button data-where="home">资料库</button></p></div>
 <h3>接入 Agent</h3><p>剪辑由你的 AI 助手来做，你在「剪辑」页跟看、写意见。把接入提示词发给它就能开始。</p>
 <p><button id="cAgent">复制接入提示词</button> <button data-help="agent">Agent 剪辑指南</button></p>
 <p><button data-help="manual">使用说明</button> <button data-help="license">软件许可</button> <button data-help="licenses">第三方组件与许可</button> <button data-where="notices">第三方许可原文</button></p>
 <p>Copyright © 2026-2027 INKing Studio contributors。INKing Studio 按 GPL-3.0 开源，可以免费使用、修改和转发，不提供任何担保。发布修改版的要求见「软件许可」。</p>
 <h3>提建议</h3><p>用着不顺手、想加什么功能，写下来发给你接入的 Agent，它会帮你在 GitHub 上提 issue。</p>
 <p><button id="cSuggest">提建议</button></p>
 ${PACKS.length?'<h3>特化功能</h3><p>通用剪辑之外、面向某一类制作的功能，默认关闭。切换后页面会重新载入。</p>':''}
 ${PACKS.map(f=>`<label><input type="checkbox" data-feature="${f.id}" ${enabled(f.id)?'checked':''}> ${f.name}</label><p class="muted">${f.detail}</p>`).join('')}
 <h3>剪辑页</h3><p>空格播放或暂停，← → 逐帧，J / K / L 倒放、停、快进，V 和上一步对比，M 写意见，F1 看全部快捷键。点中片段或在画面上拖框，写下要改和要保留的地方，发给 Agent。</p>
 <p>「导入新版本」把别处剪好的成片排成新的一步。「导出成片」把正在看的这一步导出成 MP4，记进「历史版本」。「导出修改单」把意见连同画面存成 Markdown 和图片，里面可能有本地路径，转交前请核对。</p>
 <button id="cExit">退出</button>`,'cForm')
 $$('[data-where]',d).forEach(b=>b.onclick=()=>folder(b.dataset.where).catch(e=>toast(e.message)))
 $$('[data-help]',d).forEach(b=>b.onclick=()=>help(b.dataset.help,b.textContent))
 $('#cAgent',d).onclick=()=>agentSetup().catch(e=>toast(e.message))
 $('#cSuggest',d).onclick=()=>{d.close();feedback().catch(e=>toast(e.message))}
 $$('[data-feature]',d).forEach(b=>b.onchange=()=>doIt(d,async()=>{await clean();await toggle(b.dataset.feature,b.checked);location.reload()}))
 // 先存好没发出去的内容，再停服务。正在导出或渲染预览的马上停下。窗口能关就顺手关掉。
 $('#cExit',d).onclick=async()=>{await clean();await api('/api/exit',{close:true});d.close();document.body.innerHTML='<div class="loading">INKing Studio 已退出，可以关闭这个窗口。</div>';window.close()}
}
