// 剪辑页时间线的操作：滚轮、缩放、框选、多选、选时间段、预览轴、快捷键和右键菜单；首页和全站的右键。
require('./support.cjs').use(async({p,snap,api,click,lately,drag,fs,path,assert,media})=>{
 const passed=msg=>console.log('PASS '+msg)
 const practice=f=>path.join(media,f)
 const made=await api('timeline/create',{name:'时间线操作',width:1280,height:720,fps:30})
 const main=Array.from({length:10},(_,i)=>({op:'add_clip',path:practice(i%3===2?'Close_V2.mp4':'PaperMoon_V1.mp4'),in:0,out:2}))
 await api('timeline/edit',{id:made.id,title:'搭好',ops:[...main,{op:'add_track',kind:'video'},{op:'add_clip',path:practice('PaperMoon_V2.mp4'),track:'V2',at:4,duration:3,scale:.3},
  {op:'add_clip',path:practice('PaperMoon_V2.mp4'),track:'V2',at:12,duration:3,scale:.3},{op:'add_text',text:'片头',at:1,duration:2}]})
 await lately(made.id)
 await p.evaluate(()=>{window.copies=[];Object.defineProperty(navigator,'clipboard',{configurable:true,value:{writeText:async t=>{window.copies.push(t)},write:async x=>{window.copies.push(x[0].types.join())}}})})
 await click('#cut');await p.waitForFunction(()=>document.querySelector('#film')?.readyState>=2,null,{timeout:60000})
 const ev=f=>p.evaluate(f),key=k=>p.keyboard.press(k),wait=ms=>p.waitForTimeout(ms)
 const picked=()=>p.$$eval('#lanes .clip.sel',x=>x.map(e=>e.dataset.clip).sort())
 const time=()=>ev(()=>document.querySelector('#film').currentTime)
 const shape=()=>ev(()=>{const r=document.querySelector('#rail'),l=document.querySelector('#lanes');return {w:l.clientWidth,room:r.clientWidth-112,left:r.scrollLeft,top:r.scrollTop,ticks:[...document.querySelectorAll('.tick')].map(x=>x.textContent)}})
 const box=s=>p.locator(s).boundingBox()
 const still=()=>p.waitForFunction(()=>!document.querySelector('#film').seeking)
 const near=async(t,tol=.05)=>{await still();const x=await time();assert(Math.abs(x-t)<tol,`应停在 ${t}，实际 ${x}`)}
 const items=()=>p.$$eval('.menu button',x=>x.map(b=>b.querySelector('span').textContent))
 const choose=text=>p.locator('.menu button',{hasText:text}).first().click()
 const ids=await p.$$eval('#lanes .lane.main .clip',x=>x.map(e=>e.dataset.clip))
 assert.equal(ids.length,10)

 // 滚轮：Ctrl 以鼠标为中心缩放，Alt 左右滚，纯滚轮上下滚。
 let s=await shape();assert(Math.abs(s.w-s.room)<2,'一开始整条片子铺满');assert(s.ticks.length>=5&&s.ticks[0]==='00:00')
 const rail=await box('#rail'),px=rail.x+96+s.room*.5,py=rail.y+60
 await p.mouse.move(px,py);const under=()=>p.evaluate(x=>{const l=document.querySelector('#lanes').getBoundingClientRect();return (x-l.left)/l.width},px)
 const before=await under();await p.keyboard.down('Control');for(let i=0;i<4;i++)await p.mouse.wheel(0,-120);await p.keyboard.up('Control');await wait(80)
 s=await shape();assert(s.w>s.room*2,'Ctrl+滚轮放大');assert(Math.abs(await under()-before)<.01,'缩放时鼠标下的时间不动');assert.equal(await ev(()=>visualViewport.scale),1)
 assert(s.left>0);const left=s.left;await p.keyboard.down('Alt');await p.mouse.wheel(0,200);await p.keyboard.up('Alt');await wait(80);assert((await shape()).left>left+100,'Alt+滚轮左右滚')
 const name=await box('#lanes .lane.main .trackname');assert(Math.abs(name.x-rail.x)<2,'横着滚时轨道名留在左边')
 await key('Control+Alt+Equal');await key('Control+Alt+Equal');await key('Control+Alt+Equal');await key('Control+Alt+Equal');await wait(60)
 await p.mouse.wheel(0,60);await wait(80);assert((await shape()).top>0,'轨道加高后滚轮上下滚');const ruler=await box('#ruler');assert(Math.abs(ruler.y-rail.y)<2,'竖着滚时刻度留在上边')
 await snap('15-时间线放大')
 for(let i=0;i<8;i++)await key('Control+Alt+Minus')
 for(let i=0;i<16;i++)await key('Control+Equal');await wait(60);s=await shape();assert(s.ticks.some(t=>/\.\d{3}$/.test(t)),'放到最大能看到帧的刻度 '+s.ticks)
 await key('Shift+Z');await wait(60);s=await shape();assert(Math.abs(s.w-s.room)<2)
 await p.locator('#cutScale').fill('50');await wait(60);assert((await shape()).w>s.w*2);await click('#cutFit');await wait(60)
 passed('滚轮上下滚轨道，Alt 左右滚，Ctrl 缩放时鼠标下的时间不动；刻度跟着换，轨道名和刻度钉在边上；键盘、滑杆和「适应」也能缩放')

 // 两条滚动条固定占 12 像素：怎么缩放、加高轨道，轨道区的宽高都不变，也就不会触发重排。屏幕缩放 125% 时宽度带小数，一起扫一遍。
 const cdp=await p.context().newCDPSession(p)
 for(const deviceScaleFactor of [1,1.25]){
  await cdp.send('Emulation.setDeviceMetricsOverride',{width:1439,height:897,deviceScaleFactor,mobile:false});await wait(120)
  const {sizes,resized,slack,scrolls}=await ev(async()=>{
   const r=document.querySelector('#rail'),s=document.querySelector('#cutScale'),sizes=new Set(),next=()=>new Promise(requestAnimationFrame)
   let resized=-1,slack=0;const o=new ResizeObserver(()=>resized++);o.observe(r);await next();await next()
   for(const tall of [.8,1.2,1.6,2,2.4])for(const v of [0,.1,.2,.4,.7,1,1.5,2,3,5,20,60,100,0]){
    r.style.setProperty('--tall',tall);s.oninput({target:{value:v}});await next()
    sizes.add([r.offsetWidth-r.clientWidth,r.offsetHeight-r.clientHeight,r.clientWidth,r.clientHeight].join())
    if(!v)slack=Math.max(slack,r.scrollWidth-r.clientWidth)
   }
   const scrolls=r.scrollHeight>r.clientHeight;r.style.setProperty('--tall',1);await next();o.disconnect()
   return {sizes:[...sizes],resized,slack,scrolls}
  })
  assert.equal(sizes.length,1,'轨道区大小变过 '+sizes.join(' / '));assert.match(sizes[0],/^12,12,/);assert.equal(resized,0,'触发了重排');assert.equal(slack,0,'铺满时不该能横着滚');assert(scrolls,'轨道加高后应能竖着滚')
 }
 await cdp.detach();await p.setViewportSize({width:1440,height:901});await p.setViewportSize({width:1440,height:900});await wait(80)
 passed('两条滚动条一直占着同样的位置，缩放和加高轨道时轨道区的大小不变')

 // 播放时视野跟着浮标翻页。
 for(let i=0;i<6;i++)await key('Control+Equal')
 await key('Home');await near(0);await p.waitForTimeout(60);const home=await shape();assert.equal(home.left,0)
 await key('End');await still();await wait(60);assert((await shape()).left>home.w/2,'跳到结尾时视野跟过去')
 await ev(()=>{window.flips=0;document.querySelector('#rail').addEventListener('scroll',()=>window.flips++)})
 await key('j');await key('j');await wait(1300);await key('k');await still();const flips=await ev(()=>window.flips);assert(flips>=1&&flips<=3,'往回放时一屏翻一次，实际翻了 '+flips)
 await key('Shift+Z');await wait(60)

 // 框选：在轨道上拖出框，碰到的都选中；Ctrl 加选；空白处单击取消。浮标和时间段不受框选影响。
 const at=(t,lane,dy=.5)=>ev(`(()=>{const l=document.querySelector('#lanes').getBoundingClientRect(),r=document.querySelector('#lanes [data-track="${lane}"]').getBoundingClientRect();return [l.left+l.width*${t}/20,r.top+r.height*${dy}]})()`)
 const sweep=async(a,b)=>{await p.mouse.move(...a);await p.mouse.down();await p.mouse.move(...b,{steps:8})}
 await key('Home');await near(0)
 await sweep(await at(8.5,'V2'),await at(3.5,'V1'));assert(await p.isVisible('#marquee'));await snap('15-框选');await p.mouse.up()
 let got=await picked();assert(got.includes(ids[2])&&got.includes(ids[3])&&got.includes(ids[4])&&got.includes(ids[1]),'主轨碰到的片段');assert.equal(got.length,5,'加上 V2 的一段 '+got)
 assert.equal(await p.isVisible('#marquee'),false);await near(0);assert.equal(await p.locator('#cutPicked [data-chip="clip"]').count(),5)
 // 选了几段时，调参数对高亮的那一段生效，各段记各段的。点名字换高亮。
 const place='#cutParams input[type=number][data-k="x"]',light=async n=>{await click(`#cutPicked [data-id="${n}"] .go`);await p.waitForSelector(`#cutPicked .chip.on[data-id="${n}"]`)},tuned=()=>p.$$eval('#cutPicked [data-chip="clip"]',x=>x.filter(e=>e.innerText.includes('已调')).map(e=>e.dataset.id))
 await light(ids[2]);await click('#cutAdjust summary');assert.match(await p.innerText('#cutAdjust summary'),/调参数\s*Close_V2\.mp4/);await p.fill(place,'0.2');assert.deepEqual(await tuned(),[ids[2]])
 await light(ids[3]);assert.equal(await p.inputValue(place),'0','换一段看到的是它自己的参数');await light(ids[2]);assert.equal(await p.inputValue(place),'0.2','换高亮不丢调过的参数')
 await click('#cutReset');assert.deepEqual(await tuned(),[]);await click('#cutAdjust summary');assert.equal((await picked()).length,5);await key('Home');await near(0)
 await p.keyboard.down('Control');await p.mouse.click(...await at(15,'V1'));await p.keyboard.up('Control');assert.equal((await picked()).length,6);await near(0)
 await p.keyboard.down('Control');await p.mouse.click(...await at(15,'V1'));await p.keyboard.up('Control');assert.equal((await picked()).length,5)
 await p.mouse.click(...await at(10,'V2'));await near(10);assert.deepEqual(await picked(),[])
 await p.mouse.click(...await at(5,'V1'));await near(5);assert.deepEqual(await picked(),[ids[2]])
 await key('Control+a');assert.equal((await picked()).length,13);await key('Escape');assert.deepEqual(await picked(),[])
 await p.mouse.click(...await at(10.5,'V2'));await key('BracketLeft');assert((await picked()).includes(ids[0])&&!(await picked()).includes(ids[8]));await key('BracketRight');assert((await picked()).includes(ids[9])&&!(await picked()).includes(ids[0]))
 passed('在轨道上拖是框选，碰到的片段都选中，浮标不动；Ctrl 单击加减，空白处单击取消，Ctrl+A 全选，[ 和 ] 选两边；选了几段时调参数对高亮的那一段生效')

 // 选时间段：刻度上拖会贴住剪接点，Shift+X 用选中的片段定，I / O 从浮标定。
 const hint=()=>p.$$eval('#cutPicked [data-chip="range"] .go',x=>x.map(e=>e.innerText.trim()).join('、')),r=await box('#ruler'),X=t=>r.x+r.width*t/20
 await p.mouse.move(X(4.05),r.y+12);await p.mouse.down();await p.mouse.move(X(7.95),r.y+12,{steps:8});await p.mouse.up();assert.match(await hint(),/00:04\.000～00:08\.000/)
 await key('n');await p.mouse.move(X(4.05),r.y+12);await p.mouse.down();await p.mouse.move(X(7.95),r.y+12,{steps:8});await p.mouse.up();assert.doesNotMatch(await hint(),/00:04\.000～/);await key('n')
 await key('Alt+x');assert.equal(await p.isVisible('#timeSelection'),false)
 await p.mouse.click(...await at(5,'V1'));await key('Shift+x');assert.match(await hint(),/00:04\.000～00:06\.000/)
 await key('Escape');assert.equal(await p.isVisible('#timeSelection'),false);assert.equal((await picked()).length,1,'Esc 先取消时间段，选中的还在')
 await p.mouse.click(...await at(3,'V2'));await key('i');await p.mouse.move(X(3),r.y+8)
 await key('ArrowDown');await near(4);await key('ArrowDown');await near(6);await key('ArrowUp');await near(4);await key('o');assert.match(await hint(),/00:03\.000～00:04\.0/)
 await key('Alt+x')
 passed('选时间段会贴住剪接点，N 关掉吸附；Shift+X、I、O、Alt+X 和上下键跳剪接点都管用')

 // J/K/L 和预览轴。
 await key('l');await wait(500);assert(await ev(()=>!document.querySelector('#film').paused));await key('l');assert.equal(await ev(()=>document.querySelector('#film').playbackRate),2);assert.match(await p.innerText('#flag'),/2×/)
 await key('k');assert(await ev(()=>document.querySelector('#film').paused&&document.querySelector('#film').playbackRate===1));assert.equal(await p.innerText('#flag'),'')
 await p.mouse.click(...await at(10,'V2'));await near(10);await key('j');await wait(700);await key('k');await still();const back=await time();assert(back<9.8&&back>8.5,'J 往回放 '+back)
 await p.mouse.click(...await at(10,'V2'));await near(10);await key('s');await p.mouse.move(X(15),r.y+80,{steps:4});await near(15,.1);assert.match(await p.innerText('#cutTime'),/00:10\.0/);assert(await p.isVisible('#peek'));assert.match(await p.innerText('#flag'),/预览 00:1[45]/)
 await p.mouse.move(X(15),r.y-200);await near(10);assert.equal(await p.isVisible('#peek'),false);await key('s')
 passed('J 往回放、K 停、L 往前放并加速；预览轴划过时看那一刻，移开回到浮标')
 // 预览轴开着点刻度：划过去先跳一次，按下时回浮标，松开再跳到点的地方。以前 Chrome 会卡在跳转里，浮标不动，空格也放不了。
 // 卡住两秒后有兜底，这里只等 1.5 秒，测的是不卡。
 await key('s')
 const landed=async t=>{
  const ok=await p.waitForFunction(()=>{const v=document.querySelector('#film');return !v.seeking&&v.readyState>=2},null,{timeout:1500}).then(()=>true,()=>false)
  assert(ok,`点刻度 ${t} 后卡在跳转里`)
  const [x,left]=await ev(()=>[document.querySelector('#film').currentTime,parseFloat(document.querySelector('#playhead').style.left)])
  assert(Math.abs(x-t)<.1&&Math.abs(left-t/20*100)<.6,`点刻度 ${t}，播放器在 ${x}，浮标在 ${left}%`)
 }
 for(const t of [3.6,12.5,6.2,17.3]){await p.mouse.click(X(t),r.y+r.height/2);await landed(t)}
 await key(' ');await wait(400);assert(await ev(()=>{const v=document.querySelector('#film');return !v.paused&&v.currentTime>17.4}),'点完刻度按空格能接着放');await key(' ');await still();await key('s')
 await p.mouse.click(X(10),r.y+r.height/2);await near(10)
 passed('预览轴开着连点刻度，每次都跳得过去，浮标跟着走，空格接着放')

 // 右键：片段、空白处、画面、步骤各有自己的菜单，都不出浏览器的菜单。
 await ev(()=>{window.native=0;addEventListener('contextmenu',e=>{if(!e.defaultPrevented)window.native++})})
 await p.mouse.click(...await at(5,'V1'),{button:'right'});await p.waitForSelector('.menu');got=await items();assert(got.includes('写意见')&&got.includes('请 Agent 删掉')&&got.includes('请 Agent 换素材')&&got.includes('在文件夹中显示素材'),got.join());assert.deepEqual(await picked(),[ids[2]]);await near(10);await snap('15-片段右键')
 await choose('请 Agent 删掉');assert.match(await p.inputValue('#cutText'),/把这一段删掉/);assert.equal(await p.locator('.menu').count(),0);assert(await ev(()=>document.activeElement.id==='cutText'))
 const sent=n=>p.waitForFunction(n=>document.querySelectorAll('#cutTalk .note').length===n,n)
 await p.keyboard.press('Control+Enter');await sent(1)
 let note=(await api('timeline/notes?id='+made.id)).notes[0];assert.deepEqual(note.clips,[ids[2]]);assert.equal(note.text,'把这一段删掉')
 await sweep(await at(8.5,'V2'),await at(3.5,'V1'));await p.mouse.up();await p.mouse.click(...await at(7,'V1'),{button:'right'});await p.waitForSelector('.menu');assert.match(await p.innerText('.menu small'),/选中了 5 段/);await key('Escape');assert.equal((await picked()).length,5,'Esc 只关菜单')
 await key('Delete');assert.match(await p.inputValue('#cutText'),/选中的 5 段删掉/);await p.keyboard.press('Control+Enter');await sent(2)
 note=(await api('timeline/notes?id='+made.id)).notes[1];assert.equal(note.clips.length,5)
 await p.mouse.click(...await at(5,'V1'));await key('Control+b');assert.match(await p.inputValue('#cutText'),/在 00:05\.0\d\d 这里切开这一段/);await p.fill('#cutText','');await click('#cutTime')
 await key('Control+c');assert.match((await ev(()=>window.copies)).at(-1),/^c3.*Close_V2\.mp4/)
 await p.mouse.click(...await at(10,'V2'),{button:'right'});got=await items();assert(got.includes('时间段从这里开始')&&got.includes('预览轴'),got.join());await key('ArrowDown');await key('Enter');assert(await p.isVisible('#timeSelection'));assert.match(await hint(),/^00:10\.0/);await key('Escape')
 const m=await box('#marks');await p.mouse.click(m.x+m.width*.5,m.y+m.height*.5,{button:'right'});await p.waitForSelector('.menu');got=await items();assert(got.includes('复制这一帧的画面')&&got.includes('写意见'),got.join());assert.equal(await p.innerText('.menu small'),'这里的片段');await snap('15-画面右键');await choose('复制这一帧的画面');await p.waitForFunction(()=>window.copies.at(-1)==='image/png')
 await p.locator('[data-step="0"]').click({button:'right'});got=await items();assert(got.includes('看这一步')&&got.includes('回到这一步'));await key('Escape')
 await p.locator('#cutText').click({button:'right'});got=await items();assert.deepEqual(got,['剪切','复制','粘贴','全选'])
 // 剪贴板由本机服务读。这里没给浏览器的 readText，它要人先允许，用了就会出错。
 let held='粘贴的字';await p.route('**/api/clipboard',r=>r.fulfill({json:{text:held}}))
 await choose('粘贴');await p.waitForFunction(()=>document.querySelector('#cutText').value==='粘贴的字')
 held='';await p.locator('#cutText').click({button:'right'});await choose('粘贴');await p.waitForFunction(()=>document.querySelector('#toast').textContent==='剪贴板里没有文字');assert.equal(await p.inputValue('#cutText'),'粘贴的字');await p.fill('#cutText','')
 await p.locator('#cutState').click({button:'right'});assert.equal(await p.locator('.menu').count(),0);assert.equal(await ev(()=>window.native),0,'没有一处弹出浏览器菜单')
 await key('F1');await p.waitForSelector('dialog[open] .keys');got=await p.$$eval('dialog[open] .keys p',x=>x.map(e=>e.querySelector('kbd').textContent+'　'+e.querySelector('span').textContent));for(const row of ['在画面上单击　选中片段','在画面上拖　画框','Ctrl+I / O　从这里、到这里再加一段时间','Ctrl+Z　撤销'])assert(got.includes(row),'快捷键表里缺少：'+row);await snap('15-快捷键');await click('dialog[open] .close')
 passed('右键菜单按点中的东西给出做法；删除、切开这些键会替人写好意见，多选的片段一起发给 Agent')

 // 时间段也能加选：按住 Ctrl 拖是再加一段，碰在一起的并成一段；按住单击其中一段是去掉它；不按就重新选。按住 Shift 的在 select.cjs。
 const spans=(total=20)=>p.$$eval('#timeSelection i',(x,total)=>x.map(e=>{const a=parseFloat(e.style.left),w=+e.style.width.match(/([\d.]+)%/)[1];return [a,a+w].map(v=>Math.round(v*total/10)/10)}),total)
 const holding=async(mod,act)=>{if(mod)await p.keyboard.down(mod);await act();if(mod)await p.keyboard.up(mod)}
 const pull=(a,b,mod)=>holding(mod,async()=>{await p.mouse.move(X(a),r.y+12);await p.mouse.down();await p.mouse.move(X(b),r.y+12,{steps:8});await p.mouse.up()})
 const goto=async t=>{await p.fill('#cutFrame',''+Math.round(t*30));await p.press('#cutFrame','Enter');await near(t)}
 await pull(4.05,5.95);assert.deepEqual(await spans(),[[4,6]]);await goto(1)
 await pull(8.05,9.95,'Control');await pull(14.05,15.95,'Control');assert.deepEqual(await spans(),[[4,6],[8,10],[14,16]]);assert.equal(await hint(),'00:04.000～00:06.000、00:08.000～00:10.000、00:14.000～00:16.000');await near(1)
 assert.equal(await p.locator('#ruler .spans i').count(),3,'刻度上也标出来');await snap('15-选几段时间')
 // 选了几段、窗口变窄，时间线这一行也不换行、不把按钮挤出去。
 const thin=async()=>{await p.setViewportSize({width:1024,height:700});await wait(80);const x=await ev(()=>{const r=document.querySelector('.timeline>.row');return [r.offsetHeight,r.scrollWidth-r.clientWidth]});await p.setViewportSize({width:1440,height:900});await wait(80);assert(x[0]<46&&x[1]<=1,'窄窗口时间线这一行 '+x)}
 await thin()
 await pull(10.05,11.95,'Control');assert.deepEqual(await spans(),[[4,6],[8,12],[14,16]],'碰在一起的并成一段')
 await holding('Control',()=>p.mouse.click(X(5),r.y+12));assert.deepEqual(await spans(),[[8,12],[14,16]],'单击其中一段是去掉它');await near(1)
 await holding('Control',()=>p.mouse.click(X(2),r.y+12));await near(1);assert.equal((await spans()).length,2,'点在外面什么都不变')
 got=await picked();await holding('Control',async()=>p.mouse.click(...await at(17,'V1')));assert.equal((await picked()).length,got.length+1);await holding('Control',async()=>p.mouse.click(...await at(17,'V2')));assert.equal((await picked()).length,got.length+1);assert.equal((await spans()).length,2,'加选片段不影响时间段')
 await holding('Control',async()=>{await sweep(await at(3.5,'V2'),await at(1.5,'V1'));await p.mouse.up()});assert.equal((await spans()).length,2)
 // 按住时浮标不挡着：从浮标那里开始拖也是加一段。不按时拖的是浮标，时间段都还在。
 await goto(2);await pull(2,3.95,'Control');assert.deepEqual(await spans(),[[2,4],[8,12],[14,16]]);await near(2)
 await pull(2,6.5);await near(6.5);assert.equal((await spans()).length,3);assert.equal(await hint(),'00:02.000～00:04.000、00:08.000～00:12.000、00:14.000～00:16.000')
 await p.mouse.click(X(9),r.y+12);await near(9);assert.deepEqual(await spans(),[],'不按时单击一下全部取消')
 await pull(4.05,5.95);await pull(8.05,9.95,'Control');await pull(12.05,13.95);assert.deepEqual(await spans(),[[12,14]],'不按时拖是重新选')
 // 选中的几段片段不挨着时，定成几段时间。
 await p.mouse.click(...await at(1,'V1'));await holding('Control',async()=>{await p.mouse.click(...await at(3,'V1'));await p.mouse.click(...await at(9,'V1'))});await key('Shift+x');assert.deepEqual(await spans(),[[0,4],[8,10]]);await key('Escape');await key('Escape')
 // 键盘：Ctrl+I、Ctrl+O 另加一段，I 和 O 只改离浮标最近的那一段。
 await goto(2);await key('i');await goto(3);await key('o');await goto(10);await key('Control+i');assert.deepEqual(await spans(),[[2,3],[10,20]]);await goto(12);await key('o');await goto(7);await key('Control+o');await goto(5);await key('i');assert.deepEqual(await spans(),[[2,3],[5,7],[10,12]])
 await p.mouse.click(X(6),r.y+12,{button:'right'});got=await items();assert(got.includes('给这 3 段时间写意见')&&got.includes('选中这 3 段时间里的片段')&&got.includes('取消全部时间段')&&!got.includes('从这里再加一段时间'),got.join());await choose('只去掉这一段时间');await wait(30);assert.deepEqual(await spans(),[[2,3],[10,12]])
 await p.mouse.click(X(16),r.y+12,{button:'right'});assert(!(await items()).includes('只去掉这一段时间'));assert.equal(await p.locator('.menu button',{hasText:'从这里再加一段时间'}).locator('kbd').innerText(),'Ctrl+I');await choose('从这里再加一段时间');await wait(30);assert.deepEqual(await spans(),[[2,3],[10,12],[16,20]])
 await p.mouse.click(X(16.5),r.y+12,{button:'right'});await choose('选中这 3 段时间里的片段');await wait(30);got=await picked();assert(got.includes(ids[1])&&got.includes(ids[5])&&got.includes(ids[9])&&!got.includes(ids[3])&&!got.includes(ids[7]),got.join());await key('Alt+x');await key('Escape')
 passed('时间段和框选一样能加选：按住 Ctrl 拖是再加一段，单击其中一段是去掉它；I、O 改离浮标最近的一段，Ctrl+I、Ctrl+O 另加一段')

 // 拖到边缘时时间线跟着滚：加选时间段、拖浮标和框选一样快，屏幕刷新率高也不会变快。按着没拖动不会滚。
 for(let i=0;i<5;i++)await key('Control+Equal')
 const seat=await box('#rail'),lane=await box('#lanes .lane.main'),laneY=lane.y+lane.height/2,rulerY=seat.y+12,inner=seat.x+seat.width-12,mid=(seat.x+96+inner)/2
 const scrolled=()=>ev(()=>document.querySelector('#rail').scrollLeft),timeUnder=x=>p.evaluate(x=>{const l=document.querySelector('#lanes').getBoundingClientRect();return (x-l.left)/l.width*20},x),start=async()=>{await key('Home');await wait(60);assert.equal(await scrolled(),0)}
 const pace=()=>ev(async()=>{const r=document.querySelector('#rail'),a=r.scrollLeft,t=performance.now();await new Promise(f=>setTimeout(f,350));return (r.scrollLeft-a)/(performance.now()-t)*1000})
 // 从中间拖到右边缘停一会儿，量出滚动速度，再拖回中间松手；返回松手处的时间。
 const push=async(y,what,mod)=>{let t;await holding(mod,async()=>{await p.mouse.move(mid,y);await p.mouse.down();await p.mouse.move(inner+11,y,{steps:8});const v=await pace();assert(v>150&&v<700,`${what}拖到边缘，每秒应滚 540 像素左右，画面卡时会慢一些，实际 ${Math.round(v)}`);await p.mouse.move(mid,y,{steps:4});t=await timeUnder(mid);await p.mouse.up()});return t}
 await start();const spot=await timeUnder(inner-4);await p.mouse.move(inner-4,laneY);await p.mouse.down();await wait(160);assert.equal(await scrolled(),0,'按着没拖动时不滚');await p.mouse.up();await near(spot);assert.equal(await scrolled(),0,'点在看得见的地方，视野不动');assert.equal(await p.locator('#marquee').count(),0)
 await key('n');await start();const early=[await timeUnder(seat.x+140),await timeUnder(seat.x+200)],begin=await timeUnder(mid)
 await p.mouse.move(seat.x+140,rulerY);await p.mouse.down();await p.mouse.move(seat.x+200,rulerY,{steps:5});await p.mouse.up()
 const end=await push(rulerY,'加选时间段','Control');got=await spans();assert(end>begin+.1,'松手处应比按下处晚 '+[begin,end]);assert(got.length===2&&[...early,begin,end].every((t,i)=>Math.abs(got.flat()[i]-t)<.11),'原来那段还在，新的一段从按下的地方到松手的地方 '+got.join(' / ')+'；'+[...early,begin,end])
 await p.mouse.move(mid,rulerY);await p.mouse.down();await p.mouse.move(seat.x+4,rulerY,{steps:8});await p.waitForFunction(()=>document.querySelector('#rail').scrollLeft===0);await wait(60);await p.mouse.up();assert.equal((await spans())[0][0],0,'往左拖到头就停在开头')
 await p.mouse.click(mid,rulerY);await still();await near(await push(rulerY,'拖浮标'))
 await start();await key('Escape');await ev(()=>{window.normal=[requestAnimationFrame,cancelAnimationFrame];window.requestAnimationFrame=f=>setTimeout(()=>f(performance.now()),4);window.cancelAnimationFrame=clearTimeout})
 await push(laneY,'刷新率高的屏幕上框选');await ev(()=>{[window.requestAnimationFrame,window.cancelAnimationFrame]=window.normal});assert((await picked()).length>=1);assert.equal(await p.locator('#marquee').count(),0)
 await key('n');await key('Escape');await key('Shift+Z');await wait(60)
 await sweep(await at(5,'V2'),await at(5,'V1'));await p.mouse.up();got=await picked();assert(got.length===2&&got.includes(ids[2]),'竖着拖也是框选 '+got);await key('Escape');await goto(5)
 passed('拖到边缘时时间线跟着滚，加选时间段、拖浮标和框选一样快，和屏幕刷新率无关；按着没拖动不会滚，竖着拖也能框选')

 // 循环播放依次放选中的几段，中间跳过；最后一段到片尾也接得上。
 const looped=async(ranges,ms)=>{const seen=await p.evaluate(async([ranges,ms])=>{const v=document.querySelector('#film'),seen=[],end=performance.now()+ms;while(performance.now()<end){await new Promise(requestAnimationFrame);const t=v.currentTime,i=ranges.findIndex(([a,b])=>t>=a-.05&&t<=b+.05);if(i!==seen.at(-1))seen.push(i)}return seen},[ranges,ms]);return seen}
 await key('n');await pull(4.2,4.6);await pull(10.2,10.6,'Control');await pull(19.6,20,'Control');await key('n');const parts=await spans();assert.equal(parts.length,3)
 await key('Shift+l');await wait(120);const seen=await looped(parts,3200);assert.deepEqual(seen.slice(0,4),[1,2,0,1],'从浮标后面最近的一段放起，只放选中的几段，放完一轮回到第一段 '+seen);assert(!seen.includes(-1),String(seen));await key('Shift+l');await key('k')
 passed('循环播放从浮标后面最近的一段放起，依次放选中的几段时间，放完最后一段回到第一段')

 // 发给 Agent：几段时间都写进去，意见轨上每一段都标出来，点出处全部选回来。
 await p.fill('#cutText','这几段都慢一点');await p.press('#cutText','Control+Enter');await sent(3);assert.deepEqual(await spans(),[])
 note=(await api('timeline/notes?id='+made.id)).notes[2];assert.equal(note.ranges.length,3);assert.equal(note.end,undefined);assert.equal(note.t,note.ranges[0][0]);assert.deepEqual(note.ranges.map(x=>x.map(v=>Math.round(v*10)/10)),parts)
 assert.equal(await p.locator(`#lanes [data-note="${note.id}"]`).count(),3);const origin=`#cutTalk [data-jump="${note.id}"]`;assert.match(await p.innerText(origin),/00:04\.\d+～00:04\.\d+[、\s]+00:10\.\d+～00:10\.\d+[、\s]+00:19\.\d+～00:20\.000/)
 await click(origin);await wait(200);assert.deepEqual(await spans(),parts);await key('Alt+x')
 passed('几段时间一起发给 Agent，意见轨上逐段标出，点出处全部选回来')

 // 首页。
 await click('#home');await p.waitForSelector('[data-edit]');await p.locator('[data-edit]').first().click({button:'right'});got=await items();assert(got.includes('看剪辑')&&got.includes('打开工程文件夹'),got.join());await key('Escape')
 // 只有在不打开资源管理器的测试模式下才会返回位置。
 assert(fs.statSync((await api('reveal',{id:made.id})).path).isDirectory())
 assert.equal(await ev(()=>window.native),0,'首页也没有弹出浏览器菜单')
 passed('首页工程也有自己的右键菜单')
 await require('./select.cjs')({p,snap,api,click,lately,path,assert,media})
})
