// 退出得干不干净：关掉窗口后本机服务自己结束；还有别的窗口、刷新网页、Agent 刚用过时留着；
// 点「退出」后，正在等意见的 Agent 不会把它再拉起来。三组用各自的资料库，同时跑。
const fs=require('fs'),path=require('path'),cp=require('child_process'),assert=require('assert/strict'),{chromium}=require('playwright')
const payload=path.resolve(process.env.TEST_PAYLOAD||'build/payload'),exe=path.join(payload,'runtime/python.exe'),app=path.join(payload,'app')
const base=path.resolve(process.env.INK_HOME||'build/qa-exit')
const wait=ms=>new Promise(r=>setTimeout(r,ms)),passed=text=>console.log('PASS '+text)
const alive=pid=>{try{process.kill(pid,0);return true}catch{return false}}

function studio(name){
 const home=path.join(base,name),file=path.join(home,'Profiles/default/running.json'),env={...process.env,INK_HOME:home,INK_TEST:'1'}
 const python=(...args)=>cp.spawn(exe,['-I','-B','-X','utf8',...args],{cwd:app,env,windowsHide:true,stdio:['ignore','pipe','ignore']})
 const info=()=>{try{return JSON.parse(fs.readFileSync(file,'utf8'))}catch{return null}}
 return {
  info,
  // 直接起服务，不经过启动器：启动器多要一个入口来确认服务起来了，它过期之前服务不会走。
  async start(){python('server.py','--serve');for(let i=0;i<300&&!info();i++)await wait(100);return info().pid},
  async open(browser){
   const r=info(),p=await browser.newPage(),t=await fetch('http://127.0.0.1:'+r.port+'/api/ticket',{method:'POST',headers:{'Content-Type':'application/json','X-Studio':'INK','X-Local':r.secret},body:'{}'})
   await p.goto((await t.json()).url);await p.waitForSelector('#bring');return p
  },
  agent:(...args)=>new Promise(done=>{const c=python('agent.py',...args);let out='';c.stdout.on('data',d=>out+=d);c.on('close',code=>done({code,out:out.trim()}))}),
  // 进程结束用了几秒，到时候还在就是 null。
  async gone(pid,seconds){const began=Date.now();while(Date.now()-began<seconds*1000){if(!alive(pid))return (Date.now()-began)/1000;await wait(50)}return null},
  stop(){cp.execFileSync(exe,['-I','-B','-X','utf8','server.py','--stop'],{cwd:app,env,windowsHide:true})}
 }
}

async function windows(browser){
 const s=studio('window'),pid=await s.start(),a=await s.open(browser),b=await s.open(browser)
 await a.close();await wait(13000)
 assert.equal(s.info()?.pid,pid);passed('开着两个窗口，关掉一个，服务留着')
 for(let i=0;i<3;i++){await b.reload();await b.waitForSelector('#bring');await wait(700)}
 assert.equal(s.info()?.pid,pid);passed('刷新网页，服务留着')
 await b.close();const took=await s.gone(pid,30)
 assert(took!==null&&took>7,'关掉最后一个窗口后 '+took+' 秒');assert.equal(s.info(),null)
 passed(`关掉最后一个窗口，${took.toFixed(1)} 秒后服务自己结束，运行记录也删了`)
}

async function working(browser){
 const s=studio('agent'),pid=await s.start(),p=await s.open(browser),first=await s.agent('notes')
 assert.equal(first.code,0);await p.close();await wait(15000)
 assert.equal(s.info()?.pid,pid);passed('Agent 刚用过，关掉窗口后服务留着，它能接着剪')
 process.kill(pid);assert(await s.gone(pid,10)!==null);assert(s.info())
 const again=await s.agent('notes');assert.equal(again.code,0,again.out);assert.notEqual(s.info().pid,pid)
 passed('服务被强行结束过，运行记录还留着，Agent 再用时照样能启动它')
 s.stop()
}

async function leaving(browser){
 const s=studio('exit'),pid=await s.start(),p=await s.open(browser),waiting=s.agent('notes','wait=40')
 await p.locator('.gLamp.on').waitFor();await wait(1000);await p.locator('#manual').click();await p.locator('#cExit').click()
 assert(await s.gone(pid,10)!==null);const r=await waiting
 assert.equal(r.code,0);assert.match(r.out,/已经退出，不用再等意见/);await wait(2500);assert.equal(s.info(),null)
 passed('点「退出」时 Agent 正在等意见：它马上停下，没有把服务拉起来')
 const began=Date.now(),late=await s.agent('notes','wait=40')
 assert(Date.now()-began<8000);assert.match(late.out,/没有开着/);assert.equal(s.info(),null)
 passed('软件没开着时，等意见的调用马上返回，也不启动服务')
}

(async()=>{
 const browser=await chromium.launch({channel:process.env.EDGE?'msedge':'chrome',headless:true,args:['--disable-background-networking','--disable-sync','--disable-extensions']})
 for(const r of await Promise.allSettled([windows(browser),working(browser),leaving(browser)]))if(r.status==='rejected'){console.error('FAIL '+r.reason.stack);process.exitCode=1}
 await browser.close()
 for(const name of ['window','agent','exit'])studio(name).stop()
})()
