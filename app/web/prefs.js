// 界面上自己调过的：各块的大小、轨道高度、吸附、预览轴。存在资料库里，关掉软件再开还在。
// 不能放 localStorage：服务每次启动换一个端口，浏览器当成另一个网站，上次存的就读不到了。
import {api} from './common.js'

let all={},saving=Promise.resolve()
export const loadPrefs=async()=>{all=await api('/api/state/prefs').catch(()=>({}))}
export const pref=(key,normal)=>all[key]??normal
// some 是 {名字:值}，值给 null 就是恢复默认。一次存完再存下一次，先存的才不会盖掉后存的。
export function keep(some){
  Object.assign(all,some)
  saving=saving.then(()=>fetch('/api/state/prefs',{method:'POST',keepalive:true,headers:{'Content-Type':'application/json','X-Studio':'INK'},body:JSON.stringify(all)})).catch(()=>{})
}
