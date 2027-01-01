// 剪辑页的快捷键。ACT 是按键做什么，KEYS 是给人看的表，两张要一起改。
import {$,toast} from './common.js'
import {combo,shortcuts} from './menu.js'

const KEYS=[
  ['播放',[['空格','播放或暂停'],['J / K / L','往回放、停、往前放，连按加速'],['← / →','上一帧、下一帧'],['Shift+← / →','退、进 1 秒'],['↑ / ↓','上一个、下一个剪接点'],['Home / End','开头、结尾'],['Shift+L','循环播放时间段']]],
  ['时间线',[['滚轮','上下滚动轨道'],['Alt+滚轮','左右滚动'],['Ctrl+滚轮','缩放时间尺度'],['Ctrl+= / Ctrl+-','放大、缩小时间尺度'],['Shift+Z','整条片子铺满窗口'],['Ctrl+Alt+= / -','轨道加高、变矮'],['按住中键拖','移动时间线'],['N','打开或关闭吸附'],['S','打开或关闭预览轴']]],
  ['选中',[['在刻度上拖','选时间段'],['在轨道上拖','框选片段'],['在画面上单击','选中片段'],['在画面上拖','画框'],['按住 Shift 单击','从上一个位置选到这里'],['按住 Ctrl 单击','加上或去掉一段'],['按住 Ctrl 拖','加减时间段，或加减框到的片段'],['Ctrl+A','选中全部片段'],['[ / ]','选中浮标左边、右边的片段'],['I / O','时间段从这里开始、到这里结束'],['Ctrl+I / O','从这里、到这里再加一段时间'],['Shift+X','把选中的片段定成时间段'],['Alt+X','取消时间段'],['Esc','取消时间段，再按取消选中'],['Ctrl+Z','撤销']]],
  ['写给 Agent',[['M','写意见'],['Delete','请 Agent 删掉选中的片段'],['Ctrl+B','请 Agent 在浮标处切开'],['Q / W','请 Agent 删掉浮标左边、右边的部分'],['Ctrl+Enter','发给 Agent'],['Ctrl+C','复制选中片段的信息']]],
  ['画面和步骤',[['滚轮','放大、缩小画面'],['Alt+Shift+Z','画面恢复 100%'],['F','放大看'],['Ctrl+Shift+F','全屏'],['拖分界线','改各块的大小，双击恢复'],['V','和上一步对比'],['PageUp / PageDown','上一步、下一步'],['Ctrl+E','导出成片'],['F1','快捷键']]]
]

export function mountKeys(cut){
  const {v,overlap,now,allClips}=cut
  const full=()=>document.fullscreenElement?document.exitFullscreen():$('.center').requestFullscreen()
  const help=()=>shortcuts('快捷键',KEYS)
  $('#cutKeys').onclick=help
  function escape(){
    // 拖到一半时只作废这次拖动，回到拖之前，选好的都留着。
    if(cut.cancel)return cut.cancel()
    if(cut.drag){const {id}=cut.drag;cut.drag=null;cut.cancelDrag(id);return cut.draw()}
    const slide=$('#cutParams input[type=range]:active')
    if(slide)return cut.dropSlide(slide)
    if(document.fullscreenElement)return
    // 按键在这里拦下了，浏览器不会再自己关弹出框。
    const settings=$('#cutSettings'),open=settings.matches(':popover-open')
    if(open||!overlap.hidden){overlap.hidden=true;if(open)settings.hidePopover()}
    else if($('.center').classList.contains('focus')){$('.center').classList.remove('focus');requestAnimationFrame(cut.layout)}
    else if(cut.arrow)cut.setArrow(false)
    else{
      // 回看意见时留在画面上的框也一起收掉。
      cut.old=[]
      if(cut.ranges.length)cut.dropRange();else cut.selectClip(null)
    }
  }

  const ACT={
    'Space':cut.play,'K':()=>{cut.jog.stop();v.pause()},'J':()=>{cut.unpeek();cut.jog.back()},'L':()=>{cut.unpeek();cut.jog.forward()},'Shift+L':cut.toggleLoop,
    'ArrowLeft':()=>cut.frameStep(-1),'ArrowRight':()=>cut.frameStep(1),'Shift+ArrowLeft':()=>cut.seek(now()-1),'Shift+ArrowRight':()=>cut.seek(now()+1),
    'ArrowUp':()=>cut.hop(-1),'ArrowDown':()=>cut.hop(1),'Home':()=>cut.seek(0),'End':()=>cut.seek(cut.dur),
    'Ctrl+=':()=>cut.view.zoom(1.5),'Ctrl+Shift+=':()=>cut.view.zoom(1.5),'Ctrl+-':()=>cut.view.zoom(1/1.5),'Shift+Z':()=>cut.view.fit(),'Ctrl+Alt+=':()=>cut.height(1.2),'Ctrl+Alt+-':()=>cut.height(1/1.2),
    'N':cut.flipSnap,'S':cut.flipAxis,'I':()=>cut.rangeFrom(cut.headEdge(-1)),'O':()=>cut.rangeTo(cut.headEdge(1)),'Ctrl+I':()=>cut.rangeFrom(cut.headEdge(-1),true),'Ctrl+O':()=>cut.rangeTo(cut.headEdge(1),true),'Shift+X':cut.rangeOfPicked,'Alt+X':cut.dropRange,
    'Ctrl+A':()=>cut.selectClips(allClips().map(x=>x.c.id)),'[':()=>cut.side(-1),']':()=>cut.side(1),'Escape':escape,
    'M':cut.ask.note,'Delete':cut.ask.remove,'Backspace':cut.ask.remove,'Ctrl+B':cut.ask.split,'Q':cut.ask.left,'W':cut.ask.right,'Ctrl+Z':cut.undo,
    'V':cut.toggleCompare,'F':()=>$('#cutFocus').click(),'Ctrl+F':()=>$('#cutFocus').click(),'Ctrl+Shift+F':full,'Alt+Shift+Z':()=>$('#cutZoom').click(),'Alt+Shift+=':()=>cut.zoomPicture(1.25),'Alt+Shift+-':()=>cut.zoomPicture(.8),
    'PageUp':()=>cut.goStep(-1),'PageDown':()=>cut.goStep(1),'Ctrl+E':()=>$('#cutExport').click(),'F1':help
  }
  // 这几个在按住不放时不重复触发。
  const ONCE=new Set(['Space','J','L','Shift+L','V','F','N','S','Ctrl+E','Delete','Backspace','Ctrl+B','Q','W'])
  function keys(e){
    if(document.querySelector('dialog[open]')||e.target.closest('input:not([type=range],[type=checkbox]),textarea,select'))return
    const k=combo(e)
    // 用 Tab 走进展开的命令里时，这几个键留给它滚动。
    if(/^(Arrow(Up|Down)|Page(Up|Down)|Home|End)$/.test(k)&&e.target.matches('#cutOps div'))return
    if(k==='Ctrl+C'){if(cut.picked().length&&!String(getSelection()).trim()){e.preventDefault();cut.copyPicked().catch(x=>toast(x.message))}return}
    const run=ACT[k]
    if(!run||!cut.tl)return
    e.preventDefault()
    if(!e.repeat||!ONCE.has(k))run()
  }
  document.addEventListener('keydown',keys)
  cut.onLeave(()=>document.removeEventListener('keydown',keys))
}
