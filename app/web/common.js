export const $ = (s,el=document)=>el.querySelector(s)
export const $$ = (s,el=document)=>[...el.querySelectorAll(s)]
export const esc = v=>String(v??'').replace(/[&<>"']/g,c=>({'&':'&amp;','<':'&lt;','>':'&gt;','"':'&quot;',"'":'&#39;'}[c]))
export const enc=encodeURIComponent
export const media=p=>'/media?path='+enc(p)
export const basename=p=>p?.split(/[\\/]/).pop()||''
export const isImage=p=>/\.(jpg|jpeg|png|webp|gif|bmp)$/i.test(p)
export const isMovie=p=>/\.(mp4|m4v|mov|webm|mkv)$/i.test(p)
export const tc=t=>{
  if(!Number.isFinite(t))return '待定位'
  const ms=Math.round(Math.max(t,0)*1000)
  return String(Math.floor(ms/60000)).padStart(2,'0')+':'+String(Math.floor(ms/1000)%60).padStart(2,'0')+'.'+String(ms%1000).padStart(3,'0')
}
export async function api(url,data){
  const r=await fetch(url,data===undefined?{}:{method:'POST',headers:{'Content-Type':'application/json','X-Studio':'INK'},body:JSON.stringify(data)})
  const o=await r.json()
  if(!r.ok)throw Error(o.error||'请检查本机服务')
  return o
}
export const VERSION=(await api('/api/health')).version
let timer
export function toast(msg,duration=3500){
  const e=$('#toast')
  e.textContent=msg;e.hidden=false;clearTimeout(timer)
  timer=setTimeout(()=>e.hidden=true,duration)
}
export function dialog(title,html,w=''){
  const d=document.createElement('dialog')
  d.className=w
  d.innerHTML='<div class="dtop"><strong>'+esc(title)+'</strong><button class="close" aria-label="关闭">×</button></div><div class="dbody">'+html+'</div>'
  document.body.append(d)
  $('.close',d).onclick=()=>d.close()
  d.onclose=()=>{d.querySelectorAll('video,audio').forEach(v=>v.pause());d.remove()}
  d.showModal()
  return d
}
// 只认说明文档用到的写法：标题、列表、表格、代码、粗体和链接。链接只显示地址，不打开网页。
export function markdown(source){
  const inline=s=>esc(s).replace(/`([^`]+)`/g,'<code>$1</code>').replace(/\*\*(.+?)\*\*/g,'<b>$1</b>')
    .replace(/\[([^\]]+)\]\(([^)]+)\)/g,(all,text,url)=>/^https?:/.test(url)?text+'（'+url+'）':text)
  const out=[],open=[]
  const shut=depth=>{while(open.length>depth)out.push('</li></'+open.pop()+'>')}
  let code=null,para=[],table=null
  // 连续的几行是同一段，空行才分段。
  const flush=()=>{if(para.length)out.push('<p>'+inline(para.join(' '))+'</p>');para=[]}
  const endTable=()=>{
    if(table)out.push('<table>'+table.map((cells,i)=>'<tr>'+cells.map(c=>i?'<td>'+inline(c)+'</td>':'<th>'+inline(c)+'</th>').join('')+'</tr>').join('')+'</table>')
    table=null
  }
  for(const line of source.split(/\r?\n/)){
    if(!code&&/^\s*\|/.test(line)){
      flush();shut(0)
      const cells=line.trim().replace(/^\||\|$/g,'').split('|').map(s=>s.trim())
      if(!cells.every(c=>/^:?-{3,}:?$/.test(c)))(table??=[]).push(cells)
      continue
    }
    endTable()
    if(line.startsWith('```')){
      flush()
      if(code)out.push('<pre>'+esc(code.join('\n'))+'</pre>')
      else shut(0)
      code=code?null:[]
      continue
    }
    if(code){code.push(line);continue}
    const head=line.match(/^(#{1,3}) (.+)/),item=line.match(/^( *)(-|\d+\.) (.+)/)
    if(item||head||!line.trim())flush()
    if(item){
      const depth=item[1].length>1?2:1,tag=item[2]==='-'?'ul':'ol'
      if(open.length>depth)shut(depth)
      if(open.length===depth)out.push('</li>')
      else{open.push(tag);out.push('<'+tag+'>')}
      out.push('<li>'+inline(item[3]))
    }else if(line.trim()){
      shut(0)
      if(head)out.push('<h'+(head[1].length+1)+'>'+inline(head[2])+'</h'+(head[1].length+1)+'>')
      else para.push(line.trim())
    }
  }
  flush();shut(0);endTable()
  return out.join('')
}
export async function view(path,time=0){
  if(!path)return
  const loc=path.match(/:(\d+)(?:[-–]\d+)?$/)
  if(loc)path=path.slice(0,loc.index)
  const url=media(path)
  const d=dialog(basename(path),'<div class="filetitle"><span>'+esc(path)+'</span><button>复制路径</button></div><section>正在读取…</section>','wide')
  $('.filetitle button',d).onclick=async e=>{await navigator.clipboard.writeText(path);e.target.textContent='已复制'}
  const area=$('section',d)
  if(isImage(path))area.innerHTML='<img class="fullpic" alt="'+esc(basename(path))+'" src="'+url+'">'
  else if(isMovie(path))area.innerHTML='<video controls class="fullpic" src="'+url+'#t='+Math.max(time,0)+'"></video>'
  else if(/\.(mp3|wav|flac|m4a|ogg|aac)$/i.test(path))area.innerHTML='<audio controls src="'+url+'"></audio>'
  else{
    try{
      const val=await api('/api/text?path='+enc(path))
      area.innerHTML='<pre class="source">'+val.text.split('\n').map((s,i)=>'<span '+(+loc?.[1]===i+1?'class="here"':'')+'><i>'+(i+1)+'</i>'+esc(s)+'</span>').join('\n')+'</pre>'+(val.partial?'仅显示前 1.6 MB':'')
      $('.here',area)?.scrollIntoView({block:'center'})
    }catch(e){area.textContent=e.message}
  }
}
export function file(path,label=basename(path),time=0){
  return path?'<button class="flink" data-file="'+esc(path)+'" data-time="'+time+'" title="'+esc(path)+'">'+esc(label)+'</button>':''
}
document.addEventListener('click',e=>{const a=e.target.closest('[data-file]');if(a)view(a.dataset.file,+a.dataset.time||0)})
