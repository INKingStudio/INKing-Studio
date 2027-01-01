// 片段的参数、长度、在画布上的位置，和两步之间的差别。只算，不碰页面。
export const clamp=(v,a,b)=>Math.max(a,Math.min(b,v))
const DEF={x:0,y:0,scale:1,rotate:0,opacity:1,speed:1,volume:1,size:.06,fit:'contain',align:'center'}
export const get=(c,k)=>c[k]??(k==='y'&&'text' in c?.38:DEF[k])
export const length=c=>'text' in c?c.duration:(c.out-c.in)/(c.speed??1)
export const total=tl=>Math.max(0,...tl.tracks.flatMap(t=>t.clips.map(c=>c.at+length(c))))
export const fmt=v=>typeof v==='number'?String(Math.round(v*1000)/1000):String(v)

// 时间线上轨道从上到下的次序，和剪映一样：主轨在中间，往上是叠在上面的画面层（越上越靠前），往下是音轨。
export function rowsOf(tl){
  const visual=tl.tracks.filter(t=>t.kind!=='audio'),main=visual.find(t=>t.main)
  return [...visual.filter(t=>t!==main).reverse(),main,...tl.tracks.filter(t=>t.kind==='audio')].filter(Boolean)
}
// 片段 c 里离 t 最近的时间。避开两头，那里和前后片段是同一个时间。
export const within=(c,t)=>{const e=Math.min(1e-3,length(c)/2);return clamp(t,c.at+e,c.at+length(c)-e)}
// 两处之间的片段，中间隔着的轨道也算。from、to 是 {t,row}，row 是 rows 里的第几条。
export function reach(rows,from,to){
  const [a,b]=[from.t,to.t].sort((x,y)=>x-y),[top,end]=[from.row,to.row].sort((x,y)=>x-y)
  return rows.slice(top,end+1).flatMap(r=>r.clips.filter(c=>c.at<=b&&c.at+length(c)>a).map(c=>c.id))
}
// ids 里离 p 最近的一段：先看隔几条轨道，再看隔多久。一段都没有就是 null。
export function nearest(rows,ids,p){
  const on=new Set(ids)
  return rows.flatMap((r,i)=>r.clips.filter(c=>on.has(c.id)).map(c=>({id:c.id,far:Math.abs(i-p.row),gap:Math.abs(within(c,p.t)-p.t)}))).sort((x,y)=>x.far-y.far||x.gap-y.gap)[0]?.id??null
}

// 片段在画布上的中心、宽高（像素）和旋转。和 render.py 的 placement 一致。
export function placement(c,tl){
  const W=tl.canvas.width,H=tl.canvas.height
  if('text' in c){
    const fs=get(c,'size')*H,lines=c.text.split('\n')
    const w=Math.max(...lines.map(l=>[...l].reduce((s,ch)=>s+(ch.codePointAt(0)>=0x2e80?1:.55),0)))*fs,h=lines.length*fs*1.25
    const px=(.5+get(c,'x'))*W,py=(.5+get(c,'y'))*H,al=get(c,'align')
    return {cx:al==='left'?px+w/2:al==='right'?px-w/2:px,cy:py,w,h,rot:0}
  }
  const m=tl.media[c.media],[cw,ch]=c.crop?[c.crop[2]*m.width,c.crop[3]*m.height]:[m.width,m.height]
  const sc=get(c,'scale'),fit=get(c,'fit')
  let w=W*sc,h=H*sc
  if(fit!=='stretch'){const z=(fit==='contain'?Math.min:Math.max)(W/cw,H/ch)*sc;w=cw*z;h=ch*z}
  return {cx:W/2+get(c,'x')*W,cy:H/2+get(c,'y')*H,w,h,rot:get(c,'rotate')}
}
export function corners(p,tl){
  const a=p.rot*Math.PI/180,co=Math.cos(a),si=Math.sin(a)
  return [[-1,-1],[1,-1],[1,1],[-1,1]].map(([i,j])=>{const dx=i*p.w/2,dy=j*p.h/2;return [(p.cx+dx*co-dy*si)/tl.canvas.width,(p.cy+dx*si+dy*co)/tl.canvas.height]})
}
export function inside([x,y],q){
  let r=false
  for(let i=0,j=q.length-1;i<q.length;j=i++){const [xi,yi]=q[i],[xj,yj]=q[j];if((yi>y)!==(yj>y)&&x<(xj-xi)*(y-yi)/(yj-yi)+xi)r=!r}
  return r
}

// 这一步和上一步比，哪些片段是新的、改过的、删掉的。
export function diff(cur,prev){
  const before=new Map((prev?.tracks||[]).flatMap(t=>t.clips.map(c=>[c.id,JSON.stringify({...c,track:t.id})])))
  const out=new Map()
  for(const t of cur.tracks)for(const c of t.clips){
    const o=before.get(c.id)
    if(o==null)out.set(c.id,'add')
    else if(o!==JSON.stringify({...c,track:t.id}))out.set(c.id,'chg')
    before.delete(c.id)
  }
  return {marks:out,removed:[...before.keys()],added:[...out].filter(x=>x[1]==='add').map(x=>x[0]),changed:[...out].filter(x=>x[1]==='chg').map(x=>x[0])}
}
