// 顶栏「历史版本」：人在剪辑页点「导出成片」导出的，一次一版，按 V1、V2 往下数。
// 导入的成片和 Agent 每改一次的小步在剪辑页左边的步骤里看。Agent 自己导出的只有文件，不列。
import {$,$$,api,esc,enc,dialog,toast,basename} from './common.js'

const time=s=>String(s||'').replace('T',' ').slice(0,16)

export async function showVersions(selectedId,open){
  const projects=(await api('/api/timeline/projects')).projects.sort((a,b)=>b.updated.localeCompare(a.updated))
  if(!projects.length)return dialog('历史版本','<p>还没有剪辑工程。在剪辑页点「导出成片」以后，导出的每一版会列在这里。</p>')
  let p=projects.find(x=>x.id===selectedId)||projects[0],serial=0
  const d=dialog('历史版本',`<div class="vhGrid">
    <section class="vhRail"><div class="vhCount">剪辑工程　${projects.length}</div><div class="vhIndex">${projects.map((x,i)=>`<button data-vh-index="${i}"><b>${esc(x.name)}</b><small>${x.versions.length?x.versions.length+' 版':'还没有'}</small></button>`).join('')}</div></section>
    <section class="vhDetail"><div class="vhTitle"></div><div class="vhRows"></div></section></div>
    <div class="vhFoot"><span>每导出一次成片记一版。Agent 每改一次的小步在剪辑页左边的步骤里</span></div>`,'versionBrowser')
  const index=$('.vhIndex',d),title=$('.vhTitle',d),rows=$('.vhRows',d)
  async function choose(){
    const mine=++serial
    for(const b of $$('[data-vh-index]',d))b.setAttribute('aria-pressed',String(projects[+b.dataset.vhIndex]===p))
    title.innerHTML=`<div><h2>${esc(p.name)}</h2><span class="vhTotal">${p.versions.length} 版 · 共 ${p.head} 步</span></div>`
    const list=(await api('/api/timeline/versions?id='+enc(p.id))).versions.slice().reverse()
    if(mine!==serial)return
    rows.innerHTML=list.map(v=>`<div class="vhRecord"><div class="vhRow">
      <span class="vhThumb">${v.exists?`<img alt="" data-pic src="/thumb?path=${enc(v.path)}&t=0.5&s=${enc(v.created)}">`:'文件不在了'}</span>
      <span class="vhText"><span class="vhTags"><span>V${v.v}</span><span>第 ${v.step} 步</span></span><b>${esc(basename(v.path))}</b><small>${esc(v.path)}</small></span>
      <span class="vhAction"><button data-step="${v.step}">在剪辑页看</button><button data-reveal="${v.v}" ${v.exists?'':'disabled'}>打开所在位置</button><time>${esc(time(v.created))}</time></span>
    </div></div>`).join('')||'<div class="vhEmpty">还没有版本。在剪辑页点「导出成片」，会记在这里。</div>'
    $$('[data-pic]',rows).forEach(pic=>{pic.onload=()=>pic.classList.add('ready');pic.onerror=()=>pic.remove()})
    rows.scrollTop=0
  }
  index.onclick=e=>{const b=e.target.closest('[data-vh-index]');if(b){p=projects[+b.dataset.vhIndex];choose().catch(err=>toast(err.message))}}
  rows.onclick=e=>{
    const s=e.target.closest('[data-step]')
    if(s){d.close();return open(p.id,+s.dataset.step)}
    const r=e.target.closest('[data-reveal]')
    if(r)api('/api/timeline/reveal',{id:p.id,v:+r.dataset.reveal}).catch(err=>toast(err.message))
  }
  await choose()
  return d
}
