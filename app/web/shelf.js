// 素材库窗口。
import {$,$$,dialog,api,esc as h,enc,view,isMovie,isImage,basename} from './common.js'

const endpoint='/api/shelf/'
const options=(list,current)=>list.map(([k,v])=>`<option value="${h(k)}" ${current===k?'selected':''}>${h(v)}</option>`).join('')
const size=n=>n>=1073741824?(n/1073741824).toFixed(2)+' GB':n>=1048576?(n/1048576).toFixed(1)+' MB':Math.ceil(n/1024)+' KB'
const check=(id,name,yes,tip='')=>`<label><input type="checkbox" value="${h(id)}" ${yes?'checked':''}><span>${h(name)}</span><small>${h(tip)}</small></label>`
const visible=r=>isImage(r.path)||isMovie(r.path)
const canOpen=r=>visible(r)||/\.(wav|mp3|flac|m4a|ogg|aac|srt|lrc|txt|md|ass)$/i.test(r.path)
const stamp=n=>new Date(n).toLocaleString('zh-CN',{hour12:false})
const badge=r=>r.ext.toUpperCase()
const label=k=>({图片:'图片素材',模型:'模型素材',音频:'音频素材',视频:'视频素材',字体:'字体素材'}[k]||k)
function relatedPhotos(rows){
 const dirs=new Map()
 for(const r of rows)if(r.kind==='模型')dirs.set(r.path.slice(0,-r.name.length),[])
 if(!dirs.size)return
 for(const r of rows)if(isImage(r.name))dirs.get(r.path.slice(0,-r.name.length))?.push(r)
 for(const r of rows){
   if(r.kind!=='模型')continue
   const pics=dirs.get(r.path.slice(0,-r.name.length)),stem=r.name.slice(0,-r.ext.length-1).toLowerCase()
   const weight=t=>t.name.toLowerCase().startsWith(stem+'.')?0:/^(preview|poster|预览|封面)\./i.test(t.name)?1:/^(demo|final|forge|0\d_)/i.test(t.name)?2:3
   r.photo=pics.slice().sort((a,b)=>weight(a)-weight(b)||a.name.localeCompare(b.name))[0]
 }
}
function preview(r){
 const mark=`<span class="sh-mark"><b>${h(badge(r))}</b><small>${h(label(r.kind))}</small></span>`
 r=r.photo||r
 return visible(r)?`<img alt="" decoding="async" data-src="/thumb?path=${enc(r.path)}&amp;t=0&amp;alpha=1&amp;s=${r.ms}">`+mark:mark
}
function mixed(rows){
 const buckets=new Map()
 for(const r of rows){
   if(!buckets.has(r.src))buckets.set(r.src,[])
   buckets.get(r.src).push(r)
 }

 const shuffled=[]
 let i=0
 while(shuffled.length<rows.length){
   for(const a of buckets.values())if(i<a.length)shuffled.push(a[i])
   i++
 }
 return shuffled
}

export function openShelf({purpose='',use}={}){
 const d=dialog('素材库',`<div class="sh-state">读取本机素材目录…</div>`,'sh-dialog')
 d.setAttribute('aria-label','素材库')
 const root=$('.dbody',d)
 const mainTitle=$('.dtop strong',d)
 mainTitle.insertAdjacentHTML('afterend',`<span class="sh-sub">${purpose==='candidate'?'选择比稿用的图片或视频':purpose?'为美术资产选择原件':'本机原件　/　按来源索引'}</span><span class="grow"></span><button data-sh-personal>＋ 添加素材</button><button data-sh-reload>↻ 刷新素材</button>`)
 const $d=s=>$(s,d)
 let data,config,rows=[],sources,sourceMap,groups,stars,byKey,all,filtered=[],limit=36,current=null,marked=new Set(),processing=false,serial=0
 let mode='type',type='',style='',origin='',scope='素材',q='',fav=false,sort='分散展示',timer
 try{mode=localStorage.getItem('ink.shelf.view')==='style'?'style':'type'}catch{}
 const observer=new IntersectionObserver(es=>{for(const e of es)if(e.isIntersecting&&e.target.isConnected){
   let im=e.target;observer.unobserve(im);im.onload=()=>im.classList.add('ready');im.onerror=()=>{im.title='无法取图，请检查原件后刷新';im.parentNode?.classList.add('sh-failed')};im.src=im.dataset.src
 }},{rootMargin:'80px'})
 d.addEventListener('close',()=>{observer.disconnect();clearTimeout(timer)})
 const observe=area=>$$('img[data-src]',area).forEach(im=>observer.observe(im))
 const help=txt=>{if($d('.sh-info'))$d('.sh-info').textContent=txt}
 const srcName=id=>sourceMap.get(id)?.name||id
 const styleNames=r=>r.tags.map(id=>groups.get(id)?.name).filter(Boolean).join(' · ')||'未分组'
 function sync(){
   groups=new Map(config.groups.map(g=>[g.id,g]));stars=new Set(config.stars)
   if(style&&style!=='none'&&!groups.has(style))style=''
   const defaults=new Map(sources.map(s=>[s.id,config.groups.filter(g=>g.sources.includes(s.id)).map(g=>g.id)]))
   for(let r of rows){r.tags=config.tags[r.key]??defaults.get(r.src);r.words=[r.path,r.source,label(r.kind),styleNames(r)].join(' ').toLowerCase()}
 }
 async function save(change){
   if(processing)throw Error('正在保存，请稍后再试')
   processing=true
   try{
     config=await api(endpoint+'meta',{rev:config.rev,...change})
     sync()
   }finally{processing=false}
 }
 async function load(refresh){
   const gen=++serial
   $d('[data-sh-personal]').disabled=$d('[data-sh-reload]').disabled=true
   root.inert=true
   help('正在更新本机索引…')
   try{
     const [res,cfg]=await Promise.all([api(endpoint+'items'+(refresh?'?refresh=1':'')),api(endpoint+'meta')])
     if(!d.open||gen!==serial)return
     data=res;config=cfg;sources=data.sources;sourceMap=new Map(sources.map(k=>[k.id,k]))
     rows=res.rows.map(([key,src,rel,kind,area,bytes,ms,rank])=>{
       const path=sourceMap.get(src).path+'\\'+rel
       return {key,src,rel,kind,area,bytes,ms,rank:rank+(kind==='图片'?0:kind==='模型'?1:3),path,source:srcName(src),name:basename(path),ext:path.split('.').pop()}
     })
     byKey=new Map(rows.map(r=>[r.key,r]))
     marked=new Set([...marked].filter(k=>byKey.has(k)))
     relatedPhotos(rows);sync();all=rows.slice().sort((a,b)=>a.rank-b.rank||b.ms-a.ms||a.rel.localeCompare(b.rel))
     render()
     if(res.errors.length)help('未能读取 '+res.errors.length+' 个位置，部分素材未显示。请检查后刷新。')
     else if(refresh)help('索引已刷新 · '+stamp(Date.parse(res.time)))
   }catch(e){
     if(!data)root.textContent='暂时无法读取素材。'+e.message+'，请点上方刷新。'
     else help(e.message)
   }finally{if(d.open&&gen===serial){root.inert=false;$d('[data-sh-personal]').disabled=$d('[data-sh-reload]').disabled=false}}
 }
 async function reveal(path,elem){
   try{
     const res=await api(endpoint+'reveal',{path})
     elem.textContent=res.test?'隔离测试 · 路径已核对':path===sourceMap.get('personal')?.path?'已打开':'已定位'
   }catch(e){elem.textContent='无法定位，请刷新';elem.title=e.message}
 }
 function personal(){
   if(!data)return
   const path=sourceMap.get('personal').path
   const m=dialog('添加个人素材',`<p>将图片、模型、视频、音频、字体等原件放入下方个人目录，可以自建子目录。已接入的歌曲工程无需再次复制。</p><p class="break mint">${h(path)}</p><p>放好后点「刷新个人素材」。工作台只读原件，分类和收藏保存在工作台数据库。不会运行模型或安装字体。</p><div class="row wrap"><button data-reveal>打开个人目录</button><button data-copy>复制目录</button><button class="primary" data-done>刷新个人素材</button></div>`)
   $('[data-reveal]',m).onclick=e=>reveal(path,e.currentTarget)
   $('[data-copy]',m).onclick=e=>copy(path,e.currentTarget)
   $('[data-done]',m).onclick=()=>{m.close();reset();origin='personal';load(true)}
 }
 $d('[data-sh-personal]').onclick=personal
 $d('[data-sh-reload]').onclick=()=>load(true)
 async function copy(text,b){
   try{await navigator.clipboard.writeText(text);b.textContent='已复制'}catch{b.textContent='请手动复制下方路径'}
 }
 function reset(){fav=false;q=style=type=origin='';scope='素材';limit=36;current=null;marked.clear()}
 function render(){
   const areas=[['素材','制作素材'],['','全部来源'],['参考','参考资料'],['审片','审片文件'],['过程','过程稿'],['核验','核验图与记录']]
   root.innerHTML=`<div class="sh-body">
     <aside class="sh-facets"><div class="sh-tabs"><button data-mode="type">按类型</button><button data-mode="style">按风格</button></div><div class="sh-list"></div>
     <div class="sh-tools"><button data-create>＋ 新建风格</button><button data-manage>管理风格</button></div></aside>
     <section class="sh-center">
     <div class="sh-filters"><input type="search" aria-label="搜索素材" value="${h(q)}" placeholder="搜索文件名、项目、格式、风格…">
     <select aria-label="来源项目" data-origin>${options([['','全部项目'],...sources.map(s=>[s.id,s.name])],origin)}</select>
     <select data-scope aria-label="资料范围">${options(areas,scope)}</select>
     <select data-cross aria-label="交叉筛选"></select><button data-fav>☆ 收藏</button></div>
     <div class="sh-subbar"><strong></strong><span class="grow"></span><button data-clear class="flat">重置筛选</button><select aria-label="排序" data-sort>${options(['分散展示','最新修改','文件名','文件大小'].map(x=>[x,x]),sort)}</select></div>
     <div class="sh-scroll"><div class="sh-gallery"></div><button class="sh-more" hidden>查看更多</button></div>
     <div class="sh-bottom"><button data-batch>选本页</button><button data-unmark hidden>取消选择</button><button data-tag hidden class="primary"></button><span class="sh-info" role="status"></span></div></section>
     <aside class="sh-detail"></aside></div>`
   $d('input[type=search]').oninput=e=>{q=e.target.value;clearTimeout(timer);timer=setTimeout(()=>refresh(),140)}
   $d('[data-origin]').onchange=e=>{origin=e.target.value;refresh()}
   $d('[data-scope]').onchange=e=>{scope=e.target.value;refresh()}
   $d('[data-cross]').onchange=e=>{if(mode==='type')style=e.target.value;else type=e.target.value;refresh()}
   $d('[data-sort]').onchange=e=>{sort=e.target.value;refresh()}
   $d('[data-fav]').onclick=()=>{fav=!fav;refresh()}
   $d('[data-clear]').onclick=()=>{reset();render()}
   $d('[data-manage]').onclick=()=>manage(style&&groups.has(style)?style:config.groups[0]?.id)
   $d('[data-create]').onclick=()=>manage()
   $$('[data-mode]',d).forEach(b=>b.onclick=()=>{
     mode=b.dataset.mode;try{localStorage.setItem('ink.shelf.view',mode)}catch{}
     refresh()
   })
   $d('.sh-list').onclick=e=>{
     const b=e.target.closest('[data-facet]')
     if(!b)return
     if(mode==='type')type=b.dataset.facet;else style=b.dataset.facet
     refresh()
   }
   $d('.sh-gallery').onclick=e=>{
     const b=e.target.closest('[data-sh-item]')
     if(!b)return
     if(e.target.closest('input')){const k=b.dataset.shItem;e.target.checked?marked.add(k):marked.delete(k);batch();return}
     current=b.dataset.shItem;select()
   }
   $d('.sh-gallery').ondblclick=e=>{const b=e.target.closest('[data-sh-item] button');if(b){const r=byKey.get(current);if(r&&(r.photo||canOpen(r)))view(r.photo?.path||r.path)}}
   $d('[data-batch]').onclick=()=>{for(const r of filtered.slice(0,limit))marked.add(r.key);batch()}
   $d('[data-unmark]').onclick=()=>{marked.clear();batch()}
   $d('[data-tag]').onclick=()=>tag([...marked])
   $d('.sh-more').onclick=()=>{const before=limit;limit+=36;paint(before)}
   refresh()
 }
 function batch(){
   const n=marked.size
   for(let b of $$('[data-sh-item]',d)){
     const yes=marked.has(b.dataset.shItem)
     b.classList.toggle('marked',yes);$('input',b).checked=yes
   }
   $d('[data-unmark]').hidden=$d('[data-tag]').hidden=!n
   $d('[data-batch]').disabled=!filtered.length
   $d('[data-tag]').textContent='设置风格 · '+n+' 件'
   help(n?'跨筛选保留所选 · 当前结果内 '+filtered.filter(r=>marked.has(r.key)).length+' 件':'本机索引　'+data.time.slice(11,16)+'　·　'+rows.length.toLocaleString()+' 件')
 }
 function refresh(keep=false){
   if(!d.open||!all)return
   clearTimeout(timer)
   const kws=q.toLowerCase().trim().split(/\s+/).filter(Boolean)
   const facets=new Map(),counts=new Map()
   const typeView=mode==='type'
   const types=[['','全部类型'],...data.kinds.map(k=>[k,label(k)])]
   const styles=[['','全部风格'],...config.groups.map(g=>[g.id,g.name]),['none','未分组']]
   const cross=typeView?styles:types,side=typeView?types:styles
   const plus=(map,k)=>map.set(k,(map.get(k)||0)+1)
   filtered=[]
   for(let r of all){
     if(origin&&r.src!==origin||scope&&r.area!==scope||fav&&!stars.has(r.key)||kws.some(x=>!r.words.includes(x)))continue
     const okT=!type||r.kind===type,okS=!style||(style==='none'?!r.tags.length:r.tags.includes(style))
     if(okS){plus(facets,'');plus(facets,r.kind)}
     if(okT){plus(counts,'');if(!r.tags.length)plus(counts,'none');for(let k of r.tags)plus(counts,k)}
     if(okT&&okS)filtered.push(r)
   }
   if(sort==='分散展示')filtered=mixed(filtered)
   if(sort==='最新修改')filtered.sort((a,b)=>b.ms-a.ms)
   if(sort==='文件名')filtered.sort((a,b)=>a.name.localeCompare(b.name,'zh-CN'))
   if(sort==='文件大小')filtered.sort((a,b)=>b.bytes-a.bytes)
   const count=typeView?facets:counts
   $d('[data-cross]').innerHTML=options(cross,typeView?style:type)
   $d('[data-fav]').classList.toggle('on',fav);$d('[data-fav]').textContent=fav?'★ 收藏':'☆ 收藏'
   $$('[data-mode]',d).forEach(b=>b.setAttribute('aria-pressed',String(b.dataset.mode===mode)))
   $d('.sh-list').innerHTML=side.map(([k,v])=>{
     const grp=!typeView&&groups.get(k)
     return `<button data-facet="${h(k)}" aria-pressed="${k===(typeView?type:style)}"><span>${h(v)}</span><time>${(count.get(k)||0).toLocaleString()}</time>${grp?`<small>${h(grp.sources.map(srcName).join(' · ')||'手动归组')}${grp.sources.length?'　':''}</small>`:''}</button>`
   }).join('')
   const title=[type&&label(type),style&&(groups.get(style)?.name||'未分组')].filter(Boolean).join(' × ')||'全部'
   $d('.sh-subbar strong').textContent=title+'　'+filtered.length.toLocaleString()+' 件'
   if(!keep){limit=36;$d('.sh-scroll').scrollTop=0}
   const saved=keep?$d('.sh-scroll').scrollTop:0
   if(!filtered.slice(0,limit).some(r=>r.key===current))current=filtered[0]?.key
   observer.disconnect()
   paint(0);select();$d('.sh-scroll').scrollTop=saved
 }
 function paint(start){
   const grid=$d('.sh-gallery')
   if(!start)grid.replaceChildren()
   if(!filtered.length)grid.innerHTML=`<div class="sh-state">当前筛选下没有素材。<br>可清空关键词、切换到「全部来源」或重置筛选。</div>`
   grid.insertAdjacentHTML('beforeend',filtered.slice(start,limit).map(r=>`<div data-sh-item="${r.key}">
     <button title="${h(r.path)}"><div class="sh-art">${preview(r)}<i>${r.photo?'同目录参考 · ':''}${h(badge(r))}</i></div>
     <div class="sh-title"><b>${stars.has(r.key)?'★ ':''}${h(r.name)}</b><small>${h(r.source)} · ${h(r.area)}</small></div></button>
     <input type="checkbox" aria-label="选择 ${h(r.name)}"></div>`).join(''))
   observe(grid)
   $d('.sh-more').hidden=filtered.length<=limit
   $d('.sh-more').textContent='再看 '+Math.min(36,filtered.length-limit)+' 件　·　剩余 '+(filtered.length-limit)
   batch()
 }
 function select(){
   for(const b of $$('[data-sh-item]',d))$('button',b).setAttribute('aria-pressed',String(b.dataset.shItem===current))
   const r=byKey.get(current),aside=$d('.sh-detail')
   if(!r){aside.innerHTML='<div class="sh-state">选中素材看原件信息</div>';return}
   const open=canOpen(r)
   const useOK=use&&(purpose!=='candidate'||visible(r))&&(isMovie(r.path)&&purpose==='candidate'||r.bytes<=104857600)
   const tagName=styleNames(r)
   aside.innerHTML=`<div class="row"><small>${h(r.kind)}　/　${h(badge(r))}</small><span class="grow"></span><button class="flat" data-star>${stars.has(r.key)?'★ 已收藏':'☆ 收藏'}</button></div>
     <button class="sh-art sh-hero" data-open ${open||r.photo?'':'disabled'}>${preview(r)}${r.photo?'<i>同目录参考图　↗</i>':open?'<i>'+ (isMovie(r.path)||r.kind==='音频'?'▷ 播放':'查看原件　↗')+'</i>':''}</button>
     <h2>${h(r.name)}</h2>${r.photo?`<small>同目录参考　${h(r.photo.name)} · 未加载模型</small>`:''}
     <div class="sh-prop"><small>来自</small><b>${h(r.source)} · ${h(r.area)}</b><small>大小</small><span>${size(r.bytes)}</span><small>修改</small><span>${h(stamp(r.ms))}</span></div>
     <div class="sh-sep"><div class="row"><small>${config.tags[r.key]?'手动指定':'按项目归组'}</small><span class="grow"></span><button data-edit>设置风格</button></div><b>${h(tagName)}</b></div>
     ${use?`<button class="primary sh-use" data-use ${useOK?'':'disabled'}>${purpose==='candidate'?'带入比稿候选':'带入原件登记'}</button>${useOK?'':`<small>${purpose==='candidate'&&!visible(r)?'请选择可预览的图片或视频。':'超过原件登记上限 100 MiB。'}</small>`}`:''}
     <div class="sh-sep"><div class="row wrap"><button data-locate>定位原件</button><button data-copy>复制路径</button></div><div class="sh-path">${h(r.path)}</div></div>
     <small>${open?'':'该格式仅索引，可定位原件。'}${r.area==='参考'?'参考资料仅供研究技法，不作垫图。':'原件只读，使用前请核对来源与授权。'}</small>`
   aside.scrollTop=0
   observe(aside)
   $d('[data-open]').onclick=()=>r.photo?view(r.photo.path):open&&view(r.path)
   $d('[data-locate]').onclick=e=>reveal(r.path,e.currentTarget)
   $d('[data-copy]').onclick=e=>copy(r.path,e.currentTarget)
   $d('[data-edit]').onclick=()=>tag([r.key])
   $d('[data-star]').onclick=async()=>{try{await save({op:'star',keys:[r.key],value:!stars.has(r.key)});refresh(true)}catch(e){help(e.message)}}
   if(useOK)$d('[data-use]').onclick=()=>{d.close();use({...r,style:tagName})}
 }
 function manage(id){
   const m=dialog('管理风格',`<div class="sh-form"></div>`)
   const panel=$('.sh-form',m)
   function draw(key){
     const g=groups.get(key)
     panel.innerHTML=`<div class="row"><select aria-label="编辑风格" class="grow">${options([['','＋ 新建风格'],...config.groups.map(x=>[x.id,x.name])],key||'')}</select>
     ${g?'<button data-delete>删除这组</button>':''}</div><input name="groupName" maxlength="32" placeholder="风格名称，例如 旧报纸拼贴" value="${h(g?.name)}">
     <p>自动归入这组的项目</p><div class="sh-checks">${sources.map(s=>check(s.id,s.name,g?.sources.includes(s.id))).join('')}</div>
     <small>同一项目可属于多组。手动设置过的素材会保留单独分类。不选项目时，可逐件或批量归组。</small>
     <div class="row wrap"><span role="alert" class="warn grow"></span><button class="primary" data-save>${g?'保存风格':'建立风格'}</button></div>`
     $('select',panel).onchange=e=>draw(e.target.value)
     const persist=async change=>{
       try{
         await save(change);m.close()
         if(!g){mode='style';style=change.sources.length?config.groups.at(-1).id:'';type='';origin='';q='';fav=false;scope='素材';render()}
         else refresh(true)
         help(change.op==='remove'?'仅移除分类，原件保留':!g&&!change.sources.length?'新风格已建立。勾选素材后点「设置风格」即可归入。':'风格分类已保存')
       }catch(e){$('[role=alert]',panel).textContent=e.message}
     }
     $('[data-save]',panel).onclick=()=>persist({op:'group',group:g?.id||null,name:$('input[name=groupName]',panel).value,sources:$$('input:checked',panel).map(b=>b.value)})
     if(g)$('[data-delete]',panel).onclick=()=>{
       const confirm=dialog('删除风格组',`<p>删除「${h(g.name)}」及该组的归类记录？其他风格和原件保留，手动指定的素材不自动恢复项目归组。</p><button data-remove>仅删除这个分类</button>`)
       $('[data-remove]',confirm).onclick=()=>{confirm.close();persist({op:'remove',group:g.id})}
     }
     if(!g)$('input',panel).focus()
   }
   draw(id)
 }
 function tag(keys){
   const rs=keys.map(k=>byKey.get(k)).filter(Boolean)
   const m=dialog('设置风格 · '+rs.length+' 件',`<div class="sh-form"><p>${rs.length===1?h(rs[0].name):'以下选择会替换全部所选素材的风格。默认勾选它们共有的风格。'}</p>
     <div class="sh-checks">${config.groups.map(g=>check(g.id,g.name,rs.every(r=>r.tags.includes(g.id)),rs.length===1?'':rs.filter(r=>r.tags.includes(g.id)).length+' 件')).join('')||'可先新建风格'}</div>
     <small>可多选。全部不选则标为「未分组」。恢复按项目归组会清除所选素材的手动分类。</small><div class="row wrap"><button data-auto>恢复按项目归组</button><span class="grow"></span><button data-apply class="primary">${rs.length>1?'替换所选风格':'保存风格'}</button></div><span role="alert" class="warn"></span></div>`)
   const apply=async tags=>{
     try{await save({op:'tag',keys,tags});m.close();keys.forEach(k=>marked.delete(k));refresh(true);help('已更新 '+keys.length+' 件素材的风格')}
     catch(e){$('[role=alert]',m).textContent=e.message}
   }
   $('[data-apply]',m).onclick=()=>apply($$('input:checked',m).map(b=>b.value))
   $('[data-auto]',m).onclick=()=>apply(null)
 }
 load(false)
 return d
}
