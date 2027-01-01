// 特化功能：通用剪辑之外、面向某一类制作流程的功能。默认关闭，开关存在本机资料库。
// 新增一项：在 PACKS 登记，给它的界面元素加 data-pack="<id>"，脚本里的分支用 enabled('<id>') 判断。
import {api} from './common.js'

// 1.0.3 及以前的「歌曲 PV 制作」已移出，代码在 v1.0.3 标签里。
export const PACKS=[]
let on={}
export const enabled=id=>on[id]===true

const rules=document.createElement('style')
document.head.append(rules)
function apply(){
  rules.textContent=PACKS.filter(p=>!enabled(p.id)).map(p=>'[data-pack="'+p.id+'"]{display:none!important}').join('\n')
}
apply()

export async function load(){
  on=await api('/api/state/features').catch(()=>({}))
  apply()
}
export async function toggle(id,value){
  const next={...on,[id]:value}
  await api('/api/state/features',next)
  on=next
  apply()
}
