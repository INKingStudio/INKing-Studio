import {$,$$,api,esc,toast,enc,dialog,file,basename} from './common.js'
import {mount,settings,connectNavigation} from './shell.js'
import {openShelf} from './shelf.js'
import {showVersions} from './versions.js'
import {load} from './features.js'
import {loadPrefs} from './prefs.js'
import {cutPage} from './cut.js'
import {loadAgent,follow} from './start.js'
import './menu.js'
const root=$('#root')
connectNavigation(go)
let catalog, clean, mode, opening=0, mounting, renderHome
window.addEventListener('unhandledrejection',e=>toast(e.reason?.message||'操作未完成，请重试',6500))
function projectInfo(p,decisions=[]){
  const cur=p.media.filter(m=>m.v===p.latest)
  const d=dialog(p.name+'　工程资料', `
    <h3>${esc(p.latest)}　${esc(p.status)}</h3><p class="facts">${esc(p.evidence)}</p><p class="muted break">${esc(p.folder)}</p>
    <div class="report"><h3>版本</h3>对照 ${esc(p.base||'待选')}　撤审 ${esc(p.withdrawn.join('、')||'未见记录')}</div>
    <div class="report"><h3>本版文件 · 仅列已索引的视频</h3>${cur.slice(0,12).map(m=>'<div>'+esc(m.kind)+'　'+file(m.path)+'</div>').join('')||'<span class="muted">本版还没有索引到视频</span>'}</div>
    <div class="report"><h3>人工确认 · 仅限记录范围</h3>${decisions.map(rec=>'<p>'+esc(rec.summary)+' · '+esc(rec.date)+'</p>').join('')||'工作台暂无确认记录'}</div>
    <p class="muted">索引时间　${esc(p.indexed)}</p>
    <button id="findMore">查本项目全部文件</button>`)
  $('#findMore',d).onclick=()=>findFiles(p)
}
function findFiles(p){
  const d=dialog('查资料　'+p.name,'<div class="row"><input class="grow" placeholder="按文件名、版本或相对路径查找"><select aria-label="文件类型"><option>全部</option><option>影像</option><option>图像</option><option>音频</option><option>源码</option></select></div><div class="filelist"></div><button id="more" hidden>再看 120 条</button>')
  const list=$('.filelist',d),input=$('input',d),kind=$('select',d),more=$('#more',d)
  let skip=0,idx=0,timer
  async function run(reset=true){
    const i=++idx
    if(reset){skip=0;list.textContent='读取中…'}
    const files=await api('/api/find?id='+enc(p.id)+'&kind='+enc(kind.value)+'&q='+enc(input.value)+'&skip='+skip)
    if(i!==idx)return
    if(reset)list.innerHTML=''
    list.insertAdjacentHTML('beforeend',files.slice(0,120).map(path=>file(path,p.single?basename(path):path.slice(p.folder.length+1))).join('')||'未找到文件')
    more.hidden=files.length<121;skip+=120
  }
  more.onclick=()=>run(false);kind.onchange=()=>run();input.oninput=()=>{clearTimeout(timer);timer=setTimeout(run,160)};run();input.focus()
}
// 每次回到首页都重新读一遍项目，Agent 在别处新建的工程也能列出来。
async function home(token){
  const [recent,cuts,fresh]=await Promise.all([api('/api/recent'),api('/api/timeline/projects'),api('/api/catalog'),loadAgent()])
  if(token!==opening)return
  catalog=fresh
  renderHome=()=>{if(token===opening)mount(root,catalog,recent,go,projectInfo,cuts.projects)}
  renderHome()
}
// 首页开着时隔几秒问一次项目列表变了没有，Agent 新建的工程会自己出现。
let checking=false
setInterval(async()=>{
  if(checking||mode!=='home'||!renderHome||document.hidden)return
  checking=true
  try{
    const token=opening,{n}=await api('/api/catalog/n').catch(()=>({n:catalog?.n}))
    if(n!==catalog?.n&&token===opening&&renderHome)await home(token)
  }finally{checking=false}
},2500)
// opts.step：从「历史版本」点进剪辑页时要看的那一步。
async function go(next,id,opts={}){
  const token=++opening
  // 点得快时前一页还在装。等它装完才收拾得干净，不然它会接着在后台跑，或者盖到新的一页上。
  await mounting?.catch(()=>{})
  if(clean)await clean()
  clean=null
  if(token!==opening)return
  $('#saved').textContent='';root.scrollTop=0;root.innerHTML='<div class="loading">正在读取本机工程…</div>'
  mode=next;renderHome=null
  $$('nav button').forEach(b=>b.classList.toggle('on',b.id===next))
  if(!catalog)catalog=await api('/api/catalog')
  if(token!==opening)return
  $('#env').textContent=catalog.test?'独立验收库':''
  if(next==='cut'){clean=await (mounting=cutPage(root,id,go,opts));return}
  return home(token)
}
$('#brand').onclick=$('#home').onclick=()=>go('home')
$('#cut').onclick=()=>go('cut',localStorage.getItem('lastCut'))
const pausePreview=()=>$('#film')?.pause()
$('#shelf').onclick=()=>{pausePreview();openShelf()}
$('#versions').onclick=()=>{
  pausePreview()
  showVersions(mode==='cut'?$('#cutProject')?.value:localStorage.getItem('lastCut'),(id,step)=>{localStorage.setItem('lastCut',id);return go('cut',id,{step})})
}
$('#refresh').onclick=async e=>{
  const b=e.currentTarget;b.disabled=true;b.textContent='刷新中…'
  try{
    catalog=await api('/api/refresh',{})
    if(mode==='home'&&renderHome)await home(opening)
    // 剪辑页里有没发出去的内容时不重开页面，写好的和选好的都留着。
    else if(!clean?.busyWriting?.())await go(mode,$('#cutProject')?.value)
    toast(catalog.warnings.join(' · ')||'已重新读取本机工程')
  }finally{b.textContent='↻';b.disabled=false}
}
$('#manual').onclick=()=>{pausePreview();settings(catalog,go,()=>clean?.())}
await Promise.all([load(),loadPrefs()])
follow({
  changed:()=>{if(mode==='home')renderHome?.();else clean?.agentChanged?.()},
  show:{ready:()=>(mode==='home'||mode==='cut'&&!clean?.busyWriting?.())&&!document.querySelector('dialog[open]:not(.cAgent)'),
    go:id=>{localStorage.setItem('lastCut',id);go('cut',id).catch(e=>toast(e.message))}}
})
const direct=location.hash.match(/^#cut\/([A-Za-z0-9_-]+)$/)
go(direct?'cut':'home',direct?.[1]).catch(e=>{root.innerHTML='<div class="loading">'+esc(e.message)+'　请检查本机服务并刷新页面。</div>'})
