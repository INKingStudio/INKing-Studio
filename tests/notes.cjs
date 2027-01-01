// 剪辑页写意见：在画面上选片段、画框和箭头，已选列表，撤销，调参数，什么能发；跟着最新一步走；和 Agent 的对话；看旧步骤再回来；刷新；没发出去的留着；旧意见；三种窗口大小。
require('./support.cjs').use(async({p,snap,api,click,drag,fs,path,assert,media,profile})=>{
 const passed=msg=>console.log('PASS '+msg),same=require('util').isDeepStrictEqual,show=x=>x instanceof RegExp?String(x):JSON.stringify(x)
 const ev=(f,x)=>p.evaluate(f,x),key=k=>p.keyboard.press(k),wait=ms=>p.waitForTimeout(ms)
 const yes=(what,x)=>assert(x,what),is=(what,got,want)=>{if(!same(got,want))assert.fail(`${what}　应为 ${show(want)}　实际 ${show(got)}`)}
 // 一直读到想要的为止，等不到就写明应为什么、实际是什么。want 可以是值、正则或判断函数。
 const until=async(what,read,want,limit=5200)=>{
  for(const end=Date.now()+limit;;await wait(50)){
   const got=await read()
   if(typeof want==='function'?want(got):want instanceof RegExp?want.test(got):same(got,want))return got
   if(Date.now()>end)assert.fail(what+(typeof want==='function'?'':'　应为 '+show(want))+'　实际 '+show(got))
  }
 }
 const box=s=>p.locator(s).first().boundingBox(),seen=s=>p.locator(s).first().isVisible(),count=s=>p.locator(s).count()
 const text=s=>ev(s=>(document.querySelector(s)?.innerText||'').replace(/\s+/g,' ').trim(),s)
 const shows=async(when,want)=>{for(const [s,on] of Object.entries(want))await until(`${when}，${s} 看得见`,()=>seen(s),on)}
 const toast=()=>ev(()=>{const e=document.querySelector('#toast');return e.hidden?'':e.textContent}),hush=()=>ev(()=>{const e=document.querySelector('#toast');e.hidden=true;e.textContent=''})

 // 12 秒。主轨 12 段各 1 秒，每三段里有一段用另一个素材，c12 缩小一半，四角没有画面；上面叠 4 段画中画，再上面 4 句字幕。
 const made=await api('timeline/create',{name:'写意见和收回复',width:1280,height:720,fps:30}),id=made.id,practice=f=>path.join(media,f)
 await api('timeline/edit',{id,title:'主轨十二段，叠四段画中画和四句字幕',ops:[
  ...Array.from({length:12},(_,i)=>({op:'add_clip',path:practice(i%3===2?'Close_V2.mp4':'PaperMoon_V1.mp4'),in:0,out:1,...(i===11?{scale:.5}:{})})),{op:'add_track',kind:'video'},
  ...[[1,1.5],[4,1],[6.5,1],[9,1]].map(([at,duration])=>({op:'add_clip',path:practice('PaperMoon_V2.mp4'),track:'V2',at,duration,scale:.3,x:.3,y:-.3})),
  ...[['片头',.5,1.5],['第二句写得长一些，放进不要动里只留前面十九个字',3,1],['第三句',6,1],['片尾',10,1.5]].map(([text,at,duration])=>({op:'add_text',text,at,duration}))]})
 const asAgent=async(route,data)=>{const r=JSON.parse(fs.readFileSync(path.join(profile,'running.json'),'utf8')),a=await fetch('http://127.0.0.1:'+r.port+'/api/timeline/'+route,{method:'POST',headers:{'Content-Type':'application/json','X-Studio':'INK','X-Local':r.secret},body:JSON.stringify(data)}),o=await a.json();assert(a.ok,route+' '+o.error);return o}
 const notes=async()=>(await api('timeline/notes?id='+id)).notes

 // 画面停在哪一秒，还在加载时是 null。
 const film=()=>ev(()=>{const v=document.querySelector('#film');return v.readyState>=2&&!v.seeking?Math.round(v.currentTime*1000)/1000:null})
 const near=t=>until(`画面应停在 ${t} 秒`,film,x=>x!=null&&Math.abs(x-t)<.05),tenth=x=>Math.round(x*10)/10
 const goto=async t=>{await p.fill('#cutFrame',''+Math.round(t*30));await p.press('#cutFrame','Enter');await near(t)}
 const watching=()=>ev(()=>+document.querySelector('#cutHead')?.textContent.match(/第 (\d+) 步/)?.[1]),follows=async n=>{await until('正在看第几步',watching,n,60000);await until('画面应加载好',film,x=>x!=null,60000)}

 // 时间线：点片段中间，在刻度上拖出时间段。
 const at=(t,lane)=>ev(([t,lane])=>{const l=document.querySelector('#lanes').getBoundingClientRect(),r=document.querySelector(`#lanes [data-track="${lane}"]`).getBoundingClientRect();return [l.left+l.width*t/12,r.top+r.height/2]},[t,lane])
 const holding=async(mod,act)=>{if(mod)await p.keyboard.down(mod);await act();if(mod)await p.keyboard.up(mod)}
 const hit=async(n,mod,button='left')=>{const b=await box(`#lanes .clip[data-clip="${n}"]`);await holding(mod,()=>p.mouse.click(b.x+b.width/2,b.y+b.height/2,{button}))}
 const sweep=async(a,b)=>{await p.mouse.move(...a);await p.mouse.down();await p.mouse.move(...b,{steps:8});await p.mouse.up()}
 const pull=async(a,b)=>{const r=await box('#ruler'),x=t=>r.x+r.width*t/12;await sweep([x(a),r.y+12],[x(b),r.y+12])}
 const spans=()=>p.$$eval('#timeSelection i',x=>x.map(e=>{const a=parseFloat(e.style.left),w=+e.style.width.match(/([\d.]+)%/)[1];return [a,a+w].map(v=>Math.round(v*1.2)/10)}))
 const picked=()=>p.$$eval('#lanes .clip.sel',x=>x.map(e=>e.dataset.clip).sort())

 // 画面：位置都按画面比例写。框写成 [左, 上, 宽, 高]。
 const spot=async(x,y)=>{const b=await box('#marks');return [b.x+b.width*x,b.y+b.height*y]}
 const tap=async(x,y,mod)=>{const q=await spot(x,y);await holding(mod,()=>p.mouse.click(...q))},nudge=async(x,y,dx,dy)=>{const [a,b]=await spot(x,y);await sweep([a,b],[a+dx,b+dy])}
 const put=([l,t,w,h])=>drag('#marks',l,t,l+w,t+h),sides=([l,t,w,h])=>[[l+w/2,t],[l+w,t+h/2],[l+w/2,t+h],[l,t+h/2]]
 // 画布上有没有画东西：inked 数画过的像素；amber 数这几个点附近，有几处是框和箭头的颜色。
 const equip=()=>ev(()=>{
  const read=(...a)=>document.querySelector('#marks').getContext('2d').getImageData(...a).data
  window.inked=()=>{const c=document.querySelector('#marks'),d=read(0,0,c.width,c.height);let n=0;for(let i=3;i<d.length;i+=4)if(d[i]>200)n++;return n}
  window.amber=q=>q.filter(([x,y])=>{const c=document.querySelector('#marks'),d=read(Math.round(x*c.width)-4,Math.round(y*c.height)-4,9,9);for(let i=0;i<d.length;i+=4)if(d[i]>200&&d[i+1]>140&&d[i+1]<220&&d[i+2]<130&&d[i+3]>150)return true;return false}).length
 })
 await equip()
 const inked=()=>ev(()=>window.inked()),amber=q=>ev(q=>window.amber(q),q)

 // 已选列表、参数和输入框。
 const chips=()=>p.$$eval('#cutPicked [data-chip]',x=>x.map(e=>e.dataset.chip+' '+(e.dataset.id??e.dataset.n??e.dataset.i)))
 const lit=()=>p.$$eval('#cutPicked .chip.on',x=>x.map(e=>e.dataset.id)),light=async n=>{await click(`#cutPicked [data-id="${n}"] .go`);await until('点名字换高亮',lit,[n])}
 const tuned=()=>p.$$eval('#cutPicked [data-chip="clip"]',x=>x.filter(e=>e.innerText.includes('已调')).map(e=>e.dataset.id).sort())
 const num=k=>p.inputValue(`#cutParams input[type=number][data-k="${k}"]`),adjust=async open=>{if(await ev(()=>document.querySelector('#cutAdjust').open)!==open)await click('#cutAdjust summary')}
 // 一个字一个字地打：每打一个字界面都在刷新，不能丢焦点，也不能少字。
 const enter=async(k,v)=>{await p.focus(`#cutParams input[type=number][data-k="${k}"]`);await key('Control+a');await p.keyboard.type(v);is('打完的数值',await num(k),v)}
 // 回到什么都没选、什么都没写的样子。
 const clean=async()=>{
  for(const s of ['#cutText','#cutKeep'])await p.fill(s,'')
  await click('#cutTime')
  if(await seen('#cutClear'))await click('#cutClear');else if(await count('#cutPicked .drop'))await click('#cutPicked .drop')
  await until('清空以后的已选列表',chips,[])
 }
 // 发出去，等对话里多出一条，返回存下来的那条意见。
 const send=async()=>{const n=await count('#cutTalk .note');await click('#cutSend');await until('发出后对话里有几条意见',()=>count('#cutTalk .note'),n+1);await hush();return (await notes()).at(-1)}
 // 这一行里有哪些内容被挤出去：整行变宽、某一项出了边、按钮上的字显示不全。
 const squeezed=s=>p.$eval(s,row=>{
  const r=row.getBoundingClientRect(),bad=[]
  if(row.scrollWidth>row.clientWidth+1)bad.push('整行宽出 '+(row.scrollWidth-row.clientWidth))
  for(const e of row.children){
   const b=e.getBoundingClientRect(),name=e.id||e.textContent.trim().slice(0,8)
   if(!b.width)continue
   if(b.left<r.left-1||b.right>r.right+1||b.top<r.top-1||b.bottom>r.bottom+1)bad.push(name+' 出界')
   if(e.tagName==='BUTTON'&&e.scrollWidth>e.clientWidth+1)bad.push(name+' 的字显示不全')
  }
  return bad
 })
 // 整个露在外面：在窗口里，中间和四角都没有被裁掉或盖住。
 const whole=s=>p.$eval(s,el=>{const r=el.getBoundingClientRect(),i=4;return r.width>i*2&&r.height>i*2&&r.left>=0&&r.top>=0&&r.right<=innerWidth+1&&r.bottom<=innerHeight+1&&[[.5,.5],[0,0],[1,0],[0,1],[1,1]].every(([x,y])=>{const on=document.elementFromPoint(r.left+i+(r.width-2*i)*x,r.top+i+(r.height-2*i)*y);return on===el||el.contains(on)})})

 // ---------- 用得上时才出现 ----------
 await ev(id=>{localStorage.setItem('lastCut',id)},id);await click('#cut');await follows(1)
 for(const s of ['#cutTitle','#cutFollow','#cutNotesTab','#cutInspect','#cutKind','#cutScope','#cutSiblings','#cutWhere','#cutNotes','#cutHint','.cut [data-tab]','.cut [data-tool=pick]','.cut [data-tool=rect]'])is(s+' 的个数',await count(s),0)
 await shows('刚打开时',{'#cutSetup':true,'#cutLatest':false,'#cutRevert':false,'#cutZoom':false,'#cutLoop':false,'#cutSettings':false,'#cutClear':false,'#cutSame':false,'#cutMore':false,'#cutAdjust':false})
 yes('没有可撤销的，↶ 应不能点',await p.isDisabled('#cutUndo'));is('已选列表空着时，把输入框往下挤了多少像素',await ev(()=>{const e=document.querySelector('#cutPicked'),y=()=>document.querySelector('#cutText').getBoundingClientRect().top,was=y();e.style.display='none';const by=Math.round(was-y());e.style.display='';return by}),0);yes('没有意见时应写明怎么开始',/还没有意见/.test(await text('#cutTalk')))
 await p.setViewportSize({width:1024,height:700});await wait(150);is('窗口窄、「接入 Agent」也在时，顶栏挤出去的',await squeezed('.cut .bar'),[]);await p.setViewportSize({width:1440,height:900});await wait(150)
 await asAgent('hello',{});await shows('Agent 连过以后',{'#cutSetup':false})
 const wheel=async d=>{await p.mouse.move(...await spot(.5,.5));await p.mouse.wheel(0,d)}
 await wheel(-100);await shows('画面放大后',{'#cutZoom':true});is('缩放按钮上写的',await text('#cutZoom'),'125%');await click('#cutZoom');await shows('恢复 100% 后',{'#cutZoom':false})
 await pull(7.05,7.95);await shows('选了时间段',{'#cutLoop':true});is('选好的时间段',await spans(),[[7,8]])
 // 速度和清晰度收在齿轮里。Esc 只关齿轮，点别处也关。
 const options=s=>p.$$eval(s+' option',x=>x.map(e=>e.textContent)),rate=()=>ev(()=>document.querySelector('#film').playbackRate)
 await click('#cutGear');await shows('点齿轮后',{'#cutSettings':true,'#cutRate':true,'#cutClarity':true});is('播放速度的选项',await options('#cutRate'),['1×','0.75×','0.5×','0.25×']);is('预览清晰度的选项',await options('#cutClarity'),['540p','720p','1080p'])
 await p.selectOption('#cutRate','0.5×');is('播放器的速度',await rate(),.5);await until('不是 1× 时写在齿轮上',()=>text('#cutGear'),/0\.5×/);await snap('16-齿轮')
 await key('Escape');await shows('齿轮开着时按 Esc',{'#cutSettings':false});is('Esc 只关齿轮，时间段',await spans(),[[7,8]])
 await click('#cutGear');await p.selectOption('#cutRate','1×');await until('1× 时齿轮上不写速度',()=>text('#cutGear'),x=>!x.includes('×'));is('播放器的速度',await rate(),1)
 await click('#cutTime');await shows('点别处后',{'#cutSettings':false});await key('Escape');await shows('取消时间段后',{'#cutLoop':false})
 // 第 2 步改片尾的字，再给 c12 加上合起来比它还长的淡入淡出，软件会提醒一条。
 await api('timeline/edit',{id,title:'片尾换字，加淡入淡出',ops:[{op:'set',clip:'t4',text:'完'},{op:'set',clip:'c12',fade_in:.6,fade_out:.6}]});await follows(2)
 const below=()=>ev(()=>document.querySelector('#cutSteps .stepMore')?.previousElementSibling?.dataset.step),ops=()=>count('#cutOps pre.source')
 await shows('在最新一步时',{'#cutLatest':false,'#cutRevert':false,'#cutSteps .stepMore .warn':true,'#cutOps pre.source':false});is('步骤详情跟在第几步后面',await below(),'2');yes('提醒里应写出 c12',/c12/.test(await text('#cutSteps .stepMore .warn')))
 is('命令收着时写的',await text('#cutOps summary'),'命令 2 条');await click('#cutOps summary');await shows('展开命令后',{'#cutOps pre.source':true});is('列出的命令数',await ops(),2)
 await click('#cutSteps [data-step="1"]');await follows(1);await shows('看旧的一步时',{'#cutLatest':true,'#cutRevert':true,'#cutOps pre.source':true});is('步骤详情跟在第几步后面',await below(),'1');is('换了步骤，命令',[await text('#cutOps summary'),await ops()],['命令 21 条',21])
 await click('#cutLatest');await follows(2);await shows('点「看最新一步」后',{'#cutLatest':false,'#cutRevert':false,'#cutOps pre.source':true});await click('#cutOps summary')
 passed('用得上时才出现：接入 Agent、看最新一步、回到这一步、缩放、循环、清空；速度和清晰度收在齿轮里，不是 1× 时写出来；提醒和命令跟在选中的步骤下面，展开状态换步骤也记得')

 // ---------- 画面上单击和拖动 ----------
 const other=n=>p.waitForSelector(`#overlap:not([hidden]) [data-hit="${n}"]`),armed=()=>p.getAttribute('#cutArrow','aria-pressed')
 await goto(1.5);await tap(.8,.2);await until('单击，选中最上面一层',chips,['clip c13']);await other('c2');await near(1.5)
 await click('#overlap [data-hit="c2"]');await until('点列出来的另一层，改选它',chips,['clip c2']);await shows('改选以后',{'#overlap':false})
 await tap(.8,.2);await until('再单击，又是最上面一层',chips,['clip c13']);await tap(.2,.5);await until('没有叠着的地方，单击就选中',chips,['clip c2']);await shows('只有一层时',{'#overlap':false})
 // 按着 Ctrl、Shift 单击画面的规则在 select.cjs，这里只看叠着几层的时候。
 await tap(.8,.2,'Control');await other('c13');is('叠着几层时 Ctrl 单击，先不动',await chips(),['clip c2']);await click('#overlap [data-hit="c13"]');await until('点了哪层加上哪层',chips,['clip c2','clip c13'])
 await tap(.8,.2,'Control');await other('c13');await click('#overlap [data-hit="c13"]');await until('再来一次，去掉它',chips,['clip c2'])
 await tap(.8,.2);await until('单击，选中最上面一层',chips,['clip c13']);await nudge(.2,.5,4,3);await until('移动不到 6 像素算单击',chips,['clip c2'])
 await put([.3,.3,.3,.4]);await until('拖动是画框，选中的片段不变',chips,['clip c2','rect 1']);await nudge(.2,.5,120,0);await wait(150);is('没有高度的框不要',await chips(),['clip c2','rect 1'])
 is('箭头开关一开始',await armed(),'false');await click('#cutArrow');is('点一下箭头开关',await armed(),'true')
 await drag('#marks',.2,.8,.5,.6);await drag('#marks',.6,.8,.8,.6);await until('开着时拖动都是画箭头',chips,['clip c2','rect 1','arrow 1','arrow 2'])
 await click('#cutArrow');is('再点一下箭头开关',await armed(),'false');await put([.7,.5,.2,.3]);await until('关掉以后又是画框',chips,['clip c2','rect 1','rect 2','arrow 1','arrow 2'])
 const drawn=['rect 1','rect 2','arrow 1','arrow 2','range 0']
 await pull(7.05,7.95);await tap(.8,.2);await until('单击只换片段，框、箭头和时间段不动',chips,['clip c13',...drawn])
 await goto(11.5);await hush();await tap(.05,.05);await until('点在没有片段的地方，只取消选中的片段',chips,drawn);await until('点在没有片段的地方时提示',toast,/这里没有片段，可以拖出一个框/)
 // Esc 一次退一层。
 await clean();await goto(1.5);await tap(.2,.5);await until('单击选中',chips,['clip c2']);await pull(7.05,7.95);await click('#cutFocus');await click('#cutArrow');await wait(150);await tap(.8,.2);await other('c2')
 const opened=async()=>[await seen('#overlap'),await ev(()=>document.querySelector('.center').classList.contains('focus')),await armed()==='true',(await spans()).length>0,(await picked()).length>0],layers='叠层列表、放大看、箭头开关、时间段、选中的片段'
 is('都打开时，'+layers,await opened(),[true,true,true,true,true])
 for(let i=1;i<=5;i++){await key('Escape');await wait(60);is(`按了 ${i} 次 Esc，${layers}`,await opened(),[1,2,3,4,5].map(k=>k>i))}
 passed('在画面上单击选中最上面一层，叠着的列出来改选，按着 Ctrl 时先列出来，点哪层加减哪层；拖动画框，箭头开关开着时画箭头，移动不到 6 像素算单击；Esc 一次退一层')

 // ---------- 不同的时刻各画几笔 ----------
 const A=[.6,.1,.3,.3],B=[.55,.15,.3,.3],C=[.1,.2,.2,.3]
 await clean();await goto(1.5);await put(A);await until('画完第一笔',chips,['rect 1']);await until('框的四条边画出来几条',()=>amber(sides(A)),4);const alone=await inked()
 await goto(5.5);await until('换了一帧，画布上还有多少像素',inked,0);await put(B);await until('画完第二笔',chips,['rect 1','rect 2'])
 await goto(8.5);await until('又换一帧，画布上还有多少像素',inked,0);await put(C);await until('画完第三笔',chips,['rect 1','rect 2','rect 3']);await until('第三个框画出来几条边',()=>amber(sides(C)),4)
 await goto(1.5);await until('回到第一笔那一帧，框画出来几条边',()=>amber(sides(A)),4);is('别的时刻画的框在这一帧有几条边',[await amber(sides(B)),await amber(sides(C))],[0,0])
 const several=await inked();yes(`画了不止一笔时应在画面上标出编号，画过的像素 ${alone} → ${several}`,several>alone+60);await snap('16-画了几笔')
 await click('#cutPicked [data-chip="rect"][data-n="2"] .drop');await until('去掉中间一笔，编号不重排',chips,['rect 1','rect 3']);await goto(5.5);await until('去掉的那一笔不再显示，画布上的像素',inked,0)
 await put(B);await until('新的一笔接着最大的编号',chips,['rect 1','rect 3','rect 4']);await goto(8.5);await click('#cutArrow');await drag('#marks',.2,.7,.5,.9);await click('#cutArrow');await until('箭头另外从 1 数',chips,['rect 1','rect 3','rect 4','arrow 1']);await until('箭头中间画出来了',()=>amber([[.35,.8]]),1)
 await goto(11.5);await put([.02,.05,.15,.15]);await until('画在没有片段的角上',chips,['rect 1','rect 3','rect 4','rect 5','arrow 1'])
 await click('#cutPicked [data-chip="rect"][data-n="1"] .go');await near(1.5);yes('框的说明里应写出是哪一刻的画面',/00:01\.5/.test(await p.$eval('#cutPicked [data-chip="rect"][data-n="1"]',e=>e.title||e.querySelector('.go').title)))
 await goto(1.2);is('播放经过那一帧时，画布上最多有多少像素',await ev(async()=>{const v=document.querySelector('#film');let most=0;await v.play();while(v.currentTime<1.8){most=Math.max(most,window.inked());await new Promise(requestAnimationFrame)}v.pause();return most}),0)
 await p.fill('#cutText','框 1 里的挪开，框 4 里的别动');let note=await send()
 is('每一笔带着自己的编号、时间和碰到的片段',note.marks.map(m=>[m.type+' '+m.n,tenth(m.t),m.under]).sort((a,b)=>a[0]<b[0]?-1:1),[['arrow 1',8.5,['c9']],['rect 1',1.5,['c13','c2']],['rect 3',8.5,['c9']],['rect 4',5.5,['c6']],['rect 5',11.5,undefined]])
 is('意见的时间用第一笔的',tenth(note.t),1.5);for(const k of ['under','frame','end','ranges','clips','wants','kind','scope','also','want'])is('意见里的 '+k,note[k],undefined)
 is('发出后的已选列表和输入框',[await chips(),await p.inputValue('#cutText')],[[],'']);await goto(1.5);await until('发出后画布上还有多少像素',inked,0)
 passed('在不同的时刻各画几笔，各自只在自己那一帧显示，播放时不显示；不止一笔时标出编号，去掉中间一笔不重排；发出去每一笔带着自己的时间和碰到的片段')

 // ---------- 撤销 ----------
 yes('刚发出去，↶ 应不能点',await p.isDisabled('#cutUndo'));await key('Control+z');await wait(80);is('发出去的撤不回来',await chips(),[])
 await hit('c3');await hit('c6','Control');await pull(7.05,7.95);const chosen=['clip c3','clip c6','range 0'];await until('选好两段片段和一段时间',chips,chosen)
 await p.mouse.click(...await at(8.2,'V2'));await until('在时间线空白处误点一下，全没了',chips,[]);await key('Control+z');await until('撤销一次，全找回来',chips,chosen);is('找回来的时间段',await spans(),[[7,8]])
 await key('Control+z');await until('再撤销，去掉时间段',chips,['clip c3','clip c6']);await click('#cutUndo');await until('点 ↶，去掉后选的那段',chips,['clip c3']);await click('#cutUndo');await until('退到头',chips,[]);yes('退到头，↶ 应不能点',await p.isDisabled('#cutUndo'))
 // 拖一次滑杆、拖一次虚线框，都只算一步。虚线框要等这一刻的各层读回来才画，画出来了才拖得动。
 const dashed=([l,t,w,h])=>until('虚线框的四角画出来几个',()=>amber([[l,t],[l+w,t],[l+w,t+h],[l,t+h]]),4)
 await hit('c3');await adjust(true);const bar='#cutParams input[type=range][data-k="scale"]',grip=async k=>{await p.locator(bar).scrollIntoViewIfNeeded();const b=await box(bar);return [b.x+b.width*k,b.y+b.height/2]}
 await sweep(await grip(.35),await grip(.6));await until('拖滑杆后标出已调',tuned,['c3']);yes('滑杆拖到右边，大小应变大，实际 '+await num('scale'),+await num('scale')>1.5)
 await key('Control+z');await until('撤销一次就回到拖之前',async()=>[await num('scale'),await tuned(),await chips()],['1',[],['clip c3']])
 await dashed([0,0,1,1]);await drag('#marks',.4,.4,.5,.45);await until('在画面上拖虚线框，改的是位置',async()=>[tenth(+await num('x')),Math.abs(+await num('y')-.05)<.02,await chips()],[.1,true,['clip c3']]);await key('Control+z');await until('撤销一次，位置回到拖之前',async()=>[await num('x'),await num('y'),await tuned()],['0','0',[]])
 await hit('c13');await until('换一段',chips,['clip c13']);await adjust(true);await dashed([.65,.05,.3,.3]);await drag('#marks',.95,.35,.98,.4);await until('拖四角改大小',()=>num('scale'),x=>+x>.33);is('拖四角不改位置',[await num('x'),await num('y')],['0.3','-0.3']);await key('Control+z');await until('撤销一次，大小回到拖之前',()=>num('scale'),'0.3')
 await tap(.2,.5);await until('调参数开着，在虚线框外单击，照常选中',chips,['clip c2']);await adjust(true);await tap(.8,.2);await until('在虚线框里单击，没有拖动也照常选中最上面一层',chips,['clip c13']);await adjust(false)
 // 拖到一半按 Esc：回到拖之前，接着挪、松手都不算数，也不多记一步撤销。
 const half=async(a,b,what,now)=>{await p.mouse.move(...a);await p.mouse.down();await p.mouse.move(...b,{steps:6});if(what)await until('拖着的时候，'+what,now,x=>!!x);await key('Escape');await p.mouse.move(b[0]+15,b[1]+5,{steps:3});await p.mouse.up();await wait(80)}
 const ruler=async t=>{const r=await box('#ruler');return [r.x+r.width*t/12,r.y+12]},calm=[['clip c3','range 0'],[[7,8]],['c3'],0],state=async()=>[await chips(),await spans(),await picked(),await count('#marquee')]
 await hit('c3');await pull(7.05,7.95);is('先选好一段片段和一段时间',await state(),calm)
 await half(await ruler(3),await ruler(5),'时间段换成了新的',async()=>(await spans())[0]?.[0]===3);is('拖时间段时按 Esc',await state(),calm)
 await half(await at(4.5,'V1'),await at(6.5,'V2'),'框出来了',()=>count('#marquee'));is('框选时按 Esc',await state(),calm)
 const was=await film(),[hx,hy]=await ruler(was);await half([hx,hy],await ruler(9),'浮标跟着走',async()=>await film()>8);await near(was);is('拖浮标时按 Esc',await state(),calm)
 await adjust(true);await dashed([0,0,1,1]);await half(await spot(.4,.4),await spot(.6,.6),'位置在变',async()=>+await num('x')>.1);is('拖虚线框时按 Esc',[await num('x'),await num('y'),await tuned(),await state()],['0','0',[],calm])
 await half(await grip(.35),await grip(.6),'大小在变',async()=>+await num('scale')>1.5);is('拖滑杆时按 Esc',[await num('scale'),await tuned(),await state()],['1',[],calm])
 await adjust(false);await half(await spot(.3,.6),await spot(.6,.8));is('画框时按 Esc',await state(),calm);await key('Control+z');await until('再撤销，退的是拖之前那一步',chips,['clip c3']);await hit('c13')
 // 切走窗口时系统会把指针收走，不给松手的消息。拖到哪儿就停在哪儿，之后再划过去不跟着走；按住中键平移也一样。从 a 拖到 b，收走，再划到 c，这时候读。
 const lose=async(s,a,b,c,read,button='left')=>{
  await p.mouse.move(...a);await p.mouse.down({button});await p.mouse.move(...b,{steps:6})
  yes(`拖着的时候，指针应归 ${s} 管`,await ev(s=>{const e=document.querySelector(s),had=e.hasPointerCapture(1);e.releasePointerCapture(1);return had},s))
  await p.mouse.move(...c,{steps:6});await wait(80);const got=await read();await p.mouse.up({button});return got
 }
 is('拖浮标时指针被收走，停在哪一秒',await lose('#lanes',await ruler(await near(1.75)),await ruler(5),await ruler(9),async()=>tenth(await until('画面应加载好',film,x=>x!=null))),5)
 is('拖时间段时指针被收走，时间段',await lose('#lanes',await ruler(3),await ruler(5),await ruler(9),spans),[[3,5]])
 is('框选时指针被收走，框和选中的',await lose('#lanes',await at(4.5,'V1'),await at(6.8,'V2'),await at(9.5,'V2'),async()=>[await count('#marquee'),await picked()]),[0,['c14','c15','c5','c6','c7']])
 for(let i=0;i<3;i++)await key('Control+=')
 const rail=await box('#rail'),[mx,my]=[rail.x+rail.width*.7,rail.y+rail.height/2].map(Math.round),rolled=()=>ev(()=>Math.round(document.querySelector('#rail').scrollLeft)),left=await rolled()
 is('平移时间线时指针被收走，滚到',await lose('#rail',[mx,my],[mx-100,my],[mx-220,my],rolled,'middle'),left+100);await key('Shift+z')
 await wheel(-100);await shows('画面放大后',{'#cutZoom':true});const moved=()=>ev(()=>document.querySelector('.picture').style.transform.match(/-?[\d.]+(?=px)/g).map(x=>Math.round(+x))),[sx,sy]=(await spot(.5,.5)).map(Math.round),[px,py]=await moved()
 is('平移画面时指针被收走，挪到',await lose('.stage',[sx,sy],[sx-40,sy-20],[sx-80,sy-40],moved,'middle'),[px-40,py-20]);await click('#cutZoom');await hit('c13')
 await click('#cutText');await p.keyboard.type('先写一句');await key('Control+z');await wait(80);yes('在输入框里按 Ctrl+Z 应撤销打字',await p.inputValue('#cutText')!=='先写一句');is('在输入框里按 Ctrl+Z，选中的',await chips(),['clip c13'])
 passed('撤销一次退回一步：误点清掉的选择能找回来，拖一次滑杆、虚线框或四角只算一步；浮标、时间段、框选、虚线框和滑杆拖到一半，按 Esc 回到拖之前，指针被系统收走就停在那儿；没有可撤销的时按钮不能点，发出后撤不回来；输入框里撤销的是打字')

 // ---------- 已选列表 ----------
 const go=s=>click(`#cutPicked ${s} .go`),label=s=>text(`#cutPicked ${s} .go`),picks=()=>count('#cutPicked [data-chip="clip"]')
 await clean();await goto(5.5);await put(B);await hit('c3');await hit('c6','Control');await hit('c13','Control');await pull(7.05,9.95);await until('片段、框、时间段依次列出',chips,['clip c3','clip c6','clip c13','rect 1','range 0'])
 is('同名的片段带上开始时间',[await label('[data-id="c3"]'),await label('[data-id="c6"]')],['Close_V2.mp4 00:02.000','Close_V2.mp4 00:05.000']);yes('不同名的写名字',/^PaperMoon_V2\.mp4/.test(await label('[data-id="c13"]')));is('框和时间段写的',[await label('[data-chip="rect"]'),await label('[data-chip="range"]')],['框 1','00:07.000～00:10.000'])
 const title=await p.$eval('#cutPicked [data-id="c3"]',e=>e.title||e.querySelector('.go').title);for(const want of ['c3','V1','00:02.000','00:03.000'])yes(`片段的说明里应有 ${want}，实际是 ${title}`,title.includes(want))
 await light('c6');await near(5);await light('c3');await near(2);await goto(5.5);await light('c6');await near(5.5);await goto(1);await go('[data-chip="rect"]');await near(5.5);await go('[data-chip="range"]');await near(7)
 yes('✕ 应说明去掉的是哪一项',/^去掉 Close_V2\.mp4/.test(await p.getAttribute('#cutPicked [data-id="c6"] .drop','aria-label')));await click('#cutPicked [data-id="c6"] .drop');await until('点 ✕ 只去掉这一项',chips,['clip c3','clip c13','rect 1','range 0']);is('时间线上跟着去掉',await picked(),['c13','c3'])
 // 全选同素材按高亮的那一段算，只加不减。
 await light('c3');is('按高亮的片段算同素材',await text('#cutSame'),'全选同素材的 4 段');await click('#cutSame');await until('同素材的都加进来，别的还在',picked,['c12','c13','c3','c6','c9']);is('框和时间段还在',(await chips()).filter(x=>!x.startsWith('clip')),['rect 1','range 0']);await light('c3');await shows('同素材的都选上了',{'#cutSame':false})
 await hit('c1','Control');await light('c1');await until('换了高亮，按新的那段算',()=>text('#cutSame'),'全选同素材的 8 段')
 await clean();await hit('t1');await until('文字按轨道算',()=>text('#cutSame'),'全选这一轨的 4 段文字');await click('#cutSame');await until('这一轨的文字都选上',picked,['t1','t2','t3','t4']);await shows('文字都选上了',{'#cutSame':false})
 // 多于 8 段先列 6 段。
 await clean();await sweep(await at(.5,'V1'),await at(7.5,'V1'));await until('8 段都列出来',picks,8);await shows('正好 8 段时',{'#cutMore':false});await hit('c9','Control');await until('9 段先列 6 段',picks,6);is('没列出来的',await text('#cutMore'),'还有 3 段')
 await key('Control+a');await until('20 段先列 6 段',picks,6);is('没列出来的',await text('#cutMore'),'还有 14 段');await click('#cutMore');await until('点了全部列出',picks,20);await shows('全部列出以后',{'#cutMore':false})
 const [tall,line]=await p.$eval('#cutPicked .chip',e=>{const line=e.offsetHeight;do e=e.parentElement;while(getComputedStyle(e).overflowY==='visible');return [e.clientHeight,line]});yes(`列表最多约三行高，再多自己滚动，实际 ${tall}，一行 ${line}`,tall<=line*4);await snap('16-选了二十段')
 await p.fill('#cutText','先写着');await click('#cutClear');await until('清空已选的',chips,[]);is('写好的字还在',await p.inputValue('#cutText'),'先写着');await click('#cutTime');await key('Control+z');await until('清空也能撤销，找回来几段',async()=>(await picked()).length,20)
 passed('已选列表：同名的带开始时间，点名字跳过去，✕ 只去掉一项，清空不动写好的字，多于 8 段先列 6 段；全选同素材和全选这一轨的文字只加不减，都选上了就不再显示')

 // ---------- 几段一起选时调参数 ----------
 const heading=()=>text('#cutAdjust summary')
 await clean();await hit('c3');await hit('c13','Control');await adjust(true)
 await light('c13');await until('写出在调哪一段',heading,'调参数 PaperMoon_V2.mp4');await enter('x','0.2');await until('只有高亮的那段标出已调',tuned,['c13'])
 await light('c3');await until('写出在调哪一段',heading,'调参数 Close_V2.mp4');is('换一段，看到它自己的参数',await num('x'),'0');await enter('scale','0.5');await until('两段都调过',tuned,['c13','c3']);await light('c13');is('换高亮不丢调过的参数',await num('x'),'0.2')
 const stops=[];await p.focus('#cutKeep');for(let i=0;i<3;i++){await key('Tab');stops.push(await ev(()=>{const e=document.activeElement;return e.type||e.tagName}))}is('从不要动往下按 Tab，走到的是',stops,['SUMMARY','number','number'])
 await hit('c6','Control');await light('c6');await enter('opacity','0.4');await until('三段都调过',tuned,['c13','c3','c6']);await click('#cutPicked [data-id="c6"] .drop');await until('去掉一段',tuned,['c13','c3']);await hit('c6','Control');await light('c6');is('片段去掉时，调过的参数一起去掉',await num('opacity'),'1');await click('#cutPicked [data-id="c6"] .drop')
 note=await send();is('只调了参数也能发，每段写成一项',note.wants.sort((a,b)=>a.clip<b.clip?-1:1),[{clip:'c13',set:{x:.2},was:{x:.3}},{clip:'c3',set:{scale:.5},was:{scale:1}}]);is('意见里的文字和片段',[note.text,note.clips.sort()],['',['c13','c3']])
 const said=n=>text(`#cutTalk .note[data-note="${n}"] .say.me`),tells=async(what,n,...want)=>{for(const w of want)await until(`${what}应写出「${w}」`,()=>said(n),x=>x.includes(w))}
 await tells('对话里',note.id,'水平位置 0.3→0.2','大小 1→0.5')
 passed('几段一起选时，调参数对高亮的那一段生效，各段记各段的，去掉片段时参数一起去掉，发出去每段写成一项；用 Tab 只走数字框')

 // ---------- 什么能发 ----------
 const refused=async when=>{const n=(await notes()).length;await hush();await click('#cutSend');await until(when+'，提示',toast,/写一句要改什么/);await wait(150);is(when+'，意见数',(await notes()).length,n)}
 // 刚发完再按一下不提示，免得连按两下时误报，所以先等一等。
 await wait(900);await refused('什么都没写');await goto(2.5);await put(C);await hit('c3');await refused('只选了片段、画了框');is('没发出去，选好的还在',await chips(),['clip c3','rect 1'])
 await clean();await p.fill('#cutKeep','字幕位置');note=await send();is('只写了不要动也能发',[note.text,note.keep,await p.inputValue('#cutKeep')],['','字幕位置','']);await tells('对话里',note.id,'不要动：字幕位置');await until('时间线上的小块也写出来',()=>p.getAttribute(`#lanes [data-note="${note.id}"]`,'title'),/不要动：字幕位置/)
 // 右键的“这里不要再改”把编号和名字写进不要动，光标放在那里。写进去的从选中里去掉，不然又是只改它，又是别动它。
 const leave=async n=>{await hit(n,'','right');await p.locator('.menu button',{hasText:'这里不要再改'}).click()},cursor=()=>ev(()=>document.activeElement.id),noted=(when,want)=>until(when+'，不要动里写的',()=>p.inputValue('#cutKeep'),want)
 await hit('c6');await leave('c6');await noted('选好一段再点','c6 Close_V2.mp4');await until('光标、怎么改和选中的',async()=>[await cursor(),await p.inputValue('#cutText'),await chips()],['cutKeep','',[]]);await p.fill('#cutText','片头短一点');note=await send();is('再写一句发出去，文字、不要动和片段',[note.text,note.keep,note.clips],['片头短一点','c6 Close_V2.mp4',undefined])
 await hit('c3');await hit('c6','Control');await hit('c9','Control');await leave('c6');await noted('选了几段时','c3 Close_V2.mp4、c6 Close_V2.mp4、c9 Close_V2.mp4');is('几段都从选中里去掉',await chips(),[])
 await clean();await p.fill('#cutKeep','配色');for(const n of ['c12','c1','c1'])await leave(n);await noted('接着加别的，写过的不重复','配色、c12 Close_V2.mp4、c1 PaperMoon_V1.mp4')
 // 点在没选中的片段上时，写完退回原来选好的，调过的参数也在。名字多于 20 个字只留前 19 个。
 await clean();await hit('c3');await adjust(true);await enter('x','0.1');await leave('t2');await noted('点在没选中的片段上','t2 第二句写得长一些，放进不要动里只留前面…');is('原来选中的和调过的',[await chips(),await tuned(),await num('x')],[['clip c3'],['c3'],'0.1'])
 // 不要动最多 300 字。连名字写不下就只写编号，编号也写不下就提示，别的都不动。
 await clean();await p.fill('#cutKeep','字'.repeat(290));await leave('c6');await noted('连名字写不下','字'.repeat(290)+'、c6')
 await clean();await hit('c6');await p.fill('#cutKeep','字'.repeat(299));await hush();await leave('c6');await until('编号也写不下时提示',toast,/段数太多，写不下编号，在「不要动」里写一句就行/);await until('选中的、光标和不要动的字数',async()=>[await chips(),await cursor(),(await p.inputValue('#cutKeep')).length],[['clip c6'],'cutKeep',299])
 await hit('c3');await hush();await leave('c6');await until('点在没选中的片段上、编号写不下时提示',toast,/写不下编号/);is('编号写不下时，原来选中的',await chips(),['clip c3'])
 // 放大看时右栏被盖着，写意见要先退出来。
 const large=()=>ev(()=>document.querySelector('.center').classList.contains('focus'))
 await clean();await hit('c3');for(const [k,want] of [['m',''],['Delete','把这一段删掉']]){await click('#cutFocus');await until('点放大看',large,true);await key(k);await until('放大看时按 '+k,async()=>[await large(),await cursor(),await p.inputValue('#cutText')],[false,'cutText',want])}
 passed('写了怎么改、填了不要动、调过参数，有一样就能发，都没有时提示；右键「这里不要再改」把编号和名字写进不要动，并从选中里去掉，点在没选中的片段上时退回原来选好的，写不下时只写编号或者提示；放大看时写意见先退出来')

 // ---------- 跟着最新一步 ----------
 let last=2
 const next=async()=>{last=(await asAgent('edit',{id,title:'片尾换字',ops:[{op:'set',clip:'t4',text:`第 ${last+1} 版片尾`}]})).step.n}
 // 没有跟过去：新的一步渲染好以后，界面又问过两次进度，看的还是原来那一步。
 const stays=async(when,n)=>{
  await until(`第 ${last} 步应渲染好`,()=>text(`#cutSteps [data-step="${last}"]`),x=>!!x&&!/排队|渲染/.test(x),60000)
  for(let i=0;i<2;i++)await p.waitForResponse(/timeline\/follow/)
  await wait(100);is(when+'，正在看第几步',await watching(),n)
 }
 await clean();await goto(5);await next();await follows(3);await near(5)
 await click('#cutSteps [data-step="2"]');await follows(2);await next();await stays('看旧的一步时',2);await shows('看旧的一步时',{'#cutLatest':true});await click('#cutLatest');await follows(last);await shows('点「看最新一步」后',{'#cutLatest':false});await next();await follows(last)
 await hit('c3');await pull(7.05,7.95);await next();await follows(last);is('只选了片段和时间段照样跟，选好的还在',await chips(),['clip c3','range 0'])
 let here=last;await p.fill('#cutText','这一段慢一点');await next();await stays('怎么改里写着字时',here);await shows('写着字时',{'#cutLatest':true});note=await send();is('意见记的是正在看的那一步',note.step,here);await follows(last)
 here=last;await goto(5.5);await put(B);await next();await stays('画了框没写字时',here);await click('#cutPicked [data-chip="rect"] .drop');await follows(last)
 here=last;await hit('c3');await adjust(true);await enter('x','0.1');await p.fill('#cutKeep','配色');await next();await stays('不要动里写着字、调过参数时',here);await p.fill('#cutKeep','');await stays('只剩调过的参数时',here);await click('#cutReset');await follows(last)
 await adjust(false);await clean();await key('v');await follows(last-1);await next();await stays('和上一步对比时',last-2);await key('v');await follows(last)
 await click('#cutSteps [data-step="1"]');await follows(1);p.once('dialog',d=>d.accept());await click('#cutRevert');await follows(++last);is('回到第 1 步，记成新的一步',(await api('timeline/state?id='+id)).head,last);await next();await follows(last)
 // 直接改了工程文件也记成一步，但没有人去渲染它，页面自己补上，照样跟过去。头一次没请求成，过几秒再请求。
 const direct=path.join(made.folder,'timeline.json'),rewrite=words=>{const tl=JSON.parse(fs.readFileSync(direct,'utf8'));tl.tracks.flatMap(t=>t.clips).find(c=>c.id==='t4').text=words;fs.writeFileSync(direct,JSON.stringify(tl));last++}
 const asked=[],spy=r=>{if(r.url().endsWith('/api/timeline/preview'))asked.push(r.postDataJSON().step)};p.on('request',spy)
 await p.route('**/api/timeline/preview',r=>r.abort(),{times:1});rewrite('直接改的片尾');await until('请求渲染的步骤',()=>asked,[last,last],15000);await follows(last)
 // 写着字时也照样去渲染，只是不换画面。
 here=last;await p.fill('#cutText','片尾的字再大一点');rewrite('又直接改了一次');await stays('写着字时直接改了工程文件',here);await shows('写着字时，新的一步渲染好以后',{'#cutLatest':true});note=await send();is('意见记的是正在看的那一步',note.step,here);await follows(last)
 // 步骤号大的先渲染，所以看旧的一步时换清晰度，不能把最后一步也排进去。
 const sharp=async k=>{await click('#cutGear');await p.selectOption('#cutClarity',k);await key('Escape');await until('换成 '+k+'p 的预览',()=>ev(()=>document.querySelector('#film').dataset.path),x=>x.includes('-'+k),60000)}
 await click('#cutSteps [data-step="2"]');await follows(2);asked.length=0;await sharp('540');is('看旧的一步时换清晰度，请求渲染的步骤',[...new Set(asked)],[2]);p.off('request',spy);await sharp('720');await click('#cutLatest');await follows(last)
 passed('在最新一步时，新的一步渲染好就换过去，位置不变；直接改工程文件的那一步也会补上预览，没请求成过几秒再试，写着字时也照样渲染；看旧的一步时换清晰度，先渲染正在看的这一步；看旧的一步、写着字、画了框、调过参数或正在对比时停着，点「看最新一步」、发出或去掉以后接着跟；意见记的是正在看的那一步')

 // ---------- 和 Agent 的对话 ----------
 await clean();await goto(2.5);await put(C);await hit('c3');await hit('c6','Control');await pull(3.05,6.95);await p.fill('#cutText','这两段调亮一点');await p.fill('#cutKeep','字幕');note=await send()
 const mine=`#cutTalk .note[data-note="${note.id}"]`,wrote=note.step,answer=()=>text(mine+' .say.agent'),refs=()=>p.$$eval(mine+' [data-ref]',x=>[...new Set(x.map(e=>e.dataset.ref))])
 is('意见里的时间段、画面停的那一刻和片段',[note.t,note.end,tenth(note.frame),note.clips],[3,7,2.5,['c3','c6']]);is('旧的在上，新的在下',await p.$$eval('#cutTalk .note',x=>x.map(e=>e.dataset.note)),(await notes()).map(x=>x.id))
 await tells('对话里',note.id,'这两段调亮一点','不要动：字幕','Close_V2.mp4','框 1','00:03.000～00:07.000',`第 ${note.step} 步`,'等 Agent 读取');await asAgent('take',{id});await tells('Agent 读过以后，对话里',note.id,'Agent 已读')
 // 点出处回看时，当时画的框显示在画面上。自己跟到新的一步时还留着，人正对着看。
 const framed=()=>amber(sides(C)),review=async()=>{await click(mine+' [data-jump]');await follows(wrote);await near(2.5);await until('当时画的框显示出来几条边',framed,4)}
 await review();await next();await follows(last);await near(2.5);await wait(150);is('自己跟到新的一步以后，旧框还有几条边',await framed(),4);await clean()
 await asAgent('notes',{id,ids:[note.id],reply:'c3 和 c6都调亮了，c3 多加了一点对比。c99 已经不在时间线上'})
 await until('回复出现在这条意见里',answer,/c3 ?和 ?c6 ?都调亮了/);await until('新回复到了，这一组闪一下',()=>count(mine+'.fresh'),1,3000);is('先是意见，下面是回复',await p.$$eval(mine+' .say',x=>x.map(e=>e.classList.contains('agent'))),[false,true]);yes('有了回复不再写状态',!/等 Agent 读取|Agent 已读/.test(await said(note.id)))
 is('回复里能点的片段',await refs(),['c3','c6']);is('一次选上和改完的那一步',[await text(mine+' [data-pick]'),await text(mine+' [data-done]')],['选中这 2 段',`第 ${last} 步`]);await snap('16-对话')
 await click(mine+' [data-ref="c6"]');await until('点编号，选中那一段',chips,['clip c6']);await until('点编号，跳到那一段',film,x=>x>=5&&x<6);await click(mine+' [data-pick]');await until('提到的几段一次选上',chips,['clip c3','clip c6'])
 await click('#cutSteps [data-step="2"]');await follows(2);await click(mine+' [data-done]');await follows(last);await until('闪过几秒后停下',()=>count('#cutTalk .fresh'),0,15000)
 // 点出处回到写意见的那一刻。
 await clean();await hit('c10');await review();await until('当时选的片段和时间段选回来',chips,['clip c3','clip c6','range 0']);is('选回来的时间段',await spans(),[[3,7]])
 for(const [when,act] of [['点「看最新一步」',async()=>{await click('#cutLatest');await follows(last)}],['按 Esc',()=>key('Escape')],['在时间线上单击',async()=>p.mouse.click(...await ruler(2.51))]]){await review();await act();await near(2.5);await until(when+'以后，旧框还有几条边',framed,0)}
 await click('#cutLatest');await follows(last);await clean();await hit('c10');await p.fill('#cutText','写到一半');await review();await wait(150);is('写到一半时不动选好的和写好的',[await chips(),await p.inputValue('#cutText')],[['clip c10'],'写到一半'])
 // 停在最下面时跟着新内容走；翻上去看旧的时不被拉走，看不到的回复弹一句提示。
 const scroll=()=>ev(()=>{const e=document.querySelector('#cutTalk');return [Math.round(e.scrollTop),Math.round(e.scrollHeight-e.clientHeight-e.scrollTop)]}),bottom=when=>until(when+'，离最下面还有多少像素',async()=>(await scroll())[1],x=>x<=2)
 await click('#cutLatest');await follows(last);await clean();yes('对话要比窗口长，才看得出跟不跟，实际 '+await scroll(),(await scroll()).reduce((a,b)=>a+b)>80)
 await ev(()=>{const e=document.querySelector('#cutTalk');e.scrollTop=e.scrollHeight});await p.fill('#cutText','片尾再慢一点');note=await send();await bottom('发出新的一条后')
 const upward=()=>ev(()=>{document.querySelector('#cutTalk').scrollTop=0}),reply=(ids,words)=>asAgent('notes',{id,ids,reply:words})
 await upward();await hush();await reply([note.id],'片尾放慢了');await until('看不到的回复，提示',toast,'Agent 回复了　片尾放慢了');is('翻上去看旧的时，列表的位置',(await scroll())[0],0)
 // 几条是同一句话就当一条说；几条不同的一起来，写明几条，念最后回复的那条。先拦住一次进度，都回复了再放行，界面才会一起收到。时间只记到秒，最后一条隔开一秒多。
 const five=[];for(const t of ['片头短一点','片尾短一点','片头换一个','字幕改小','结尾留白'])five.push((await api('timeline/note',{id,step:last,text:t})).id)
 await until('新的几条列出来几条',()=>count(five.map(n=>`#cutTalk [data-note="${n}"]`).join()),5);await upward();await hush();await reply(five.slice(0,2),'都剪短了');await until('几条是同一句话，提示',toast,'Agent 回复了　都剪短了');await hush()
 let held=false,free;const gate=new Promise(r=>free=r);await p.route('**/api/timeline/follow?*',async r=>{held=true;await gate;await r.continue()},{times:1});await until('拦住了一次进度',()=>held,true)
 await reply([five[4]],'结尾留白加长了');await reply([five[3]],'字幕改小了');await wait(1100);await reply([five[2]],'片头换好了');free();await until('几条不同的一起来，提示',toast,'Agent 回复了 3 条意见，最后一条：片头换好了')
 await click('#home');await p.waitForSelector('[data-edit]');await click('#cut');await follows(last);await bottom('重新打开后');is('重新打开时，旧回复不闪',await count('#cutTalk .fresh'),0)
 passed('意见和 Agent 的回复是一组，旧的在上，状态写在后面；回复里的编号、选中这几段、第几步都能点；点出处回到那一刻并选回来，写到一半时只跳过去看，不动选好的；当时画的框在点「看最新一步」、按 Esc 或在时间线上单击以后收掉；新内容跟到最下面，翻上去时不被拉走，看不到的回复弹一句提示，几条不同的一起来时写明几条')

 // ---------- 看旧步骤再回来 ----------
 // 最新一步才加的一段画中画，旧的几步里都没有。去看旧的一步时先不列，回来时片段和调过的参数都还在。只调了参数也算写到一半，点出处不换掉选好的；在旧的一步上画框不影响它们；另选了别的才换掉，撤销还能退回来。
 await clean();const more=await asAgent('edit',{id,title:'片尾再加一段画中画',ops:[{op:'add_clip',path:practice('PaperMoon_V2.mp4'),track:'V2',at:10.6,duration:1,scale:.3,x:-.3,y:-.3}]}),added=more.results[0].id;last=more.step.n;await follows(last)
 const look=async()=>{await click(mine+' [data-jump]');await follows(wrote);await wait(150)},back=async(when,...rest)=>{await click('#cutLatest');await follows(last);is(when,[await chips(),await tuned(),await num('x')],[['clip '+added,...rest],[added],'-0.2'])}
 await hit(added);await adjust(true);await enter('x','-0.2');await look();is('那一步里没有的不列',await chips(),[]);await look();is('在旧的一步上再点一次意见，也不换掉选好的',await chips(),[]);await back('回到最新一步，片段和参数')
 await look();await put(C);await until('在旧的一步上画框',chips,['rect 1']);await back('在旧的一步上画了框再回来','rect 1')
 await look();await hit('c3');await until('在旧的一步上另选一段',chips,['clip c3','rect 1']);await key('Control+z');await until('撤销以后',chips,['rect 1']);await back('撤销以后再回来','rect 1')
 // 在旧的一步上把别的意见发出去，手上这些没发，回来还在；发出后撤不回来。
 await look();await p.fill('#cutText','这里挪开一点');note=await send();is('在旧的一步上发出去的步骤、片段、参数和几笔',[note.step,note.clips,note.wants,note.marks.length],[wrote,undefined,undefined,1]);yes('发出后 ↶ 应不能点',await p.isDisabled('#cutUndo'));await back('发出去以后再回来')
 // 退了也看不出变化的不退，回到最新一步再照常退。
 await adjust(true);await enter('x','-0.1');await look();yes('退了也看不出变化，↶ 应不能点',await p.isDisabled('#cutUndo'));await key('Control+z');await wait(80);await click('#cutLatest');await follows(last);is('在旧的一步上按过 Ctrl+Z 再回来，片段和参数',[await chips(),await tuned(),await num('x')],[['clip '+added],[added],'-0.1']);await key('Control+z');await until('这时再撤销，退回一步',async()=>[await chips(),await num('x')],[['clip '+added],'-0.2'])
 // 在旧的一步上点名字换高亮，回来还是换过的那段。
 await clean();for(const n of ['c3','c6',added])await hit(n,'Control');is('刚选好时高亮的',await lit(),[added]);await click('#cutSteps [data-step="2"]');await follows(2);await light('c3');await click('#cutLatest');await follows(last);is('回来以后高亮的和已选列表',[await lit(),await chips()],[['c3'],['clip c3','clip c6','clip '+added]])
 // 和上一步对比时按 Delete，只写那一步里有的；一段都没有就不写，提示按 V 回来。
 await clean();await hit(added);await key('v');await follows(last-1);await hush();await key('Delete');await until('选中的都不在这一步里时，提示',toast,/选中的片段不在这一步里，按 V 回到新的一步/);is('怎么改里写的',await p.inputValue('#cutText'),'');await key('v');await follows(last)
 await hit('c3','Control');await key('v');await follows(last-1);await key('Delete');await until('有一段在这一步里时，怎么改里写的',()=>p.inputValue('#cutText'),'把这一段删掉');note=await send();is('发出去的片段',note.clips,['c3']);await key('v');await follows(last);is('没发的那段还选着',await chips(),['clip '+added])
 // 手上调过的那一段被 Agent 删掉了，回到最新一步就不算写到一半，接着跟。
 await adjust(true);await enter('x','-0.2');here=last;last=(await asAgent('edit',{id,title:'去掉片尾那段画中画',ops:[{op:'delete',clip:added}]})).step.n;await stays('调过的那一段被删掉时',here);await click('#cutLatest');await follows(last);is('删掉的不再列出来',[await chips(),await p.isDisabled('#cutUndo')],[[],true]);await next();await follows(last)
 // 删掉的编号不再给新加的一段，原来选中的和调过的套不到它头上。右键菜单开着的时候，点中的那一段正好被删掉，就什么都不写。
 const brief=await asAgent('edit',{id,title:'片尾又加一段画中画',ops:[{op:'add_clip',path:practice('PaperMoon_V2.mp4'),track:'V2',at:10.6,duration:1,scale:.3}]}),gone=brief.results[0].id;last=brief.step.n;await follows(last);is('新加的一段另编一个号，选中的',[gone!==added,await chips()],[true,[]]);await hit(gone,'','right')
 last=(await asAgent('edit',{id,title:'又去掉它',ops:[{op:'delete',clip:gone}]})).step.n;await follows(last);await hush();await p.locator('.menu button',{hasText:'这里不要再改'}).click();await until('点中的那一段已经被删掉时，提示',toast,/已经不在这一步里了/);is('不要动里写的',await p.inputValue('#cutKeep'),'')
 passed('看旧的一步、和上一步对比时，那里没有的片段先不列，回来时片段、参数和换过的高亮都还在；在旧的一步上发别的意见不带上它们，看不出变化的不撤销；对比时按 Delete 只写那一步里有的；选着的那一段被删掉以后接着跟最新一步，新加的一段不沿用它的编号，也不会被选中；右键菜单开着时那一段被删掉，「这里不要再改」不写东西')

 // ---------- 刷新 ----------
 // 另有一个更新的剪辑工程，旧的审片页链接（#desk/）打开的是首页，回剪辑页再刷新，开着的还是这一个。有没发出去的内容时不重开页面。
 const second=await api('timeline/create',{name:'另一个剪辑工程',width:1280,height:720,fps:30}),reread=async(when,act)=>{await hush();await act();await until(when+'，提示',toast,/已重新读取/,15000);is(when+'，开着的工程',await p.inputValue('#cutProject'),id)}
 await ev(id=>history.replaceState(null,'','#desk/'+id),second.id);await p.reload();await equip();await p.waitForSelector('#bring');await click('#cut');await follows(last)
 await reread('按 F5',()=>key('F5'));await follows(last);await reread('点 ↻',()=>click('#refresh'));await follows(last)
 await hit('c3');await p.fill('#cutText','写到一半');await reread('有没发出去的内容时按 F5',()=>key('F5'));is('写好的字和选中的',[await p.inputValue('#cutText'),await chips()],['写到一半',['clip c3']]);await clean()
 passed('按 F5 或点 ↻ 重新读取以后，还是正在看的这个剪辑工程，打开过旧的审片页链接也一样；有没发出去的内容时，写好的字和选中的都留着')
 // 前一页还在读取时就点下一个页签，停在后点的那一页。前一页没收拾掉的话，读完会盖到新的一页上，或者在后台每秒报一次错，报错最后统一查。
 const page=()=>ev(()=>[document.querySelector('nav button.on')?.id,...['.room.cut','[data-edit]'].filter(s=>document.querySelector('#root '+s))])
 const hurry=async(first,slow,then,shown)=>{
  let begun;const reading=new Promise(ok=>{begun=ok}),when=`#${first} 还在读取时点 #${then}，停在`
  await p.route(slow,async r=>{begun();await wait(400);await r.continue()},{times:1})
  await click('#'+first);await reading;await click('#'+then);await until(when,page,[then,shown]);await wait(1100);is(when,await page(),[then,shown])
 }
 await hurry('cut','**/api/timeline/projects*','home','[data-edit]');await hurry('home','**/api/recent*','cut','.room.cut');await follows(last)
 passed('前一页还在读取时点下一个页签，停在后点的那一页，前一页不盖上来，也不在后台接着跑')

 // ---------- 没发出去的留着 ----------
 // 切到项目页再回来，这期间 Agent 又改了一步：还停在原来那一步、那一刻，写的、选的、画的、调过的都在，发出去记的也是那一步，发完接着跟。
 const goHome=async()=>{await click('#home');await p.waitForSelector('[data-edit]')},stashed=()=>api('state/cut-'+id),written=async()=>[await p.inputValue('#cutText'),await p.inputValue('#cutKeep')]
 const inHand=async()=>[await chips(),await tuned(),await spans(),await written()]
 await goto(8.5);await put(C);await hit('c3');await hit('c6','Control');await light('c3');await adjust(true);await enter('x','0.1');await pull(7.05,7.95);await goto(5.5);await p.fill('#cutText','这两段再慢一点');await p.fill('#cutKeep','配色')
 const mineNow=[['clip c3','clip c6','rect 1','range 0'],['c3'],[[7,8]],['这两段再慢一点','配色']];is('离开之前',await inHand(),mineNow)
 here=last;await goHome();await next();await click('#cut');await follows(here);await near(5.5);await until('回来以后',inHand,mineNow);await shows('回来以后',{'#cutLatest':true});is('高亮的那段和 ↶ 能不能点',[await lit(),await p.isDisabled('#cutUndo')],[['c3'],true])
 await goto(8.5);await until('画过的框还在那一帧，显示出来几条边',()=>amber(sides(C)),4);note=await send();is('发出去的步骤、片段、参数、时间段和几笔',[note.step,note.clips,note.wants.map(w=>[w.clip,w.set]),[note.t,note.end],note.marks.length],[here,['c3','c6'],[['c3',{x:.1}]],[7,8],1]);await follows(last)
 is('发出去以后不再存着',await stashed(),{});await goHome();await click('#cut');await follows(last);is('发过的不再回来',await inHand(),[[],[],[],['','']])
 // 各个工程分开存。关掉窗口再打开也在，这里用重新载入代替。
 const turn=async(to,steps)=>{await p.selectOption('#cutProject',to);await until('换到的工程',()=>ev(()=>location.hash),'#cut/'+to);await until('换过去以后读到了进度',()=>text('#cutState'),steps)}
 await p.fill('#cutText','第一个工程的');await turn(second.id,/共 0 步/);is('另一个工程里什么都没写',await written(),['','']);await p.fill('#cutText','第二个工程的');await turn(id,/共 \d\d 步/);await follows(last);is('换回来，还是这个工程的',await written(),['第一个工程的',''])
 await turn(second.id,/共 0 步/);is('再换过去，还是那个工程的',await written(),['第二个工程的','']);await p.fill('#cutText','');await turn(id,/共 \d\d 步/);await follows(last)
 await goto(3.5);await p.reload();await equip();await follows(last);await near(3.5);is('重新打开窗口',await written(),['第一个工程的','']);await clean();await goHome();is('自己清空了就不再存着',await stashed(),{});await click('#cut');await follows(last)
 // 还没离开就已经存下了。播着的时候浮标一直在动，不会因为它每秒都存。
 let saves=0;p.on('request',r=>{if(r.method()==='POST'&&r.url().endsWith('/api/state/cut-'+id))saves++})
 await ev(()=>document.querySelector('#film').play());await p.fill('#cutText','播着的时候写的');await until('没离开就存下的字',async()=>(await stashed()).text,'播着的时候写的');await wait(1300);is('播着的时候存了几次',saves,1);await ev(()=>document.querySelector('#film').pause());await clean()
 // 同一个工程开着两个窗口：另一个窗口里也接着写得下去，在那边发出去以后，这边没再动过就不会又存回来。
 await p.fill('#cutText','两个窗口都开着');await until('存下的字',async()=>(await stashed()).text,'两个窗口都开着');const [twin]=await Promise.all([p.waitForEvent('popup'),ev(()=>{window.open(location.href)})]);await twin.waitForFunction(()=>document.querySelector('#cutText')?.value==='两个窗口都开着'&&document.querySelector('#lanes .clip'));await twin.click('#cutSend');await until('在另一个窗口发出去以后',stashed,{});await twin.close()
 is('另一个窗口发出去的',(await notes()).at(-1).text,'两个窗口都开着');await goHome();is('这边离开以后',await stashed(),{});await click('#cut');await follows(last);is('发过的不再回来',await written(),['',''])
 // 在旧的一步上写的，回来还在旧的一步。
 await click('#cutSteps [data-step="2"]');await follows(2);await p.fill('#cutText','旧的一步上写的');await goHome();await click('#cut');await follows(2);is('在旧的一步上写的',await written(),['旧的一步上写的','']);note=await send();is('记的是旧的那一步',note.step,2);await stays('发完还看着旧的一步时',2);await click('#cutLatest');await follows(last)
 // 只选了几段、没写字的也留着，照样跟到最新一步。只点中一段不算，在时间线上单击一下就会选中。
 await hit('c3');await hit('c6','Control');await goHome();await next();await click('#cut');await follows(last);await until('只选了几段',chips,['clip c3','clip c6']);await clean();await hit('c3');await goHome();await click('#cut');await follows(last);is('只点中了一段',await chips(),[])
 // 刚点发送就切走：等它有了结果。发成了不留，没发成的还在。
 const slowly=end=>p.route('**/api/timeline/note',async r=>{await wait(300);await r[end]()},{times:1}),sentSoFar=(await notes()).length
 await slowly('continue');await p.fill('#cutText','刚发就走');await click('#cutSend');await goHome();is('发成了几条',(await notes()).length,sentSoFar+1);await click('#cut');await follows(last);is('发成了的不再回来',await written(),['',''])
 await slowly('abort');await p.fill('#cutText','没发成');await click('#cutSend');await goHome();await click('#cut');await follows(last);is('没发成的还在，意见数',[await written(),(await notes()).length],[['没发成',''],sentSoFar+1]);await clean();await hush()
 passed('没发出去的意见写着就存下了，切到别的页面、别的工程或者重新打开窗口，回来都还在，停在原来那一步、那一刻；各个工程分开存；发出去、自己清空了就不再存；刚点发送就切走，发成了的不会又冒出来')

 // ---------- 旧版本留下的意见 ----------
 const file=path.join(made.folder,'.inking','notes.json'),kept=JSON.parse(fs.readFileSync(file,'utf8')),old=[
  {text:'字幕再大一点',status:'seen',kind:'文字',t:1.5,marks:[{type:'rect',box:A}],clips:['c13'],under:['c13','c2'],scope:'check'},
  {text:'',status:'done',kind:'保留此处',t:4.5,clips:['c14'],want:{clip:'c14',set:{x:-.2},was:{x:.3}},scope:'all',also:['t3'],under:['c14'],reply:'好，c14 不动了',done:'2026-12-29T12:05:00',done_step:2}].map((x,i)=>({id:'n'+(kept.length+i+1),created:'2026-12-29T12:00:00',step:2,...x}))
 fs.writeFileSync(file,JSON.stringify([...kept,...old]));await tells('旧意见',old[0].id,'字幕再大一点','同类的也检查一下');await until('框碰到的片段也写出来',()=>said(old[0].id),/c2|PaperMoon_V1/)
 await tells('没写字的旧意见',old[1].id,'保留此处','水平位置 0.3→-0.2','勾选的同类一起改');await until('勾选的同类也写出来',()=>said(old[1].id),/t3|第三句/);is('旧意见的回复',await text(`#cutTalk .note[data-note="${old[1].id}"] .say.agent p`),'好，c14 不动了')
 await click(`#cutTalk [data-jump="${old[0].id}"]`);await follows(2);await near(1.5);await until('旧意见当时选的片段',chips,['clip c13']);await until('旧意见的框没写时间，照样显示出来几条边',()=>amber(sides(A)),4);await snap('16-旧意见')
 passed('旧版本留下的意见照常显示类型、范围、同类和想要的参数，点出处也能回到那一刻')

 // ---------- 三种窗口大小 ----------
 const fits=async state=>{for(const [width,height] of [[1920,1080],[1366,768],[1024,700]]){
  await p.setViewportSize({width,height});await wait(200);const when=`${width}×${height} ${state}，`
  // 发送按钮一直都在；展开调参数以后，写意见这一块在矮窗口里自己滚动，怎么改和不要动滚回来要能看全。
  for(const s of ['#cutSend','#cutText','#cutKeep']){if(s!=='#cutSend')await p.locator(s).scrollIntoViewIfNeeded();yes(when+s+' 应完整露在外面 '+JSON.stringify(await box(s)),await whole(s))}
  yes(when+'输入框至少两行高 '+(await box('#cutText')).height,(await box('#cutText')).height>=40)
  for(const s of ['.bar','.toolbar','.transport','.timeline>.row'])is(when+s+' 里挤出去的',await squeezed('.cut '+s),[])
  yes(when+'时间线那一行不该换行',(await box('.cut .timeline>.row')).height<46);await snap(`16-布局-${width}x${height}-${state}`)
 }}
 await clean();await click('#cutLatest');await follows(last);await hush();await fits('没选东西')
 // 选了 20 段全部列出，调参数展开，画了框，选了时间段，画面放大，0.5 倍速，Agent 暂停着：能出现的都出现。
 await p.setViewportSize({width:1440,height:900});await wait(150);await goto(1.5);await put(C);await key('Control+a');await click('#cutMore');await light('c13');await adjust(true);await pull(7.05,9.95);await wheel(-100);await click('#cutGear');await p.selectOption('#cutRate','0.5×');await key('Escape');await shows('Esc 后',{'#cutSettings':false})
 await click('#cutPause');await until('暂停以后',()=>text('#cutPause'),/继续/);await shows('都用上时',{'#cutZoom':true,'#cutLoop':true,'#cutClear':true,'#cutParams':true,'#cutReset':true});await hush();await fits('选了二十段')
 passed('1920×1080、1366×768、1024×700 三种窗口下，输入区和发送按钮都完整露在外面，顶栏、工具栏、播放条和时间线那一行没有内容被挤出去，选了 20 段、展开调参数时也一样')
})
