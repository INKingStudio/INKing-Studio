// 剪辑页的播放条：播放、逐帧、跳转、循环，齿轮里是倍速和清晰度。
import {$,api,tc,toast} from './common.js'
import {shuttle} from './menu.js'
import {leap,startOf} from './spans.js'
import {clamp} from './clips.js'

export const transportHtml=`<div class="transport row"><button id="cutBack" title="上一帧 ←">❙‹</button><button id="play" title="播放 空格">▶</button><button id="cutFwd" title="下一帧 →">›❙</button>
    <span class="mono" id="cutTime">00:00.000</span><span class="muted mono" id="cutDur"></span><span class="muted cutFrameLabel">帧</span><input id="cutFrame" class="mono" inputmode="numeric" aria-label="跳到帧" title="输入帧号或 分:秒.毫秒 后按回车">
    <button id="cutGear" popovertarget="cutSettings" title="播放速度、预览清晰度"><span></span></button>
    <button id="cutCompare" title="和上一步对比 V"><span class="key">V　</span>对比上一步</button><button id="cutLoop" title="循环选中的时间段 Shift+L" hidden>循环</button></div>
   <div id="cutSettings" popover><label>播放速度<select id="cutRate"><option>1×</option><option>0.75×</option><option>0.5×</option><option>0.25×</option></select></label>
    <label>预览清晰度<select id="cutClarity"><option value="540">540p</option><option value="720">720p</option><option value="1080">1080p</option></select></label><small>越高越清楚，渲染也越慢，不影响导出</small></div>`

export function mountTransport(cut){
  const {v,lanes,overlap,now,frameOf,allClips,flag}=cut
  let raf=0
  const jog=shuttle(v,{rate:()=>parseFloat($('#cutRate').value),seekTo:t=>cut.seekTo(t),tick:()=>sync(),show:text=>{flag('speed',text);if(!text&&v.paused)cut.settle()}})
  function sync(){
    const t=now()
    $('#cutTime').textContent=tc(t)
    if(document.activeElement!==$('#cutFrame'))$('#cutFrame').value=frameOf(t)
    const head=$('#playhead',lanes)
    if(head)head.style.left=clamp(t/Math.max(cut.dur,.001)*100,0,100)+'%'
    if(!v.paused||jog.reversing)cut.view.reveal(t,jog.reversing?-1:1)
  }
  function loop(){
    const to=cut.looping?leap(cut.ranges,now(),cut.fps):null
    if(to!=null)cut.seekTo(to)
    sync();if(!v.paused)raf=requestAnimationFrame(loop)
  }
  v.onplay=()=>{cut.unpeek();$('#play').textContent='❚❚';overlap.hidden=true;cut.layers=[];cancelAnimationFrame(raf);loop();cut.draw()}
  v.onpause=()=>{$('#play').textContent='▶';if(jog.on&&!jog.reversing)jog.stop();cut.settle()}
  // 最后一段正好到片尾时，播放器会先停下来，从第一段接着循环。
  v.onended=()=>{if(cut.looping&&cut.ranges.length){cut.seekTo(startOf(cut.ranges[0],cut.fps));v.play().catch(()=>{})}}
  v.onseeked=()=>{
    if(cut.peek!=null||v.seeking)return
    if(v.paused&&!cut.scrubbing&&!jog.reversing)cut.settle();else sync()
  }
  v.onerror=()=>{cut.want=null}

  // 剪接点按主轨算；主轨空着时用全部片段的起止。
  const cuts=()=>{
    const all=allClips(),main=all.filter(x=>x.t.main)
    return [...new Set([0,...(main.length?main:all).flatMap(x=>[x.a,x.b])].map(frameOf))].sort((a,b)=>a-b)
  }
  function seek(t){
    cut.unpeek();jog.stop();v.pause();t=clamp(t,0,Math.max(0,(v.duration||cut.dur)-.001))
    if(cut.want!=null){cut.want=t;sync()}else cut.seekTo(t)
    if(!cut.scrubbing)cut.view.reveal(t)
  }
  const frameStep=k=>seek((frameOf(now())+k+.22)/cut.fps)
  $('#play').onclick=()=>play()
  $('#cutBack').onclick=()=>frameStep(-1);$('#cutFwd').onclick=()=>frameStep(1)
  // 弹出框贴在齿轮上方，靠边时往里收。打开前还量不到它的大小，宽度从样式里读。
  const gear=$('#cutGear'),settings=$('#cutSettings')
  function place(){
    const r=gear.getBoundingClientRect(),w=parseFloat(getComputedStyle(settings).width)
    settings.style.left=clamp(r.left+r.width/2-w/2,8,innerWidth-w-8)+'px';settings.style.bottom=innerHeight-r.top+6+'px'
  }
  settings.onbeforetoggle=e=>{if(e.newState==='open')place()}
  // 窗口变了、放大看时，播放条会挪地方，开着的弹出框跟过去。
  const watch=new ResizeObserver(()=>{if(settings.matches(':popover-open'))place()})
  watch.observe(cut.stage)
  $('#cutRate').onchange=e=>{const r=e.target.value;v.playbackRate=parseFloat(r);$('span',gear).textContent=r==='1×'?'':r}
  $('#cutClarity').onchange=async e=>{
    const value=+e.target.value
    e.target.blur()
    try{await api('/api/timeline/clarity',{value});await cut.poll()}catch(x){toast(x.message)}
  }
  $('#cutFrame').onkeydown=e=>{
    if(e.key!=='Enter')return
    const raw=e.target.value.trim(),m=raw.match(/^(?:(\d+):)?(\d+(?:\.\d+)?)$/)
    if(/^\d+$/.test(raw))seek((+raw+.22)/cut.fps)
    else if(m&&raw.includes(':')||m&&raw.includes('.'))seek((m[1]?+m[1]*60:0)+ +m[2])
    else return toast('输入帧号，或 分:秒.毫秒')
    e.target.blur()
  }
  function toggleLoop(){
    if(!cut.ranges.length)return toast('先在时间线刻度上拖出一个时间段')
    cut.looping=!cut.looping;showLoop()
    if(cut.looping){const to=leap(cut.ranges,now(),cut.fps);if(to!=null)cut.seekTo(to);v.play().catch(()=>{})}
  }
  $('#cutLoop').onclick=toggleLoop
  const showLoop=()=>{$('#cutLoop').hidden=!cut.ranges.length;$('#cutLoop').classList.toggle('on',cut.looping)}
  const play=()=>{cut.unpeek();jog.stop();v.paused?v.play().catch(()=>{}):v.pause()}
  function playPicked(){cut.rangeOfPicked();if(cut.ranges.length){cut.seekTo(startOf(cut.ranges[0],cut.fps));cut.looping=false;toggleLoop()}}
  const hop=d=>{const f=frameOf(now()),all=cuts(),to=d<0?all.filter(x=>x<f).pop():all.find(x=>x>f);if(to!=null)seek((Math.min(to,frameOf(cut.dur)-1)+.22)/cut.fps)}
  cut.onLeave(()=>{cancelAnimationFrame(raf);watch.disconnect();jog.stop();v.pause();v.removeAttribute('src');v.load()})
  Object.assign(cut,{sync,jog,seek,playPicked,toggleLoop,showLoop,play,frameStep,hop})
}
