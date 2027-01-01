// 右键菜单、快捷键名称和播放快进快退，全站共用；顺带关掉浏览器自己的那些行为（网页菜单、整页缩放、查找、打印、拖文件进来就跳走）。
import {$,$$,api,esc,toast,dialog} from './common.js'

let box=null,back=null
export function closeMenu(){
  if(!box)return
  box.remove();box=null
  if(back?.isConnected)back.focus({preventScroll:true})
  back=null
}
// items：{label,key,run,off,on} 是一项，字符串是小标题，null 是分隔线，undefined 跳过。没有可用的项就不弹。
export function openMenu(e,items){
  e.preventDefault();closeMenu()
  const list=[]
  for(const x of items){
    if(x===undefined||x===null&&(!list.length||list.at(-1)===null))continue
    list.push(x)
  }
  while(list.length&&list.at(-1)===null)list.pop()
  if(!list.some(x=>x?.run))return
  back=document.activeElement===document.body?null:document.activeElement
  box=document.createElement('div')
  box.className='menu';box.setAttribute('role','menu')
  box.innerHTML=list.map((x,i)=>x===null?'<hr>':typeof x==='string'?`<small>${esc(x)}</small>`:
    `<button role="${x.on==null?'menuitem':'menuitemcheckbox'}" ${x.on==null?'':`aria-checked="${!!x.on}"`} tabindex="-1" data-i="${i}" ${x.off?'disabled':''}><i>${x.on?'✓':''}</i><span>${esc(x.label)}</span><kbd>${esc(x.key||'')}</kbd></button>`).join('')
  // 对话框打开时外面的元素点不到，所以放进最上面那个对话框里。
  const host=[...document.querySelectorAll('dialog[open]')].pop()||document.body
  host.append(box)
  box.popover='manual';box.showPopover()
  const x=e.clientX,y=e.clientY,w=box.offsetWidth,h=box.offsetHeight
  box.style.left=Math.max(4,x+w>innerWidth-4?x-w:x)+'px'
  box.style.top=Math.max(4,Math.min(y,innerHeight-h-4))+'px'
  $$('button',box).forEach(b=>{
    b.onclick=()=>{const run=list[+b.dataset.i].run;closeMenu();Promise.resolve().then(run).catch(err=>toast(err.message))}
    b.onpointerenter=()=>b.focus({preventScroll:true})
  })
  box.tabIndex=-1;box.focus({preventScroll:true})
}
const outside=e=>{if(box&&!box.contains(e.target))closeMenu()}
document.addEventListener('pointerdown',outside,true)
document.addEventListener('wheel',outside,{capture:true,passive:true})
addEventListener('blur',closeMenu)
addEventListener('resize',closeMenu)
document.addEventListener('keydown',e=>{
  if(!box)return
  e.preventDefault();e.stopImmediatePropagation()
  const all=$$('button:not(:disabled)',box),i=all.indexOf(document.activeElement)
  if(e.key==='Escape'||e.key==='Tab')closeMenu()
  else if(e.key==='ArrowDown')all[(i+1)%all.length].focus()
  else if(e.key==='ArrowUp')all[(i<=0?all.length:i)-1].focus()
  else if(e.key==='Home')all[0].focus()
  else if(e.key==='End')all.at(-1).focus()
  else if((e.key==='Enter'||e.key===' ')&&i>=0)all[i].click()
},true)

export const copy=async(text,done='已复制')=>{await navigator.clipboard.writeText(text);toast(done)}
// 把播放器当前这一帧复制成图片，可以直接粘贴给 Agent。
export async function copyFrame(v){
  if(v.readyState<2)return toast('画面还没加载好')
  const c=document.createElement('canvas')
  c.width=v.videoWidth;c.height=v.videoHeight;c.getContext('2d').drawImage(v,0,0)
  const blob=await new Promise(ok=>c.toBlob(ok,'image/png'))
  await navigator.clipboard.write([new ClipboardItem({'image/png':blob})])
  toast('这一帧已复制成图片，可以直接粘贴')
}
export const reveal=path=>api('/api/shelf/reveal',{path})

const TYPING='input:not([type=checkbox],[type=radio],[type=range],[type=button],[type=file]),textarea,[contenteditable]'
function textMenu(e,el){
  const some=el.selectionEnd>el.selectionStart,locked=el.readOnly||el.disabled
  openMenu(e,[
    {label:'剪切',key:'Ctrl+X',off:!some||locked,run:()=>{el.focus();document.execCommand('cut')}},
    {label:'复制',key:'Ctrl+C',off:!some,run:()=>{el.focus();document.execCommand('copy')}},
    // 剪贴板由本机服务读。浏览器的 readText 要人先允许，还按网址记，服务每次启动换一个端口，就每次都要再问。
    {label:'粘贴',key:'Ctrl+V',off:locked,run:async()=>{
      const {text}=await api('/api/clipboard',{}).finally(()=>el.focus())
      if(text)document.execCommand('insertText',false,text);else toast('剪贴板里没有文字')
    }},null,
    {label:'全选',key:'Ctrl+A',off:!el.value,run:()=>{el.focus();el.select?.()}}
  ])
}
// 各页面没有自己处理的右键都到这里：输入框给编辑菜单，选中的文字能复制，文件能查看和定位，其余地方不弹。
document.addEventListener('contextmenu',e=>{
  if(e.defaultPrevented)return
  e.preventDefault()
  if(box?.contains(e.target))return
  closeMenu()
  const input=e.target.closest(TYPING)
  if(input)return textMenu(e,input)
  const text=String(getSelection()).trim(),link=e.target.closest('[data-file]'),f=link?.dataset.file.replace(/:(\d+)(?:[-–]\d+)?$/,'')
  openMenu(e,[
    text?{label:'复制',key:'Ctrl+C',run:()=>copy(text)}:undefined,
    ...(f?[{label:'查看',run:()=>link.click()},{label:'在文件夹中显示',run:()=>reveal(f)},{label:'复制路径',run:()=>copy(f)}]:[])
  ])
})

// 快捷键写成 Ctrl+Shift+Z 这样的名称。字母和符号按键位认，中文输入法开着也能用。
const NAMES={BracketLeft:'[',BracketRight:']',Equal:'=',Minus:'-',NumpadAdd:'=',NumpadSubtract:'-',Slash:'/',Space:'Space'}
export function combo(e){
  const k=/^Key[A-Z]$/.test(e.code)?e.code[3]:NAMES[e.code]||(e.key===' '?'Space':e.key.length===1?e.key.toUpperCase():e.key)
  return (e.ctrlKey||e.metaKey?'Ctrl+':'')+(e.altKey?'Alt+':'')+(e.shiftKey?'Shift+':'')+k
}
const BROWSER=new Set(['Ctrl+P','Ctrl+S','Ctrl+U','Ctrl+G','Ctrl+Shift+G','Ctrl+H','Ctrl+J','Ctrl+D','Ctrl+O','Ctrl+F','Ctrl+E','Ctrl+K','Ctrl+L','Ctrl+R','Ctrl+Shift+R','F3','F5','F7','Alt+ArrowLeft','Alt+ArrowRight'])
document.addEventListener('keydown',e=>{
  if(e.key==='Alt')return e.preventDefault()
  const k=combo(e)
  if(!BROWSER.has(k))return
  e.preventDefault()
  if((k==='F5'||k==='Ctrl+R')&&!document.querySelector('dialog[open]'))$('#refresh')?.click()
})
document.addEventListener('keyup',e=>{if(e.key==='Alt')e.preventDefault()})
document.addEventListener('wheel',e=>{if(e.ctrlKey)e.preventDefault()},{passive:false})
document.addEventListener('mousedown',e=>{if(e.button===1)e.preventDefault()})
document.addEventListener('dragstart',e=>{if(!e.target.closest?.(TYPING))e.preventDefault()})
for(const name of ['dragover','drop'])addEventListener(name,e=>{
  if(e.target.closest?.(TYPING)&&!e.dataTransfer?.types.includes('Files'))return
  e.preventDefault()
  if(e.dataTransfer)e.dataTransfer.dropEffect='none'
})

// L 往前放、J 往回放，连按加速，K 停下。浏览器的播放器不能倒放，往回放是连续往前跳帧。
export function shuttle(v,{rate,tick,show,start=()=>v.play().catch(()=>{}),seekTo=t=>{v.currentTime=t}}){
  let dir=0,speed=1,from=0,since=0,raf=0
  function stop(){
    if(!dir)return
    dir=0;speed=1;cancelAnimationFrame(raf);v.playbackRate=rate();show('')
  }
  function run(){
    if(dir>=0)return
    const t=from-(performance.now()-since)/1000*speed
    if(!v.seeking||t<=0)seekTo(Math.max(0,t))
    tick()
    if(t<=0)return stop()
    raf=requestAnimationFrame(run)
  }
  function go(d){
    speed=dir===d?Math.min(8,speed*2):1
    cancelAnimationFrame(raf);dir=d
    if(d>0){v.playbackRate=rate()*speed;if(v.paused)start()}
    else{v.pause();from=v.currentTime;since=performance.now();raf=requestAnimationFrame(run)}
    show((d<0?'◀◀ '+speed:'▶▶ '+rate()*speed)+'×')
  }
  return {forward:()=>go(1),back:()=>go(-1),stop,get reversing(){return dir<0},get on(){return !!dir}}
}

export function shortcuts(title,groups){
  dialog(title,'<div class="keys">'+groups.map(([name,rows])=>`<section><h3>${esc(name)}</h3>${rows.map(([k,what])=>`<p><span>${esc(what)}</span><kbd>${esc(k)}</kbd></p>`).join('')}</section>`).join('')+'</div>','wide')
}
