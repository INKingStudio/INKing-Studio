// 剪辑页选中的时间段。一段写成 [起, 止]，单位是秒；几段按先后排好、互不重叠，碰在一起的并成一段。
import {tc} from './common.js'
const NEAR=1e-3

export function merge(list,shortest=0){
  const out=[]
  for(const [a,b] of list.map(([a,b])=>a<b?[a,b]:[b,a]).sort((x,y)=>x[0]-y[0])){
    const last=out.at(-1)
    if(last&&a<=last[1]+NEAR)last[1]=Math.max(last[1],b)
    else out.push([a,b])
  }
  return out.filter(([a,b])=>b-a>=shortest)
}
// 意见里记着的时间段：选了几段写在 ranges；只有一段时写 t 和 end。
export const spansOf=n=>(n.ranges||[[n.t,n.end]]).filter(r=>r.every(Number.isFinite)&&r[1]>r[0])
export const spansText=(list,max=3)=>list.length>max?`${list.length} 段时间，共 ${tc(list.reduce((s,[a,b])=>s+b-a,0))}`:list.map(r=>r.map(tc).join('～')).join('、')
export const spanAt=(list,t)=>list.findIndex(([a,b])=>t>=a&&t<=b)
// 去掉 [a,b] 这一截。
export function minus(list,[a,b]){
  const [l,r]=a<b?[a,b]:[b,a]
  return list.flatMap(([x,y])=>[[x,Math.min(y,l)],[Math.max(x,r),y]]).filter(([x,y])=>y>x)
}
export const bars=(list,pct)=>list.map(([a,b])=>pct(b)>pct(a)?`<i style="left:${pct(a)}%;width:max(${pct(b)-pct(a)}%,2px)"></i>`:'').join('')

// 在刻度上拖和点来选时间段。press 在按下时调，给出一个函数：指针到了 t，时间段变成哪几段。done 在选好以后调。
// 不按键是重新选。按住 Ctrl 是加减：往没选的地方拖是再加一段，从选好的一段里拖是减掉拖过的部分。
// 按住 Shift 是从上次按下的那一头选到 t，两个键一起按，原来的也留着。
export function spanPicker(){
  // 上次按下的那一头，和那次选出来的时间段。时间段后来变过（撤销、取消、发走、用别的办法改过），这一头就作废。
  // next 是这一次的，选好了才算数，拖到一半不要了就还是上次那头。
  let end=null,then='',next=null
  return {
    // frame 是浮标那一帧的开头和结尾。一段都没有时 Shift 从这一帧选起，往哪边选都带上它。
    press({ctrlKey,shiftKey},list,t0,frame){
      const kept=ctrlKey?list:[]
      if(shiftKey){
        const from=(then===JSON.stringify(list)?end:null)??farEnd(list,t0)
        return t=>{next=from??frame[t<frame[0]?1:0];return [...kept,[next,t]]}
      }
      return t=>{
        const first=t0+Math.sign(t-t0)*NEAR
        if(kept.some(([a,b])=>first>a&&first<b)){next=null;return minus(list,[t0,t])}
        next=t0
        return [...kept,[t0,t]]
      }
    },
    done(list){end=next;then=list.length?JSON.stringify(list):''}
  }
}
// 离 t 最近的那一段，取离 t 远的那一头。
function farEnd(list,t){
  if(!list.length)return null
  const gap=([a,b])=>Math.max(a-t,t-b,0),[a,b]=list.reduce((x,y)=>gap(y)<gap(x)?y:x)
  return t-a<b-t?b:a
}

// 把起点（side 为 -1）或终点（side 为 1）定在 t：改离 t 最近的那一段，别的留着；够不着任何一段就重新选，另一头放在 rest。
// add 是另加一段：伸到 rest，路上有别的段就停在它跟前；t 已经在某一段里时不变。
export function moveEdge(list,side,t,rest,frame,add){
  const i=side<0?list.findIndex(([,b])=>b>t+NEAR):list.findLastIndex(([a])=>a<t-NEAR)
  if(!add){
    const span=side<0?[t,i<0?rest:list[i][1]]:[i<0?rest:list[i][0],t]
    if(span[1]-span[0]<frame/2)return list
    return i<0?[span]:list.map((r,k)=>k===i?span:r)
  }
  if(i>=0&&(side<0?list[i][0]<=t:list[i][1]>=t))return list
  const stop=i<0?rest:side<0?Math.min(rest,list[i][0]-frame):Math.max(rest,list[i][1]+frame)
  return [...list,side<0?[t,Math.max(stop,t+frame)]:[Math.min(stop,t-frame),t]]
}

// 循环播放：t 在某一段里就返回 null；不在就返回该跳去的时间，是后面最近一段的开头，过了最后一段回到第一段。
export function leap(list,t,fps){
  const f=1/fps
  if(!list.length||list.some(([a,b])=>t>=a-f&&t<Math.max(b-f/2,a+f*.8)))return null
  return startOf(list.find(([a])=>a>t)||list[0],fps)
}
export const startOf=([a],fps)=>(Math.round(a*fps)+.22)/fps
