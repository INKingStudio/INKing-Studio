// 界面上自己调过的：各块的大小、轨道高度、吸附、预览轴，还有上次看的工程、素材库的排法。存在资料库里，关掉软件再开还在。
// 不能放 localStorage：窗口都关了服务就退出，下次启动换一个端口，浏览器当成另一个网站，上次存的就读不到了。
import {api} from './common.js'

let all={},saving=Promise.resolve()
export const loadPrefs=async()=>{all=await api('/api/state/prefs').catch(()=>({}))}
export const pref=(key,normal)=>all[key]??normal
// some 是 {名字:值}，值给 null 就是恢复默认。只送改了的这几项，别的窗口刚存的不会被盖掉。一次存完再存下一次，先存的才不会盖掉后存的。
export function keep(some){
  Object.assign(all,some)
  saving=saving.then(()=>fetch('/api/state/prefs?merge=1',{method:'POST',keepalive:true,headers:{'Content-Type':'application/json','X-Studio':'INK'},body:JSON.stringify(some)})).catch(()=>{})
}
