// 接入 Agent：新手引导的三步、复制给 Agent 的通用提示词、接入状态。首页、剪辑页空着时和「接入 Agent」对话框共用。
import {$,$$,api,esc,toast,dialog,markdown} from './common.js'

let info=null
export const agent=()=>info
export const setAgent=next=>{info={...info,...next}}
export async function loadAgent(){info={...info,...await api('/api/agent')};return info}

// 只有一份，不分是哪家的 Agent：能运行命令就能接入，不用配置。
export const promptText=()=>`帮我接入这台电脑上的视频剪辑软件 INKing Studio。以后我说想剪什么，由你操作它来剪，我在软件里看每一步、提意见。

1. 在终端运行下面这条命令。它会登记接入，并输出全部用法和剪辑规则，请完整读完：

${info.shell} start

这是 PowerShell 的写法。在 Git Bash 或 cmd 里去掉开头的 &。
2. 不用安装别的东西，也不用改配置。命令被沙箱或权限拦住时，向我申请在本机运行的权限。输出是乱码时，先运行 [Console]::OutputEncoding = [Text.Encoding]::UTF8，再重新运行。
3. 接入后先不要开始剪。告诉我已经接入，再问我：素材在哪个文件夹，想剪成什么样的片子，大概多长，横屏还是竖屏。`

const ago=s=>s<90?'刚刚还在用':s<3600?Math.round(s/60)+' 分钟前用过':s<86400?Math.round(s/3600)+' 小时前用过':Math.round(s/86400)+' 天前用过'
export const agentState=()=>info?.connected?'Agent 已接入，'+ago(info.idle):'还没有接入 Agent'
const lamp=(short=false)=>`<p class="gLamp${info.connected?' on':''}" role="status"><i></i>${info.connected?esc(short?ago(info.idle):agentState()):'等待接入。Agent 运行完命令，这里会自动变成「已接入」。'}</p>`
const connectBody=()=>`<p>复制下面的提示词，发给你的 AI 助手。它会接入软件，再问你想剪什么。</p>
  <button class="primary gCopy" data-copyprompt>复制接入提示词</button>
  ${lamp()}
  <details class="gPrompt"><summary>看看提示词写了什么</summary><pre>${esc(promptText())}</pre></details>
  <p class="muted">AI 助手需要能在这台电脑上运行命令，比如 Cindy、Claude Code、Codex、Cursor。</p>`

// 三步引导。done 是已经做完的那一步。
export function guide(){
  const on=info.connected
  return `<section class="guide" aria-label="开始使用">
   <article class="gStep ${on?'done':'now'}"><b>${on?'✓':'1'}</b><div><h2>${on?'Agent 已接入':'接入你的 AI 助手（Agent）'}</h2>
    ${on?`${lamp(true)}<p class="muted">换一个新对话，或换一个 AI 助手时，把提示词再发一次就能接着用。</p><button data-copyprompt>再复制一次提示词</button>`:connectBody()}</div></article>
   <article class="gStep ${on?'now':''}"><b>2</b><div><h2>告诉它想剪什么</h2>
    <p>${on?'回到你的 AI 助手，告诉它：':'接入后，在 AI 助手里告诉它：'}</p>
    <ul><li>素材在哪个文件夹</li><li>想要什么样的片子</li><li>大概多长，横屏还是竖屏</li></ul></div></article>
   <article class="gStep"><b>3</b><div><h2>看着它剪，不对就指出来</h2>
    <p>它开始剪以后，这个窗口会自动跳到「剪辑」页，每改一步都能马上看到。哪里不满意，就停在那里圈出来写一句，它会接着改。</p></div></article></section>`
}
async function copy(b,text){
  await navigator.clipboard.writeText(text)
  const old=b.textContent
  b.textContent='已复制，去粘贴给你的 AI 助手';clearTimeout(b.timer)
  b.timer=setTimeout(()=>b.textContent=old,4000)
}
export function bindGuide(root){
  $$('[data-copyprompt]',root).forEach(b=>b.onclick=()=>copy(b,promptText()).catch(()=>toast('没能复制，请展开提示词手动选中复制')))
  $$('[data-copy]',root).forEach(b=>b.onclick=()=>copy(b,b.dataset.copy).catch(()=>toast('没能复制，请手动选中复制')))
}

// 「接入 Agent」对话框。接入状态变了会原地更新。
let box=null
export async function agentSetup(){
  await loadAgent()
  const d=box=dialog('接入 Agent',`<div class="gConnect">${connectBody()}</div>
  <details><summary>用 MCP 接入（可选）</summary><p class="muted">把这段合并到 AI 助手的 MCP 配置里。</p><pre>${esc(JSON.stringify({mcpServers:{inking:info.mcp}},null,2))}</pre><button data-copy="${esc(JSON.stringify({mcpServers:{inking:info.mcp}},null,2))}">复制 MCP 配置</button></details>
  <p><button id="agentGuide">看 Agent 剪辑指南</button></p>`,'cForm cAgent')
  d.addEventListener('close',()=>{if(box===d)box=null})
  bindGuide(d)
  $('#agentGuide',d).onclick=async()=>{const r=await api('/api/help?doc=agent');dialog('Agent 剪辑指南',markdown(r.text),'cForm cHelp')}
}

// 一直等着接入状态变化。Agent 要打开某个工程时，show 返回 true 表示这个窗口接下了。
export async function follow({changed,show}){
  for(let n=info?.n??-1;;){
    try{
      const next=await api('/api/agent/watch?n='+n)
      const was=JSON.stringify([info?.connected,info?.busy])
      n=next.n;setAgent(next)
      const lampNow=box&&$('.gLamp',box)
      if(lampNow)lampNow.outerHTML=lamp()
      if(next.show&&show.ready()&&(await api('/api/agent/shown',{n:next.show.n})).ok){box?.close();show.go(next.show.id)}
      else if(was!==JSON.stringify([info.connected,info.busy]))changed()
    }catch{await new Promise(r=>setTimeout(r,2500))}
  }
}
