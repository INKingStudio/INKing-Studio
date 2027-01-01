// 拖分界线改各块的大小：跟手、到头为止、拖出窗口、Esc、双击、方向键，写着的字不丢光标，关掉再开还在，窗口变小再变大，放大看。
require('./support.cjs').use(async({p,snap,api,click,lately,path,assert,media,boot,stop})=>{
 const passed=msg=>console.log('PASS '+msg),same=require('util').isDeepStrictEqual,show=JSON.stringify
 const ev=(f,x)=>p.evaluate(f,x),key=k=>p.keyboard.press(k),wait=ms=>p.waitForTimeout(ms)
 const is=(what,got,want)=>{if(!same(got,want))assert.fail(`${what}　应为 ${show(want)}　实际 ${show(got)}`)}
 const near=(what,got,want,off=1)=>assert(Math.abs(got-want)<=off,`${what}　应为 ${want}　实际 ${got}`)
 const until=async(what,read,ok)=>{let got;for(let i=0;i<100;i++){got=await read();if(ok(got))return got;await wait(50)}assert.fail(what+'　实际 '+show(got))}

 // 每一块现在多大。upper 是上面三栏的高度。
 const BOX={left:['.left','width'],center:['.center','width'],right:['.right','width'],upper:['.center','height'],time:['.timeline','height'],say:['#cutText','height'],talk:['#cutTalk','height']}
 const sizes=()=>ev(B=>Object.fromEntries(Object.entries(B).flatMap(([k,[s,side]])=>{const e=document.querySelector(s);return e?[[k,Math.round(e.getBoundingClientRect()[side]*10)/10]]:[]})),BOX)
 // 两次量出来一样：now 里除了 moved 写明变成多少的，其他都和 was 一样。
 const only=(what,was,now,moved={})=>{for(const k in was)near(`${what}，${k}`,now[k],moved[k]??was[k])}
 const line=k=>`.split[data-split="${k}"]`,flat=k=>k==='time'||k==='say'
 const spot=async k=>{const b=await p.locator(line(k)).boundingBox();return [b.x+b.width/2,b.y+b.height/2]}
 const grab=async(k,d)=>{
  const [x,y]=await spot(k),to=n=>flat(k)?[x,y+n]:[x+n,y]
  await p.mouse.move(x,y);await p.mouse.down();await p.mouse.move(...to(d/2),{steps:3});await p.mouse.move(...to(d),{steps:3})
 }
 const pull=async(k,d)=>{await grab(k,d);await p.mouse.up()}
 const twice=async k=>p.mouse.dblclick(...await spot(k))
 const saved=async()=>api('state/prefs'),stored=(what,want)=>until(what+'应存下来',saved,x=>Object.entries(want).every(([k,v])=>v===null?x[k]===null:Math.abs(x[k]-v)<=1))
 // 有没有哪一行放不下。
 const spilled=list=>ev(list=>list.flatMap(s=>[...document.querySelectorAll(s)]).filter(e=>e.scrollWidth>e.clientWidth+1).map(e=>`${e.className} 宽出 ${e.scrollWidth-e.clientWidth}`),list)
 // 画面在这一块里放得下，画布和它一样大，比例没变。
 const framed=what=>until(what+'，画面应跟着变',()=>ev(()=>{const [s,a,b]=['.stage','.picture','#marks'].map(q=>document.querySelector(q).getBoundingClientRect());return {stage:[s.width,s.height],picture:[a.width,a.height],canvas:[b.width,b.height]}}),
  ({stage:[w,h],picture:[a,b],canvas:[c,d]})=>a<=w+1&&b<=h+1&&(w-a<2||h-b<2)&&Math.abs(a/b-16/9)<.02&&Math.abs(a-c)<1&&Math.abs(b-d)<1)

 const made=await api('timeline/create',{name:'拖分界线',width:640,height:360,fps:30}),id=made.id
 await api('timeline/edit',{id,title:'六段铺成主轨',ops:Array.from({length:6},(_,i)=>({op:'add_clip',path:path.join(media,i%2?'Close_V2.mp4':'PaperMoon_V1.mp4'),in:0,out:.5}))})
 for(let i=0;i<6;i++)await api('timeline/note',{id,step:1,t:i/2,text:'第 '+(i+1)+' 段慢一点',clips:['c'+(i+1)]})
 const ready=()=>p.waitForFunction(()=>{const v=document.querySelector('#film');return document.querySelector('#cutHead')?.textContent.includes('第 1 步')&&v.readyState>=2&&!v.seeking},null,{timeout:60000})
 const frame=()=>p.inputValue('#cutFrame').then(Number)
 await lately(id);await click('#cut');await ready()

 // ---------- 跟手 ----------
 const usual=await sizes()
 for(const [k,d,from] of [['left',60,'center'],['right',-70,'center'],['time',-90,'upper'],['say',-40,'talk']]){
  const was=await sizes(),[x,y]=await spot(k)
  await grab(k,d)
  const [u,w]=await spot(k);near(`${k} 这条线跟着鼠标`,flat(k)?w-y:u-x,d)
  is('拖着的时候这条线亮着',await p.$$eval('.split.on',x=>x.map(e=>e.dataset.split)),[k])
  await p.mouse.up()
  // 时间线变高，右栏跟着变矮，对话那一截也就少了。
  const now=await sizes(),by=Math.abs(d);only('拖 '+k,was,now,{[k]:was[k]+by,[from]:was[from]-by,...(k==='time'?{talk:was.talk-by}:{})})
  is('松手以后收回样子',await ev(()=>[document.querySelectorAll('.split.on').length,'sizing' in document.documentElement.dataset]),[0,false])
  await framed('拖 '+k)
 }
 const mine=await sizes();await stored('四条线',{'cut.left':mine.left,'cut.right':mine.right,'cut.time':mine.time,'cut.say':mine.say})
 await p.mouse.click(...await spot('left'));only('在线上单击，没拖',mine,await sizes())
 passed('四条分界线都跟着鼠标走，只有两边的两块变大变小，画面跟着变')

 // ---------- 到头为止，更远的那一块不动 ----------
 const reach=async(k,d,want)=>{const was=await sizes();await pull(k,d);const now=await sizes();for(const i in want)near(`${k} 拖 ${d}，${i}`,now[i],want[i]);for(const i of ['left','right','time'])if(i!==k)near(`${k} 拖 ${d}，${i} 不该动`,now[i],was[i])}
 const BARS=['.toolbar','.transport','.timeline>.row','#cutWrite .row','.room>.bar']
 await reach('left',-2000,{left:160});await reach('right',2000,{right:260});is('两边最窄时每一行都放得下',await spilled(BARS),[])
 await reach('left',2000,{center:460,right:260});await reach('right',-2000,{center:460,right:260});is('中间最窄时每一行都放得下',await spilled(BARS),[]);await framed('中间最窄');await snap('分界线-中间最窄')
 await reach('left',-2000,{left:160});await reach('right',-2000,{center:460,left:160});is('右边最宽时每一行都放得下',await spilled(BARS),[])
 await reach('time',-2000,{upper:280});await reach('say',-2000,{});near('输入框最高时对话还留着一截',(await sizes()).talk,92,3);assert(await ev(()=>{const r=document.querySelector('#cutSend').getBoundingClientRect(),b=document.querySelector('.right').getBoundingClientRect();return r.bottom<=b.bottom&&r.top>b.top}),'最矮时“发给 Agent”应露全')
 await reach('time',2000,{time:120});await pull('say',2000);near('输入框最矮是两行',(await sizes()).say,usual.say)
 passed('拖到头就停住，另一边不动，拖出窗口也不会坏，每一行都放得下')

 // ---------- 双击恢复默认 ----------
 for(const k of ['left','right','time','say'])await twice(k)
 only('都双击以后',usual,await sizes());await stored('恢复默认',{'cut.left':null,'cut.right':null,'cut.time':null,'cut.say':null})
 passed('双击恢复默认大小')

 // ---------- 写着意见、选着东西的时候拖 ----------
 await p.locator('#lanes .clip[data-clip="c2"]').click()
 const r=await p.locator('#ruler').boundingBox();await p.mouse.move(r.x+r.width*.5,r.y+12);await p.mouse.down();await p.mouse.move(r.x+r.width*.7,r.y+12,{steps:5});await p.mouse.up()
 const chosen=()=>p.$$eval('#cutPicked [data-chip]',x=>x.map(e=>e.dataset.chip)),had=await chosen();is('拖之前选着一段片段和一段时间',[...had].sort(),['clip','range']);const calm=await sizes()
 await grab('left',150);near('拖到一半',(await sizes()).left,usual.left+150);await key('Escape');only('按 Esc 回到拖之前',calm,await sizes());await p.mouse.move(700,300);await p.mouse.up();only('按过 Esc 再松手',calm,await sizes())
 is('按 Esc 以后选的还在',await chosen(),had);is('按 Esc 不会存',(await saved())['cut.left'],null)
 await click('#cutText');await p.keyboard.type('先写一半');await pull('left',80);await p.keyboard.type('，接着写');is('拖完接着打字',await p.inputValue('#cutText'),'先写一半，接着写');is('拖完选的还在',await chosen(),had)
 await click('#cutHead');const f=await frame(),was=await sizes();await pull('right',-30);await key('ArrowRight');await until('拖完按方向键还是逐帧',frame,x=>x===f+1);only('方向键不改大小',{...was,right:was.right+30,center:was.center-30},await sizes())
 passed('拖的时候光标不离开输入框，选好的都留着，Esc 回到拖之前')

 // ---------- 用 Tab 走到线上再按方向键 ----------
 const start=await sizes(),now=await frame();await p.focus(line('left'));await key('ArrowRight');await key('ArrowRight');only('按两次 →',start,await sizes(),{left:start.left+32,center:start.center-32})
 await p.focus(line('time'));await key('ArrowUp');only('按一次 ↑',{...start,left:start.left+32,center:start.center-32},await sizes(),{time:start.time+16,upper:start.upper-16,talk:start.talk-16});is('画面停在原来那一帧',await frame(),now)
 const told=await p.$eval(line('time'),e=>+e.getAttribute('aria-valuenow'));near('读屏软件听到的大小',told,(start.time+16)/(await ev(()=>document.querySelector('.room').getBoundingClientRect().height))*100)
 passed('用 Tab 走到分界线上，方向键能改大小')

 // ---------- 输入框：没拖过时跟着字长高，拖过以后不变 ----------
 for(const k of ['left','right','time'])await twice(k)
 const write=n=>p.fill('#cutText',Array.from({length:n},(_,i)=>'第 '+(i+1)+' 行').join('\n')),tall=async()=>(await sizes()).say
 const line9=await ev(()=>{const e=document.querySelector('#cutText');return parseFloat(getComputedStyle(e).lineHeight)*9+16})
 await write(5);const five=await tall();assert(five>usual.say+20,'写五行时输入框应长高　实际 '+five);await write(20);near('最多九行',await tall(),line9)
 await pull('say',60);const set=await tall();near('拖矮 60',set,line9-60);await write(1);near('只剩一行时不变',await tall(),set);await write(20);near('写二十行时不变',await tall(),set)
 await twice('say');near('双击后又跟着字变',await tall(),line9);await write(1);near('只剩一行',await tall(),usual.say);await p.fill('#cutText','');await click('#cutClear')
 passed('输入框没拖过时跟着写的字长高，拖过以后是拖成的高度')

 // ---------- 关掉再开 ----------
 await pull('left',70);await pull('right',-50);await pull('time',-60);await pull('say',-30)
 await click('#cutSnap');await click('#cutAxis');await key('Control+Alt+=')
 const state=()=>ev(()=>[...['#cutSnap','#cutAxis'].map(s=>document.querySelector(s).getAttribute('aria-pressed')),document.querySelector('#rail').style.getPropertyValue('--tall')])
 const kept=await sizes(),set2=await state();is('吸附关、预览轴开、轨道加高',set2,['false','true','1.2']);await until('都存下来',saved,x=>x['cut.tall']===1.2&&x['cut.axis']&&x['cut.snap']===false)
 const back=async what=>{await p.waitForSelector('#bring');await click('#cut');await p.waitForSelector('#cutProject');is(what+'，打开的是上次看的工程',await p.inputValue('#cutProject'),id);await ready();only(what,kept,await sizes());is(what+'，吸附、预览轴和轨道高度',await state(),set2)}
 // 再建一个工程，它改得更晚。没记住上次看的是哪个，点「剪辑」就会打开它。
 await api('timeline/create',{name:'后来建的',width:640,height:360,fps:30})
 await click('#home');await back('从首页回来');await click('#shelf');await click('[data-mode=style]');await key('Escape')
 // 服务重新启动会换端口，浏览器里存的东西都读不到，所以一起清掉。
 await ev(()=>localStorage.clear());await p.goto('about:blank');stop();await p.goto(boot());await back('关掉软件再打开')
 await click('#shelf');is('素材库还是按风格排',await p.getAttribute('[data-mode=style]','aria-pressed'),'true');await key('Escape')
 passed('大小、吸附、预览轴、轨道高度、上次看的工程和素材库的排法都记着，关掉软件再打开还在')

 // ---------- 窗口变小再变大 ----------
 await pull('left',150);await pull('right',-150);const big=await sizes()
 await p.setViewportSize({width:1000,height:670});const small=await sizes()
 assert(small.center>=459&&small.upper>=279,'窗口变小时中间仍要够大　实际 '+show(small));is('窗口变小后每一行都放得下',await spilled(['.toolbar','.transport','.timeline>.row','#cutWrite .row']),[]);await framed('窗口变小')
 await p.setViewportSize({width:1440,height:900});only('窗口变大又回来',big,await sizes())
 await p.setViewportSize({width:1000,height:670});await pull('right',40);const fixed=await sizes();near('在小窗口里拖右边，左边不动',fixed.left,small.left);near('右边收窄 40',fixed.right,small.right-40)
 await p.setViewportSize({width:1440,height:900});const grown=await sizes();near('拖过以后左右都是拖的时候看到的大小',grown.left,small.left);near('右边',grown.right,small.right-40)
 passed('窗口变小时先保证中间够大，变大又回来')

 // ---------- 放大看时分界线不在上面，步骤列表的滚动条抓得到 ----------
 const hits=([x,y])=>ev(([x,y])=>!!document.elementFromPoint(x,y)?.closest('.split'),[x,y]),where=await spot('left')
 assert(await hits(where),'平时能抓到');await key('f');assert(!await hits(where),'放大看时抓不到');await key('f');assert(await hits(where),'退出后又能抓到')
 assert(!await hits([where[0]-5,where[1]]),'步骤列表右边的滚动条不能被分界线盖住')
 passed('放大看时分界线让开，滚动条抓得到')

})
