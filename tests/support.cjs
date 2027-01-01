const fs=require('fs'),path=require('path'),cp=require('child_process'),{chromium}=require('playwright'),assert=require('assert/strict')
// 界面测试用的测试片：12 秒无声的《纸月》，两个版本、一段局部短片和分层清单，由 make_media.py 生成。不进安装包。
const media=path.join(__dirname,'media')
const home=path.resolve(process.env.INK_HOME||'build/qa'),profile=path.join(home,'Profiles/default'),payload=path.resolve(process.env.TEST_PAYLOAD||'build/payload'),exe=path.join(payload,'runtime/python.exe'),app=path.join(payload,'app')
process.env.INK_HOME=home
// 服务端看到它就不打开资源管理器，只返回文件夹的位置。
process.env.INK_TEST='1'
const evidence=path.join(__dirname,'evidence')
fs.mkdirSync(evidence,{recursive:true})
function run(...args){return cp.execFileSync(exe,['-I','-B','-X','utf8',...args],{encoding:'utf8',cwd:app,windowsHide:true})}
function boot(){run('server.py','--quiet');return run('-c',"import sys,os;sys.path.insert(0,os.getcwd());import server;print(server.command('ticket')['url'])").trim()}
function stop(){run('server.py','--stop')}
async function use(test){
 const errors=[],remote=[],statuses=[]
 // 无界面的浏览器默认藏掉滚动条，这里照人看到的样子留着。
 const browser=await chromium.launch({channel:process.env.EDGE?'msedge':'chrome',headless:true,ignoreDefaultArgs:['--hide-scrollbars'],args:['--disable-background-networking','--disable-sync','--disable-extensions']})
 const p=await browser.newPage({viewport:{width:1440,height:900},locale:'zh-CN'})
 p.setDefaultTimeout(5200)
 p.on('pageerror',e=>{errors.push(e.message);console.error(e.stack)})
 p.on('request',r=>{if(!/^(http:\/\/127\.0\.0\.1:|blob:|data:)/.test(r.url()))remote.push(r.url())})
 p.on('response',r=>{if(r.status()>=400){statuses.push([new URL(r.url()).pathname,r.status()]);console.log(statuses.at(-1))}})
 const snap=async name=>{await p.waitForTimeout(300);await p.screenshot({path:path.join(evidence,(process.env.EDGE?'Edge-':'')+name+'.jpg'),type:'jpeg',quality:93})}
 const api=(route,data)=>p.evaluate(async([route,data])=>{let r=await fetch('/api/'+route,data?{method:'POST',headers:{'Content-Type':'application/json','X-Studio':'INK'},body:JSON.stringify(data)}:{});let o=await r.json();if(!r.ok)throw Error(o.error);return o},[route,data])
 const click=x=>p.locator(x).first().click()
 // 当作上次看的是这个工程，接着点「剪辑」就会打开它。
 const lately=id=>p.evaluate(async id=>(await import('/prefs.js')).keep({'cut.last':id}),id)
 const drag=async(sel,x,y,u,v)=>{const a=await p.locator(sel).boundingBox();await p.mouse.move(a.x+a.width*x,a.y+a.height*y);await p.mouse.down();await p.mouse.move(a.x+a.width*u,a.y+a.height*v,{steps:10});await p.mouse.up()}
 try{
  const url=boot()
  await p.goto(url)
  await p.waitForSelector('#bring')
  await test({evidence,p,snap,api,click,lately,drag,media,fs,path,assert,profile,boot,stop,home,app,url,remote,errors,statuses})
  assert.deepEqual(remote,[]);assert.deepEqual(errors,[])
 }catch(e){console.error(String(e).replace(/\/boot\/[\w-]+/g,'/boot/*'));console.log((await p.locator('body').innerText()).slice(-700));await snap('debug');process.exitCode=1}
 finally{await browser.close()}
}
module.exports={use,boot,stop}
