// 剪辑页的「导出修改单」：把意见连同那一刻的画面导出成 Markdown 和 JPG，交给别人照着改。只写到本机，不发出去。
import {$,$$,api,esc,tc,toast,dialog,file,media} from './common.js'
import {spansOf,spansText} from './spans.js'
import {fmt} from './clips.js'

const STATE={new:'还没被 Agent 读取',seen:'Agent 已读',done:'Agent 已改'}
const PARAM={x:'水平位置',y:'垂直位置',scale:'大小',rotate:'旋转',opacity:'不透明度',size:'字号',speed:'速度',volume:'音量'}
const MARK={rect:'框',arrow:'箭头'}
const look=n=>n.frame??n.t??0
const no=i=>String(i+1).padStart(2,'0')

// 画在截图上的框和箭头，只画这一刻画的那几笔。
function paint(g,w,h,marks){
  const u=Math.max(1,w/960)
  Object.assign(g,{lineWidth:3*u,strokeStyle:'#ffbc47',fillStyle:'#ffbc47',shadowColor:'#000c',shadowBlur:4,font:`bold ${Math.round(22*u)}px sans-serif`})
  for(const m of marks){
    if(m.type==='rect'){
      const [x,y,a,b]=m.box
      g.strokeRect(x*w,y*h,a*w,b*h);g.fillText('框 '+m.n,x*w+6*u,y*h+26*u)
    }else{
      const [X,Y]=[m.from[0]*w,m.from[1]*h],[U,V]=[m.to[0]*w,m.to[1]*h],k=Math.atan2(V-Y,U-X),r=20*u
      g.beginPath();g.moveTo(X,Y);g.lineTo(U,V);g.stroke()
      g.beginPath();g.moveTo(U,V);for(const d of [-.45,.45])g.lineTo(U-r*Math.cos(k+d),V-r*Math.sin(k+d));g.closePath();g.fill()
      g.fillText('箭头 '+m.n,X+6*u,Y-8*u)
    }
  }
}

export function sheet(cut){
  const {id}=cut,notes=cut.notes.slice(0,100)
  if(!notes.length)return toast('还没有意见。写好一条再导出修改单')
  const title=cut.info.title||'剪辑工程',pics=new Map()
  const d=dialog('导出修改单',`<p class="muted">把勾选的意见连同那一刻的画面导出成 Markdown 和 JPG，交给别人照着改。只写到本机，不会发出去。</p>
   <div id="sList">${notes.map((n,i)=>`<label class="choice"><input type="checkbox" value="${i}" ${n.status==='done'?'':'checked'}>${no(i)}　第 ${n.step} 步　${tc(look(n))}　${esc((n.text||n.keep||'').slice(0,60))}</label>`).join('')}</div>
   <div class="row sticky"><button id="sCopy">复制 Markdown</button><button id="sExport" class="primary">导出修改单与截图</button><span class="grow muted" id="sResult">只写到本机</span></div>
   <div id="sPics" class="row wrap"></div><pre class="docpreview"></pre>`,'wide')
  // 一条意见一张图：那一步那一刻的画面，画上这一刻的框和箭头。
  async function shot(n){
    const at=look(n),r=await api('/api/timeline/frame',{id,step:n.step,t:at,width:1280})
    const img=new Image();img.src=media(r.path);await img.decode()
    const c=document.createElement('canvas');c.width=img.naturalWidth;c.height=img.naturalHeight
    const g=c.getContext('2d');g.drawImage(img,0,0)
    paint(g,c.width,c.height,(n.marks||[]).filter(m=>Math.abs((m.t??at)-at)<.02))
    return c.toDataURL('image/jpeg',.92)
  }
  const entry=(n,i)=>{
    const clip=c=>{const r=n.refs?.[c];return r?`${c} ${r.label}（${tc(r.at)}～${tc(r.end)}）`:c}
    const facts=[n.text&&'怎么改　'+n.text,n.keep&&'不要动　'+n.keep,spansOf(n).length&&'时间段　'+spansText(spansOf(n),99),
      n.clips?.length&&'片段　'+n.clips.map(clip).join('、'),
      n.marks?.length&&'画面标记　'+n.marks.map(m=>`${MARK[m.type]} ${m.n}（${tc(m.t??look(n))}）`).join('、')+'，位置按画面比例（左上为原点）：'+JSON.stringify(n.marks.map(m=>m.type==='rect'?{框:m.n,box:m.box}:{箭头:m.n,from:m.from,to:m.to})),
      ...(n.wants||[]).map(w=>'想要的参数　'+w.clip+'：'+Object.entries(w.set).map(([k,v])=>`${PARAM[k]||k} ${w.was?.[k]==null?'':fmt(w.was[k])+'→'}${fmt(v)}`).join('，')),
      '状态　'+(n.origin==='审片'?'审片时记的':STATE[n.status]||n.status)+(n.reply?`。Agent 回复：${n.reply}`:'')].filter(Boolean)
    return `## ${no(i)}　第 ${n.step} 步　${tc(look(n))}\n\n![意见 ${no(i)}](./${no(i)}.jpg)\n\n${facts.map(f=>'- '+f).join('\n')}`
  }
  let doc='',files=[],serial=0
  async function render(){
    const mine=++serial,chosen=$$('#sList input:checked',d).map(x=>+x.value)
    $('#sExport',d).disabled=$('#sCopy',d).disabled=true
    $('#sPics',d).innerHTML=''
    if(!chosen.length){$('.docpreview',d).textContent='请勾选要导出的意见';return}
    $('.docpreview',d).textContent='正在截取画面…'
    files=[]
    for(const i of chosen){
      const n=notes[i]
      if(!pics.has(n.id))pics.set(n.id,await shot(n))
      if(mine!==serial)return
      files.push({name:no(i)+'.jpg',data:pics.get(n.id)})
      $('#sPics',d).insertAdjacentHTML('beforeend',`<img class="reviewpic" alt="意见 ${no(i)} 的画面" src="${pics.get(n.id)}">`)
    }
    doc=`# 《${title}》修改单\n\n共 ${chosen.length} 条。截图是意见所在那一步、那一刻的画面。里面有画面和文件名，转交前请看一遍。\n\n`+chosen.map(i=>entry(notes[i],i)).join('\n\n')+'\n'
    $('.docpreview',d).textContent=doc
    $('#sExport',d).disabled=$('#sCopy',d).disabled=false
  }
  $('#sCopy',d).onclick=async e=>{await navigator.clipboard.writeText(doc);e.target.textContent='已复制'}
  $('#sExport',d).onclick=async e=>{
    e.target.disabled=true
    try{
      const r=await api('/api/export',{title:title+'_修改单',markdown:doc,images:files})
      $('#sResult',d).innerHTML='已导出，没有发给任何人<br>'+file(r.path,r.path)
    }catch(err){$('#sResult',d).textContent='没有导出：'+err.message;e.target.disabled=false}
  }
  d.onchange=()=>render().catch(err=>{$('.docpreview',d).textContent=err.message})
  render().catch(err=>{$('.docpreview',d).textContent=err.message})
}
