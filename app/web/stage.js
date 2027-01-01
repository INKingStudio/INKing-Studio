// 剪辑页的画面：单击选中、拖动画框和箭头、调参数的示意框、放大和平移，还有画面上的右键菜单。
import {$,$$,api,esc,enc,toast,media} from './common.js'
import {openMenu,copyFrame} from './menu.js'
import {clamp,get,placement,corners,inside} from './clips.js'

const MARK={rect:'框',arrow:'箭头'}

export const stageHtml=`<div class="toolbar row">
   <button id="cutArrow" data-tool="arrow" aria-pressed="false" title="打开后在画面上拖是画箭头">箭头</button><button id="cutUndo" title="撤销 Ctrl+Z" disabled>↶</button><button id="cutFocus" title="放大看 F">放大看</button><button id="cutZoom" title="画面恢复 100% Alt+Shift+Z" hidden></button>
   <span class="separator"></span><strong id="cutHead"></strong><span class="muted" id="cutChanges"></span></div>
   <div class="stage"><div class="picture"><video id="film" playsinline preload="auto"></video><canvas id="hold" hidden></canvas><canvas id="marks"></canvas></div><div id="overlap" hidden></div><div id="stageMsg"></div><div id="flag"></div></div>`

// 画框和箭头。box 按画面比例写：框是 [左, 上, 宽, 高]，箭头是 [起点 x, 起点 y, 横向位移, 纵向位移]。
function paint(ctx,w,h,marks){
  for(const a of marks){
    const [x,y,u,v]=a.box.map((n,i)=>n*(i%2?h:w))
    ctx.save()
    ctx.strokeStyle=ctx.fillStyle='#ffbc47'
    ctx.shadowColor='#000b';ctx.shadowBlur=3
    ctx.lineWidth=Math.max(2,w/430)
    if(a.kind==='arrow'){
      const angle=Math.atan2(v,u),r=w/45
      ctx.beginPath();ctx.moveTo(x,y);ctx.lineTo(x+u,y+v);ctx.stroke()
      ctx.beginPath();ctx.moveTo(x+u,y+v)
      for(const delta of [-.45,.45])ctx.lineTo(x+u-r*Math.cos(angle+delta),y+v-r*Math.sin(angle+delta))
      ctx.closePath();ctx.fill()
    }else ctx.strokeRect(x,y,u,v)
    ctx.restore()
  }
}

export function mountStage(cut){
  const {id,v,pic,stage,canvas,overlap,now,frameOf,clipById}=cut
  const ctx=canvas.getContext('2d'),layerCache=new Map()
  // unit 是屏幕上 1 像素合多少画布像素，line 是轮廓的粗细。放大画面时轮廓、四角和编号在屏幕上的大小不变。
  // seen 是画面露出来的那一块：左、上、右、下，按画布像素。
  let zoom=1,px=0,py=0,unit=1,line=2,seen=[0,0,0,0]
  function layout(){
    if(!cut.tl)return
    const k=Math.min(stage.clientWidth/cut.tl.canvas.width,stage.clientHeight/cut.tl.canvas.height)
    pic.style.width=Math.floor(k*cut.tl.canvas.width)+'px';pic.style.height=Math.floor(k*cut.tl.canvas.height)+'px'
    px=clamp(px,-pic.offsetWidth*(zoom-1),0);py=clamp(py,-pic.offsetHeight*(zoom-1),0)
    pic.style.transform=`translate(${px}px,${py}px) scale(${zoom})`
    $('#cutZoom').hidden=zoom===1;$('#cutZoom').textContent=Math.round(zoom*100)+'%'
    const r=devicePixelRatio||1
    canvas.width=Math.round(pic.offsetWidth*r*Math.min(zoom,3));canvas.height=Math.round(pic.offsetHeight*r*Math.min(zoom,3))
    unit=canvas.width/(pic.offsetWidth*zoom);line=Math.max(2,pic.offsetWidth/480)*unit
    const a=stage.getBoundingClientRect(),b=pic.getBoundingClientRect()
    seen=[a.left-b.left,a.top-b.top,a.right-b.left,a.bottom-b.top].map((n,i)=>clamp(n*unit,0,i%2?canvas.height:canvas.width))
    overlap.hidden=true
    draw()
  }
  const observer=new ResizeObserver(layout);observer.observe(stage)

  // ---------- 正看着的这一帧 ----------
  // 定住的画面按时间往下取整就是那一帧，记到毫秒的时间会差一点点。放到片尾时时间等于片长，算最后一帧。
  const frameAt=t=>clamp(Math.floor((Math.round(t*1000)+.6)/1000*cut.fps),0,Math.max(0,frameOf(cut.dur)-1))
  // 停在正看着的这一帧，时间落在帧里靠前的地方：点到谁、笔画记在哪一刻、Agent 去看哪一帧，才和人看到的是同一张画面。
  // 播放中停下时，画面上多半已经是下一帧，时间还没走到，所以四舍五入。
  const near=()=>(Math.min(frameOf(now()),Math.max(0,frameOf(cut.dur)-1))+.22)/cut.fps
  function stay(){
    const f=frameAt(now()),off=now()*cut.fps-f
    if(!v.paused||cut.jog.reversing)cut.seek(near())
    else if(off<-.001||off>.45)cut.seek((f+.22)/cut.fps)
  }
  v.addEventListener('pause',()=>{if(!v.seeking&&!v.ended&&!cut.jog.reversing&&cut.want==null&&!cut.closed)cut.seekTo(near())})
  // 拖浮标和往回放时不走 settle，笔画也得跟着换。
  v.addEventListener('seeked',draw)

  // ---------- 画 ----------
  const toPaint=m=>m.type==='rect'?{kind:'rect',box:m.box}:{kind:'arrow',box:[m.from[0],m.from[1],m.to[0]-m.from[0],m.to[1]-m.from[1]]}
  // 横平竖直的轮廓收进画面里，铺满画面或比画面还大的片段才看得到边。
  function polygon(q,color,wide=1,dash){
    const W=canvas.width,H=canvas.height,w=line*wide,flat=Math.min(Math.abs(q[0][0]-q[1][0]),Math.abs(q[0][1]-q[1][1]))<1e-4
    ctx.save();ctx.strokeStyle=color;ctx.lineWidth=w;ctx.setLineDash(dash?[line*5,line*3]:[]);ctx.shadowColor='#000b';ctx.shadowBlur=3
    ctx.beginPath();q.forEach(([x,y],i)=>ctx[i?'lineTo':'moveTo'](...flat?[clamp(x*W,w/2,W-w/2),clamp(y*H,w/2,H-w/2)]:[x*W,y*H]));ctx.closePath();ctx.stroke();ctx.restore()
  }
  // 编号写在笔画旁边：框的写在上沿外面，箭头的写在起点后面，放不下或压着别的编号就换一边。放大以后看不见的笔画不写。
  // 画布最多按 3 倍画，再放大时字不能小于 12 个画布像素，否则会糊。
  function tag(m,text,taken){
    const W=canvas.width,H=canvas.height,[L,T,R,B]=seen,size=Math.max(13*unit,12),h=size*1.5,edge=Math.max(2,W/430)/2
    const [x,y,u,s]=toPaint(m).box.map((n,i)=>n*(i%2?H:W)),len=Math.hypot(u,s)||1
    if(Math.max(x,x+u)<L||Math.min(x,x+u)>R||Math.max(y,y+s)<T||Math.min(y,y+s)>B||m.type==='rect'&&x<L&&y<T&&x+u>R&&y+s>B)return
    ctx.save();ctx.font=`600 ${size}px "Microsoft YaHei"`
    const w=ctx.measureText(text).width+size*.8
    const spots=m.type==='rect'?[[x-edge,y-edge-h],[x-edge,y+s+edge],[x+edge,y+edge]].map(([a,b])=>[clamp(a,L,R-w),b]):
      [[-u,-s],[s,-u],[-s,u]].map(([i,j])=>{const far=(Math.abs(i)*w+Math.abs(j)*h)/len/2+size*.4;return [x+i/len*far-w/2,y+j/len*far-h/2]})
    const fits=([a,b])=>a>=L&&b>=T&&a+w<=R&&b+h<=B,free=([a,b])=>taken.every(([c,d,e,f])=>a>=c+e||c>=a+w||b>=d+f||d>=b+h)
    const [a,b]=spots.find(p=>fits(p)&&free(p))||spots.find(fits)||[clamp(spots[0][0],L,R-w),clamp(spots[0][1],T,B-h)]
    taken.push([a,b,w,h])
    ctx.shadowColor='#000b';ctx.shadowBlur=3;ctx.fillStyle='#ffbc47';ctx.beginPath();ctx.roundRect(a,b,w,h,size*.2);ctx.fill()
    ctx.shadowColor='transparent';ctx.fillStyle='#1c1409';ctx.textBaseline='middle';ctx.fillText(text,a+size*.4,b+h*.52)
    ctx.restore()
  }
  // 高亮的那一段调好以后的位置，也就是示意框。这一刻画面上有它才画，画出来了才能拖。
  function wanted(){
    const c=cut.layers.some(e=>e.id===cut.focus)&&clipById(cut.focus)[1]
    if(!c)return null
    const want={...c,...cut.adjust[c.id]},p=placement(want,cut.tl)
    return {c,want,p,q:corners(p,cut.tl)}
  }
  // 示意框的四角，在画面外面的按画面边上算，不然够不着。
  const grips=q=>q.map(([x,y])=>[clamp(x,0,1),clamp(y,0,1)])
  function draw(){
    const W=canvas.width,H=canvas.height,f=frameAt(now()),playing=!v.paused||cut.jog.reversing
    ctx.clearRect(0,0,W,H)
    // 离开这一页以后，还没回来的请求也会走到这里。
    if(!cut.tl||cut.closed)return
    // 列出的各层只对那一帧有效。
    if(overlap.dataset.key!==layerKey())overlap.hidden=true
    // 画面在动的时候，手上的各层还是停下那一刻的。
    if(!playing&&!cut.scrubbing){
      const many=cut.sels.length>1,b=wanted(),set=cut.adjust[cut.focus],open=$('#cutAdjust').open
      for(const e of cut.layers)if(cut.sels.includes(e.id)&&e.id!==cut.focus)polygon(e.corners,'#62f6d5a6',.75)
      // 展开了还没调时，示意框就在原处，只画它。
      if(set||!open)for(const e of cut.layers)if(e.id===cut.focus)polygon(e.corners,'#62f6d5',many?1.75:1)
      if(b&&set){
        const {c,want,p}=b,k=W/cut.tl.canvas.width
        ctx.save();ctx.translate(p.cx*k,p.cy*k);ctx.rotate(p.rot*Math.PI/180)
        if('text' in c){
          ctx.font=`${get(want,'size')*cut.tl.canvas.height*k}px "Microsoft YaHei"`;ctx.fillStyle=c.fill||'#ffffff';ctx.textAlign='center';ctx.textBaseline='middle';ctx.globalAlpha=.85
          const lines=c.text.split('\n');lines.forEach((l,i)=>ctx.fillText(l,0,(i-(lines.length-1)/2)*p.h/lines.length*k))
        }else if(cut.sprite?.key===spriteKey()&&cut.sprite.img.complete&&cut.sprite.img.naturalWidth){
          const img=cut.sprite.img,cr=c.crop||[0,0,1,1]
          ctx.globalAlpha=.8*get(want,'opacity')
          ctx.drawImage(img,cr[0]*img.naturalWidth,cr[1]*img.naturalHeight,cr[2]*img.naturalWidth,cr[3]*img.naturalHeight,-p.w*k/2,-p.h*k/2,p.w*k,p.h*k)
        }
        ctx.restore()
      }
      if(b&&(set||open))polygon(b.q,'#ffbc47',1,true)
      if(b&&open)for(const [x,y] of grips(b.q)){
        const s=4*unit
        ctx.fillStyle='#ffbc47';ctx.strokeStyle='#1c1409';ctx.lineWidth=unit
        ctx.fillRect(clamp(x*W,s,W-s)-s,clamp(y*H,s,H-s)-s,2*s,2*s);ctx.strokeRect(clamp(x*W,s,W-s)-s,clamp(y*H,s,H-s)-s,2*s,2*s)
      }
    }
    // 每笔只在自己那一帧显示，播放时都不画。一共不止一笔才写编号，旧笔画没有编号的按同类先后数。
    const here=[],names=[],taken=[]
    if(!playing)for(const list of [cut.old,cut.marks]){
      const count={rect:0,arrow:0}
      for(const m of list){
        const n=m.n??count[m.type]+1
        count[m.type]++
        if(frameAt(m.t)!==f)continue
        here.push(m)
        if(list.length>1)names.push([m,MARK[m.type]+' '+n])
      }
    }
    if(cut.drag?.mark)here.push(cut.drag.mark)
    paint(ctx,W,H,here.map(toPaint))
    for(const [m,text] of names)tag(m,text,taken)
  }

  // ---------- 这一刻的各层 ----------
  const layerKey=()=>cut.viewing+'|'+frameAt(now())
  // 按一帧的正中间问：片段的起止不一定在整帧上，出片时四舍五入到帧，问正中间才和画面一样。
  async function refreshLayers(){
    if(!cut.tl||cut.viewing==null)return
    const key=layerKey(),t=((frameAt(now())+.5)/cut.fps).toFixed(4)
    if(!layerCache.has(key))layerCache.set(key,api(`/api/timeline/layers?id=${enc(id)}&step=${cut.viewing}&t=${t}`).then(r=>r.layers).catch(()=>{layerCache.delete(key);return []}))
    const got=await layerCache.get(key)
    if(key===layerKey()){cut.layers=got;draw()}
    return got
  }
  const spriteKey=()=>cut.focus+'|'+layerKey()
  function loadSprite(){
    const [t,c]=cut.focus?clipById(cut.focus):[]
    if(!c||'text' in c||t.kind==='audio'||!$('#cutAdjust').open&&!cut.adjust[cut.focus])return
    const key=spriteKey()
    if(cut.sprite?.key===key)return
    cut.sprite={key,img:new Image()}
    cut.sprite.img.onload=draw
    api(`/api/timeline/clip_frame?id=${enc(id)}&step=${cut.viewing}&clip=${enc(cut.focus)}&t=${now()}&width=480`).then(r=>{if(cut.sprite?.key===key)cut.sprite.img.src=media(r.path)}).catch(()=>{})
  }
  function settle(){draw();refreshLayers();loadSprite();cut.sync()}

  // ---------- 工具栏、放大和平移 ----------
  function setArrow(on){
    cut.arrow=on
    $('#cutArrow').classList.toggle('on',on);$('#cutArrow').setAttribute('aria-pressed',on)
  }
  $('#cutArrow').onclick=()=>setArrow(!cut.arrow)
  $('#cutUndo').onclick=cut.undo
  $('#cutZoom').onclick=()=>{zoom=1;px=py=0;layout()}
  $('#cutFocus').onclick=()=>{$('.center').classList.toggle('focus');requestAnimationFrame(layout)}
  // 指针在画面上的位置，按画面比例，左上角是 0。
  const spot=e=>{const r=pic.getBoundingClientRect();return [(e.clientX-r.left)/r.width,(e.clientY-r.top)/r.height]}
  const at=e=>spot(e).map(x=>clamp(x,0,1))
  stage.onwheel=e=>{
    if(!cut.tl||overlap.contains(e.target))return
    e.preventDefault()
    const [x,y]=at(e),z=clamp(zoom*(e.deltaY<0?1.25:.8),1,8)
    px-=(z-zoom)*x*pic.offsetWidth;py-=(z-zoom)*y*pic.offsetHeight;zoom=z;layout()
  }
  stage.onpointerdown=e=>{
    if(e.button!==1)return
    e.preventDefault()
    const sx=e.clientX-px,sy=e.clientY-py
    stage.setPointerCapture(e.pointerId)
    stage.onpointermove=m=>{px=m.clientX-sx;py=m.clientY-sy;layout()}
    stage.onlostpointercapture=()=>{stage.onpointermove=stage.onlostpointercapture=null}
  }
  const zoomPicture=k=>{const z=clamp(zoom*k,1,8);px-=(z-zoom)*pic.offsetWidth/2;py-=(z-zoom)*pic.offsetHeight/2;zoom=z;layout()}

  // ---------- 单击选中 ----------
  // Ctrl 和 Shift 按按下时的算，列出几层以后点哪一层也照它来。
  const choose=(d,cid)=>d.shift?cut.reachClip(cid,d.ctrl):d.ctrl?cut.toggleClip(cid):cut.selectClip(cid)
  async function pick(d){
    const n=cut.viewing,key=layerKey(),held=d.ctrl||d.shift,got=await refreshLayers()
    if(cut.closed||n!==cut.viewing)return
    const hits=(got||[]).filter(L=>inside(d.start,L.corners))
    if(!hits.length){
      if(!held)cut.selectClip(null)
      return toast(`这里没有片段，可以拖出一个${cut.arrow?'箭头':'框'}`)
    }
    if(!held||hits.length===1)choose(d,hits[0].id)
    if(hits.length===1||key!==layerKey())return
    overlap.innerHTML='<small>这里的片段</small>'+hits.map(h=>{const on=cut.sels.includes(h.id);return `<button class="${on?'on':''}" data-hit="${esc(h.id)}" aria-pressed="${on}">${esc(h.label)}${on?'　✓':''}<br><span class="muted">${esc(h.id)}　${esc(h.track)}${h.main?'　主轨':''}</span></button>`}).join('')
    overlap.dataset.key=key;overlap.hidden=false
    const r=stage.getBoundingClientRect()
    overlap.style.left=clamp(d.x-r.left+10,4,r.width-overlap.offsetWidth-5)+'px'
    overlap.style.top=clamp(d.y-r.top+5,4,r.height-overlap.offsetHeight-5)+'px'
    $$('[data-hit]',overlap).forEach(b=>b.onclick=()=>{overlap.hidden=true;choose(d,b.dataset.hit)})
  }

  // ---------- 拖动 ----------
  const r4=x=>Math.round(x*1e4)/1e4
  // 按在示意框的四角附近是改大小，按在里面是挪位置。
  function grab(p){
    const b=$('#cutAdjust').open&&wanted()
    if(!b)return null
    const r=pic.getBoundingClientRect(),{width:W,height:H}=cut.tl.canvas,center=[b.p.cx/W,b.p.cy/H],reach=Math.min(12,b.p.w/W*r.width/3,b.p.h/H*r.height/3)
    const g=grips(b.q).find(([x,y])=>Math.hypot((x-p[0])*r.width,(y-p[1])*r.height)<=reach)
    if(!g)return inside(p,b.q)?{type:'move',cursor:'move',x0:get(b.want,'x'),y0:get(b.want,'y')}:null
    const key='text' in b.c?'size':'scale'
    return {type:'scale',cursor:(g[0]-center[0])*(g[1]-center[1])<0?'nesw-resize':'nwse-resize',key,center,base:get(b.want,key),most:key==='size'?.5:10}
  }
  // 按下先不动手：松开时移动不到 6 个屏幕像素算单击，够了才开始画或拖示意框，起点是按下的位置。
  canvas.onpointerdown=e=>{
    if(e.button)return
    overlap.hidden=true
    stay()
    cut.drag={start:at(e),x:e.clientX,y:e.clientY,ctrl:e.ctrlKey,shift:e.shiftKey,id:'画面 '+e.timeStamp,type:null,mark:null}
    canvas.setPointerCapture(e.pointerId)
  }
  canvas.onpointermove=e=>{
    const d=cut.drag,p=spot(e)
    if(!d){canvas.style.cursor=!cut.arrow&&grab(p)?.cursor||'';return}
    if(!d.type){
      if(Math.hypot(e.clientX-d.x,e.clientY-d.y)<6)return
      cut.old=[]
      Object.assign(d,!cut.arrow&&grab(d.start)||{type:cut.arrow?'arrow':'rect'})
    }
    const r=pic.getBoundingClientRect(),[sx,sy]=d.start
    if(d.type==='move')return cut.edit(()=>{cut.setParam('x',d.x0+p[0]-sx);cut.setParam('y',d.y0+p[1]-sy)},d.id)
    if(d.type==='scale'){
      const far=([x,y])=>Math.max(10,Math.hypot((x-d.center[0])*r.width,(y-d.center[1])*r.height))
      return cut.setParam(d.key,clamp(d.base*far(p)/far(d.start),.01,d.most),d.id)
    }
    // 太小的不要，也不显示，看到了才是画上了。
    const [x,y]=at(e),w=Math.abs(x-sx),h=Math.abs(y-sy)
    d.mark=d.type==='rect'?w*r.width>=6&&h*r.height>=6?{type:'rect',box:[Math.min(x,sx),Math.min(y,sy),w,h].map(r4)}:null:
      Math.hypot(w*r.width,h*r.height)>=12?{type:'arrow',from:d.start.map(r4),to:[x,y].map(r4)}:null
    draw()
  }
  canvas.onpointerup=()=>{
    const d=cut.drag
    cut.drag=null
    // 拖到一半按了 Esc，这一次就作废。
    if(!d)return
    if(!d.type){cut.old=[];draw();return pick(d)}
    if(d.mark)cut.addMark(d.mark)
    cut.endDrag();draw()
  }
  // 被系统打断：没画完的一笔不留。切走窗口时只有 lostpointercapture，正常松手时它在 pointerup 后面。
  canvas.onpointercancel=canvas.onlostpointercapture=()=>{if(cut.drag){cut.drag=null;cut.endDrag();draw()}}

  stage.oncontextmenu=async e=>{
    e.preventDefault()
    if(!cut.tl)return
    stay()
    const p=at(e),inPicture=e.target===canvas,got=inPicture&&cut.peek==null?(await refreshLayers()||[]).filter(L=>inside(p,L.corners)):[]
    if(cut.closed)return
    openMenu(e,[
      ...(got.length?['这里的片段',...got.slice(0,6).map(L=>({label:L.label+(L.main?'　主轨':''),on:cut.sels.includes(L.id),run:()=>cut.selectClip(L.id)})),null]:[]),
      {label:'写意见',key:'M',run:cut.ask.note},{label:'复制这一帧的画面',run:()=>copyFrame(v)},null,
      {label:$('.center').classList.contains('focus')?'退出放大看':'放大看',key:'F',run:()=>$('#cutFocus').click()},
      {label:'画面恢复 100%',key:'Alt+Shift+Z',off:zoom===1,run:()=>$('#cutZoom').click()},
      {label:cut.compare?'结束对比':'和上一步对比',key:'V',off:!(cut.shown>0),run:cut.toggleCompare}
    ])
  }
  cut.onLeave(()=>observer.disconnect())
  Object.assign(cut,{draw,refreshLayers,loadSprite,settle,layout,zoomPicture,setArrow})
}
