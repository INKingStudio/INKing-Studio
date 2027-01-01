// 拖分界线改各块的大小，剪辑页用。page 是记大小时的前缀。
// 大小写成 .room 上的 --left、--right、--time，剪辑页还有 --say，没拖过的用样式里的默认值。
// 各块最小多少写在样式里。窗口变小放不下时由 main.css 的 grid 收窄，记着的大小不动，窗口变大又回来。
import {$} from './common.js'
import {pref,keep} from './prefs.js'

// of 是改哪一块，from 是变大时从哪一块要地方，way 是往右、往下拖时它变大（1）还是变小（-1）。
const LINES={
  left:{of:'.left',from:'.center',side:'width',way:1,name:'左栏宽度'},
  right:{of:'.right',from:'.center',side:'width',way:-1,name:'右栏宽度'},
  time:{of:'.timeline',from:'.center',side:'height',way:-1,name:'时间线高度'},
  say:{of:'#cutText',from:'#cutTalk',side:'height',way:-1,name:'输入框高度',home:'#cutWrite'}
}
const KEY={ArrowLeft:['width',-1],ArrowRight:['width',1],ArrowUp:['height',-1],ArrowDown:['height',1]}

export function mountPanes(room,page){
  const css=room.style,lines=Object.keys(LINES).filter(k=>$(LINES[k].of,room))
  const size=(k,s=LINES[k].of)=>$(s,room).getBoundingClientRect()[LINES[k].side]
  const set=(k,px)=>px==null?css.removeProperty('--'+k):css.setProperty('--'+k,px+'px')
  // 自己定过的大小，没定过是 null。
  const asked=k=>parseFloat(css.getPropertyValue('--'+k))||null
  const save=()=>keep(Object.fromEntries(lines.map(k=>[page+'.'+k,asked(k)])))
  const tell=k=>$(`[data-split="${k}"]`,room).setAttribute('aria-valuenow',Math.round(size(k)/room.getBoundingClientRect()[LINES[k].side]*100))

  // 改成 px 这么大，到头为止：变大只能从旁边那一块要，它到了最小就不能再大，更远的那一块不跟着动。
  function resize(k,px){
    const {from,side}=LINES[k],least=parseFloat(getComputedStyle($(from,room))['min-'+side])
    // 鼠标拖到窗口外面会算出负数，写进样式里整条规则就作废了。
    px=Math.max(0,Math.round(Math.min(px,size(k)+size(k,from)-least)))
    set(k,px)
    const got=size(k)
    if(Math.abs(got-px)>=1)set(k,got)
    tell(k)
  }
  // 窗口变小时两边可能都收窄了。拖其中一边之前，另一边按现在看到的定下来，不然它会跟着变。
  function hold(k){
    const other={left:'right',right:'left'}[k]
    if(other&&asked(other)>size(other)+.5)set(other,size(other))
  }

  for(const k of lines){
    const {side,way,name,home}=LINES[k],wide=side==='width',at=wide?'clientX':'clientY',line=document.createElement('div')
    line.className='split';line.dataset.split=k;line.tabIndex=0
    line.title=`拖动改${wide?'宽度':'高度'}，双击恢复默认`
    for(const [a,b] of Object.entries({role:'separator','aria-label':name,'aria-orientation':wide?'vertical':'horizontal'}))line.setAttribute(a,b)
    ;(home?$(home,room):room).append(line)
    set(k,pref(page+'.'+k,null))

    // 不抢焦点：正在写的字接着写，方向键也还是逐帧。
    line.onmousedown=e=>e.preventDefault()
    line.onpointerdown=e=>{
      if(e.button)return
      const from=e[at],was=size(k),old=css.cssText,off=new AbortController(),html=document.documentElement
      const on=(type,run)=>addEventListener(type,run,{capture:true,signal:off.signal})
      const end=()=>{off.abort();line.classList.remove('on');delete html.dataset.sizing}
      let moved=false
      line.setPointerCapture(e.pointerId)
      line.classList.add('on');html.dataset.sizing=side
      on('pointermove',m=>{
        if(!moved&&Math.abs(m[at]-from)<3)return
        if(!moved){moved=true;hold(k)}
        resize(k,was+(m[at]-from)*way)
      })
      // 松手、切走窗口、这一页被换掉，都会来这一次。
      on('lostpointercapture',()=>{end();if(moved)save()})
      // 拖到一半按 Esc，回到拖之前。
      on('keydown',x=>{
        if(x.key!=='Escape')return
        x.preventDefault();x.stopPropagation()
        end();css.cssText=old;tell(k);line.releasePointerCapture(e.pointerId)
      })
    }
    line.ondblclick=()=>{set(k,null);tell(k);save()}
    line.onkeydown=e=>{
      const [dir,step]=KEY[e.key]||[]
      if(dir!==side||e.ctrlKey||e.altKey||e.shiftKey)return
      e.preventDefault();e.stopPropagation()
      hold(k);resize(k,size(k)+step*way*16);save()
    }
    // 窗口大小变过，走到这条线上时再报一次。
    line.onfocus=()=>tell(k)
  }
  lines.forEach(tell)
}
