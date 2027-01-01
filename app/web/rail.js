// 剪辑页时间线的视口：缩放时间尺度、滚动、刻度、吸附、框选和拖到边缘时的滚动。片段怎么画、点了做什么在 lanes.js。
// 时间尺度记成每秒多少像素；pps 为空表示整条片子正好铺满，窗口变宽跟着变。
import {$,$$,tc} from './common.js'
const clamp=(v,a,b)=>Math.max(a,Math.min(b,v))
const NAME=96,SNAP=8,TICK=92,FRAME_PX=24,LIMIT=8e6

export function viewport(rail,lanes,{dur,fps,changed}){
  let pps=null,ticksKey='',frame=0
  const span=()=>Math.max(dur(),.001)
  // 多让出 1 像素：屏幕缩放 125% 时宽度带小数，取整后铺满会多出一丝能滚的距离。
  const room=()=>Math.max(50,rail.clientWidth-NAME-17)
  const fitScale=()=>room()/span()
  const maxScale=()=>Math.max(fitScale(),Math.min(fps()*FRAME_PX,LIMIT/span()))
  const scale=()=>pps==null?fitScale():clamp(pps,fitScale(),maxScale())
  const width=()=>span()*scale()
  // 看得见的那一段在屏幕上的左右两头。指针拖到外面时，按边上的时间算。
  const sides=()=>{const l=rail.getBoundingClientRect().left;return [l+NAME,l+rail.clientWidth]}
  const timeAt=x=>clamp((clamp(x,...sides())-lanes.getBoundingClientRect().left)/lanes.clientWidth,0,1)*span()

  // 刻度间隔取一眼能读的数：先按帧，再按秒、分、时。只画看得见的那一段。
  function step(){
    const min=TICK/scale(),frames=[1,2,5,10].map(n=>n/fps()).filter(s=>s<.5)
    return [...frames,.5,1,2,5,10,15,30,60,120,300,600,1800,3600].find(s=>s>=min)||7200
  }
  const label=(t,s)=>s>=1?(t>=3600?Math.floor(t/3600)+':':'')+tc(t%3600).slice(0,5):tc(t)
  function ruler(force){
    const el=$('#ruler',lanes)
    if(!el)return
    const s=step(),from=Math.max(0,Math.floor(rail.scrollLeft/scale()/s)-1),to=Math.min(Math.ceil((rail.scrollLeft+rail.clientWidth)/scale()/s)+1,Math.floor(span()/s+1e-6))
    const key=[s,from,to,scale(),span()].join()
    if(!force&&key===ticksKey)return
    ticksKey=key
    $$('.tick',el).forEach(x=>x.remove())
    let html=''
    for(let i=from;i<=to;i++){
      const left=i*s*scale()
      html+=`<span class="tick" style="left:${left}px">${left+62<width()?label(i*s,s):''}</span>`
    }
    el.insertAdjacentHTML('beforeend',html)
    el.style.setProperty('--minor',s*scale()/5+'px')
  }
  function layout(){
    lanes.style.width=width()+'px'
    ruler(true);changed()
  }
  function set(value,x){
    const [l,r]=sides(),at=clamp(x??l+room()/2,l,r),t=timeAt(at),dx=at-l
    pps=value<=fitScale()*1.001?null:Math.min(value,maxScale())
    layout()
    rail.scrollLeft=t*scale()-dx
    ruler()
  }
  // 把某个时间露出来。page：播放时一屏一屏地翻，1 往前，-1 往回；不给就只挪到刚好看得见。
  function reveal(t,page=0){
    const x=t*scale(),left=rail.scrollLeft,right=left+rail.clientWidth-NAME
    if(x>=left&&x<=right)return
    rail.scrollLeft=x-room()*(page?page<0?.96:.04:x<left?.1:.9)
  }
  // 离哪个剪接点近就贴上去，不近就原样返回。
  function snap(t,points){
    let best=t,gap=SNAP/scale()
    for(const p of points){const d=Math.abs(p-t);if(d<gap){gap=d;best=p}}
    return best
  }
  rail.addEventListener('scroll',()=>{
    lanes.style.setProperty('--sy',rail.scrollTop+'px')
    cancelAnimationFrame(frame);frame=requestAnimationFrame(()=>ruler())
  })
  // 滚轮上下滚轨道，Alt 左右滚，Ctrl 以鼠标所在的位置为中心缩放。
  rail.addEventListener('wheel',e=>{
    if(e.ctrlKey){e.preventDefault();set(scale()*Math.exp(-clamp(e.deltaY,-240,240)*.0022),e.clientX)}
    else if(e.altKey||e.shiftKey){e.preventDefault();rail.scrollLeft+=e.deltaY||e.deltaX}
  },{passive:false})
  // 按住中键拖着走。
  rail.addEventListener('pointerdown',e=>{
    if(e.button!==1)return
    const x=e.clientX,y=e.clientY,left=rail.scrollLeft,top=rail.scrollTop
    rail.setPointerCapture(e.pointerId);rail.classList.add('pan')
    const move=m=>{rail.scrollLeft=left+x-m.clientX;rail.scrollTop=top+y-m.clientY}
    const end=()=>{rail.removeEventListener('pointermove',move);rail.classList.remove('pan')}
    rail.addEventListener('pointermove',move)
    rail.addEventListener('lostpointercapture',end,{once:true})
  })

  // 拖着东西到了边缘，时间线跟着滚，越往外越快，滚过就调一次 moved；down 表示也上下滚。
  // 速度按时间算，屏幕刷新率不同也一样快。第一次 move 之前不滚。
  function follow(moved,down=false){
    let at=null,timer=0,then=0,dx=0,dy=0
    const speed=(v,a,b)=>clamp((v<a?v-a:v>b?v-b:0)*20,-1800,1800)
    function tick(now){
      if(!rail.isConnected)return
      const box=rail.getBoundingClientRect(),[l,r]=sides(),left=rail.scrollLeft,top=rail.scrollTop,s=then?clamp(now-then,0,50)/1000:0
      then=now
      dx+=speed(at.clientX,l,r-16)*s
      if(down)dy+=speed(at.clientY,box.top+26,box.top+rail.clientHeight)*s
      // 不够一个像素的先攒着。
      const x=Math.trunc(dx),y=Math.trunc(dy)
      dx-=x;dy-=y
      if(x)rail.scrollLeft+=x
      if(y)rail.scrollTop+=y
      if(rail.scrollLeft!==left||rail.scrollTop!==top)moved()
      timer=requestAnimationFrame(tick)
    }
    return {move(m){at=m;timer||=requestAnimationFrame(tick)},stop(){cancelAnimationFrame(timer)}}
  }

  // 框选：从 e 按下的地方拖出一个框，碰到的片段随时交给 pick。
  function marquee(e,pick,done){
    const at=m=>{const r=lanes.getBoundingClientRect();return [m.clientX-r.left,m.clientY-r.top]}
    const [x0,y0]=at(e),edge=follow(update,true)
    let last=e
    function update(){
      const [x,y]=at(last),l=Math.min(x,x0),t=Math.min(y,y0),r=Math.max(x,x0),b=Math.max(y,y0)
      let el=$('#marquee',lanes)
      if(!el){el=document.createElement('div');el.id='marquee';lanes.append(el)}
      const cut=v=>clamp(v,0,lanes.clientWidth)
      Object.assign(el.style,{left:cut(l)+'px',top:Math.max(0,t)+'px',width:cut(r)-cut(l)+'px',height:Math.min(b,lanes.clientHeight)-Math.max(0,t)+'px'})
      const hit=$$('.clip[data-clip]',lanes).filter(c=>{
        const cl=c.offsetLeft,ct=c.parentElement.offsetTop+c.offsetTop
        return cl<r&&cl+c.offsetWidth>l&&ct<b&&ct+c.offsetHeight>t
      })
      pick(hit.map(c=>c.dataset.clip))
    }
    return {
      move(m){last=m;edge.move(m);update()},
      stop(){edge.stop();$('#marquee',lanes)?.remove()},
      end(){this.stop();done()}
    }
  }
  const observer=new ResizeObserver(layout)
  observer.observe(rail)
  return {layout,ruler,reveal,snap,timeAt,follow,marquee,
    zoom:(k,x)=>set(scale()*k,x),fit:()=>{pps=null;layout();rail.scrollLeft=0},
    // 缩放滑杆用 0～100，按倍数均匀分布。
    get level(){const a=fitScale(),b=maxScale();return b>a?Math.log(scale()/a)/Math.log(b/a)*100:0},
    set level(v){const a=fitScale();set(a*Math.pow(maxScale()/a,v/100))},
    close:()=>{observer.disconnect();cancelAnimationFrame(frame)}}
}
