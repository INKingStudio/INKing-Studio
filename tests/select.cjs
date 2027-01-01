// 按住 Shift 是从上一个位置选到点的位置，按住 Ctrl 是加减：剪辑页的轨道、刻度和画面。
// timeline.cjs 最后会跑这一组，也可以单独跑。工程自己建，测完回到首页。
const run=async({p,snap,api,click,path,assert,media})=>{
 const passed=msg=>console.log('PASS '+msg)
 const file=f=>path.join(media,f),ev=f=>p.evaluate(f),wait=ms=>p.waitForTimeout(ms),key=k=>p.keyboard.press(k)
 const NONE=[],CTRL=['Control'],SHIFT=['Shift'],BOTH=['Control','Shift']
 const holding=async(keys,act)=>{for(const k of keys)await p.keyboard.down(k);await act();for(const k of keys)await p.keyboard.up(k)}
 const same=(a,b,why)=>assert.deepEqual(a,b,why)

 // 主轨 10 段，每段 2 秒，首尾相接；V2 叠两段：4～7 秒和 12～15 秒；一段字从头到尾都在。
 const made=await api('timeline/create',{name:'选中和加减',width:1280,height:720,fps:30})
 await api('timeline/edit',{id:made.id,title:'搭好',ops:[...Array.from({length:10},(_,i)=>({op:'add_clip',path:file(i%3===2?'Close_V2.mp4':'PaperMoon_V1.mp4'),in:0,out:2})),
  {op:'add_track',kind:'video'},{op:'add_clip',path:file('PaperMoon_V2.mp4'),track:'V2',at:4,duration:3,scale:.3},{op:'add_clip',path:file('PaperMoon_V2.mp4'),track:'V2',at:12,duration:3,scale:.3},
  {op:'add_text',text:'一直在的字',at:0,duration:20}]})
 await click('#home');await p.waitForSelector('#bring');await p.evaluate(id=>localStorage.setItem('lastCut',id),made.id)
 await click('#cut');await p.waitForFunction(()=>document.querySelector('#film')?.readyState>=2&&document.querySelectorAll('#lanes .lane.main .clip').length===10,null,{timeout:60000})
 const order=await p.$$eval('.lane[data-track]',x=>x.map(e=>e.dataset.track));same(order.filter(x=>x!=='A1'),['T1','V2','V1'],'轨道从上到下')

 // 片段写成“轨道@开始”，从上到下、从左到右。
 const picked=()=>p.$$eval('#lanes .clip.sel',x=>x.map(e=>e.parentElement.dataset.track+'@'+Math.round(+e.dataset.t))),main=(a,b=a)=>Array.from({length:(b-a)/2+1},(_,i)=>'V1@'+(a+i*2))
 const still=()=>p.waitForFunction(()=>!document.querySelector('#film').seeking)
 const near=async(t,why='浮标')=>{await still();const x=await ev(()=>document.querySelector('#film').currentTime);assert(Math.abs(x-t)<.06,`${why}应在 ${t}，实际 ${x}`)}
 const at=(t,lane,dy=.5)=>p.evaluate(([t,lane,dy])=>{const l=document.querySelector('#lanes').getBoundingClientRect(),r=document.querySelector(lane==='刻度'?'#ruler':`#lanes [data-track="${lane}"]`).getBoundingClientRect();return [l.left+l.width*t/20,r.top+r.height*dy]},[t,lane,dy])
 const tap=async(keys,t,lane)=>holding(keys,async()=>p.mouse.click(...await at(t,lane)))
 // 按下、拖过去、松手。mid 是松手前要看的。
 const pull=async(keys,a,b,mid)=>holding(keys,async()=>{await p.mouse.move(...await at(...a));await p.mouse.down();await p.mouse.move(...await at(...b),{steps:8});await mid?.();await p.mouse.up()})
 const spans=async(total=20,digits=1)=>(await p.$$eval('#timeSelection:not([hidden]) i',(x,total)=>x.map(e=>{const a=parseFloat(e.style.left),w=+e.style.width.match(/([\d.]+)%/)[1];return [a*total/100,(a+w)*total/100]}),total)).map(r=>r.map(v=>+v.toFixed(digits)))
 const goto=async t=>{await p.fill('#cutFrame',''+Math.round(t*30));await p.press('#cutFrame','Enter');await near(t)}

 // ---------- 轨道上按住 Shift ----------
 await tap(NONE,5,'V1');await near(5);same(await picked(),main(4))
 await tap(SHIFT,13,'V1');same(await picked(),main(4,12),'从高亮的那一段选到点的位置');await near(5)
 await tap(SHIFT,9,'V1');same(await picked(),main(4,8),'接着点别处，还是从同一段重新拉');await tap(SHIFT,1,'V1');same(await picked(),main(0,4),'往回也能选')
 await tap(CTRL,17,'V1');same(await picked(),[...main(0,4),...main(16)]);await tap(SHIFT,19,'V1');same(await picked(),main(16,18),'从刚才 Ctrl 点的那一段选起，别的去掉')
 await tap(BOTH,13,'V1');same(await picked(),main(12,18),'两个键一起按，原来选的留着');await near(5)
 await key('Control+z');same(await picked(),main(16,18),'撤销退一步')
 await tap(NONE,5,'V2');await near(5);await tap(SHIFT,9,'V1');same(await picked(),['V2@4',...main(4,8)],'跨轨道时两条轨道都选')
 await tap(NONE,9,'V1');await tap(SHIFT,13,'T1');same(await picked(),['T1@0','V2@12',...main(8,12)],'中间隔着的轨道也算');await snap('16-按住 Shift 选到这里')
 await tap(NONE,9,'T1');await tap(SHIFT,13,'V1');same(await picked(),['T1@0','V2@12',...main(8,12)],'高亮的那段很长时，从浮标那里算');await near(9)
 // 没有高亮的片段：从浮标选到点的位置，只算点的那条轨道；离浮标最近的一段成为高亮。
 await tap(NONE,10.5,'V2');await near(10.5);same(await picked(),[]);await tap(SHIFT,17,'V1');same(await picked(),main(10,16));await near(10.5)
 await tap(SHIFT,13,'V1');same(await picked(),main(10,12));await tap(SHIFT,8.5,'V2');same(await picked(),main(8,10),'点在空白处也一样')
 // 拖着走时跟着指针，松手才算；只算一步撤销。
 await pull(SHIFT,[13,'V1'],[17,'V1'],async()=>{same(await picked(),main(10,16));assert.equal(await p.locator('#marquee').count(),0)});same(await picked(),main(10,16));await near(10.5)
 await key('Control+z');same(await picked(),main(8,10));await pull(SHIFT,[11,'V1'],[13,'V2']);same(await picked(),['V2@12',...main(10,12)])
 passed('轨道上按住 Shift：从高亮的那一段选到点的位置，隔着的轨道也算，接着点就重新拉；没有高亮的从浮标算；浮标不动')

 // ---------- 轨道上按住 Ctrl ----------
 await tap(NONE,3,'V1');await tap(CTRL,5,'V1');same(await picked(),main(2,4));await tap(CTRL,9.5,'V2');same(await picked(),main(2,4),'点在空白处什么都不变');await near(3)
 await pull(CTRL,[5,'V1'],[9,'V1'],async()=>{same(await picked(),['V1@2','V1@6','V1@8']);assert.equal(await p.locator('#marquee').count(),1)});same(await picked(),['V1@2','V1@6','V1@8'],'框到的没选就加上，已选就去掉')
 await key('Control+z');same(await picked(),main(2,4));await tap(CTRL,3,'V1');same(await picked(),main(4));await near(3)
 await pull(NONE,[9,'V1'],[3,'V1']);same(await picked(),main(2,8));await tap(SHIFT,13,'V1');same(await picked(),main(8,12),'框选以后，从开始框的那一头选起')
 passed('轨道上按住 Ctrl：单击和框选都是没选就加上、已选就去掉，点空白处不变；浮标不动')

 // ---------- 刻度上按住 Shift ----------
 await goto(6);await tap(SHIFT,10,'刻度');same(await spans(),[[6,10]],'没有时间段，从浮标算');await near(6)
 await tap(SHIFT,3,'刻度');same(await spans(),[[3,6]],'接着往回选，从同一头算');await key('Alt+x');same(await spans(),[])
 await key('n');await tap(SHIFT,3.4,'刻度');same((await spans(20,3))[0][1],6.033,'往回选时带上浮标这一帧');await key('Alt+x');await key('n')
 await pull(NONE,[4,'刻度'],[6,'刻度']);same(await spans(),[[4,6]]);await tap(SHIFT,9,'刻度');same(await spans(),[[4,9]]);await tap(SHIFT,2,'刻度');same(await spans(),[[2,4]],'从上次按下的那一头算')
 await key('Control+z');await key('Control+z');same(await spans(),[[4,6]]);await tap(SHIFT,2,'刻度');same(await spans(),[[2,6]],'撤销以后那一头作废，改从最近一段的另一头算')
 await pull(NONE,[8,'刻度'],[6,'刻度']);await tap(SHIFT,9,'刻度');same(await spans(),[[8,9]])
 await pull(CTRL,[12,'刻度'],[14,'刻度']);same(await spans(),[[8,9],[12,14]]);await tap(BOTH,16,'刻度');same(await spans(),[[8,9],[12,16]],'两个键一起按，别的时间段留着');await tap(SHIFT,17,'刻度');same(await spans(),[[12,17]],'只按 Shift 就只留这一段')
 await pull(SHIFT,[18,'刻度'],[19,'刻度'],async()=>same(await spans(),[[12,19]]));same(await spans(),[[12,19]]);await key('Control+z');same(await spans(),[[12,17]],'拖一次只算一步');await near(6)
 passed('刻度上按住 Shift：从上次按下的那一头选到这里，没有时间段从浮标算；撤销、取消以后那一头作废；浮标不动')

 // ---------- 刻度上按住 Ctrl ----------
 const before=await picked()
 await pull(CTRL,[14,'刻度'],[16,'刻度']);same(await spans(),[[12,14],[16,17]],'从选好的一段里拖是减掉拖过的部分');await tap(CTRL,13,'刻度');same(await spans(),[[16,17]],'单击一段是去掉它')
 await tap(CTRL,2,'刻度');same(await spans(),[[16,17]],'点在没选的地方什么都不变');await near(6)
 await pull(CTRL,[17,'刻度'],[19,'刻度']);same(await spans(),[[16,19]],'从一段的边上往外拖是接长');await pull(CTRL,[19,'刻度'],[18,'刻度']);same(await spans(),[[16,18]],'往里拖是减短')
 await pull(CTRL,[1,'刻度'],[17,'刻度']);same(await spans(),[[1,18]],'碰到一起的并成一段');await pull(CTRL,[18,'刻度'],[0,'刻度']);same(await spans(),[],'整段减掉就没有了')
 await goto(2);await key('i');await goto(3);await key('o');await goto(10);await key('Control+i');same(await spans(),[[2,3],[10,20]]);await goto(7);await key('Control+o');same((await spans()).length,3);await key('Alt+x')
 same(await picked(),before,'选时间段不影响选中的片段')
 passed('刻度上按住 Ctrl：拖是再加一段，从选好的里面拖是减掉，单击是去掉一段；Ctrl+I、Ctrl+O 从浮标另加一段；浮标和片段不变')

 // ---------- 拖到边缘跟着滚 ----------
 for(let i=0;i<5;i++)await key('Control+Equal')
 await key('Home');await wait(80);const seat=await p.locator('#rail').boundingBox(),lane=await p.locator('#lanes .lane.main').boundingBox(),y=lane.y+lane.height/2,left=()=>ev(()=>document.querySelector('#rail').scrollLeft)
 await p.mouse.click(seat.x+110,y);same(await picked(),main(0));assert.equal(await left(),0)
 await holding(SHIFT,async()=>{
  await p.mouse.move(seat.x+300,y);await p.mouse.down();await p.mouse.move(seat.x+seat.width-3,y,{steps:6});await p.waitForFunction(()=>document.querySelector('#rail').scrollLeft>700)
  const got=await picked();assert(got.length>=2&&got[0]==='V1@0','一路选过去 '+got);await p.mouse.up();same(await picked(),got)
 })
 await key('Shift+Z');await key('Escape');same(await picked(),[]);passed('按住 Shift 拖到边缘，时间线跟着滚，选中的一路加上')

 // ---------- 画面上 ----------
 await tap(NONE,5,'V1');await goto(13);const pic=await p.locator('#marks').boundingBox(),shot=keys=>holding(keys,()=>p.mouse.click(pic.x+pic.width*.08,pic.y+pic.height*.9))
 const until=async(want,why)=>{for(let i=0;i<40;i++){if(JSON.stringify(await picked())===JSON.stringify(want))return;await wait(50)}same(await picked(),want,why)}
 await shot(SHIFT);await until(main(4,12),'画面上按住 Shift，从高亮的那一段选到这一段');await shot(CTRL);await until(main(4,10),'画面上按住 Ctrl，已选就去掉');await shot(CTRL);await until(main(4,12))
 await goto(17);await shot(BOTH);await until(main(4,16));await shot(NONE);await until(main(16));await near(17)
 passed('画面上单击也一样：Shift 从高亮的那一段选到这一段，Ctrl 加减')

 await click('#home');await p.waitForSelector('#bring')
}
module.exports=run
if(require.main===module)require('./support.cjs').use(run)
