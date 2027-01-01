// 首页和剪辑页看一眼：导入测试片，打开剪辑页。
require('./support.cjs').use(async({p,snap,api,click,media})=>{
 await snap('首页')
 const r=await api('timeline/import',{path:media,name:'纸月'})
 await p.evaluate(()=>{window.reindex=true});await click('#home');await p.locator(`[data-edit="${r.id}"] [data-open]`).first().click()
 await p.waitForFunction(()=>document.querySelector('#cutHead')?.textContent.includes('第 2 步')&&document.querySelector('#film')?.readyState>=2,null,{timeout:60000})
 console.log((await p.locator('body').innerText()).slice(0,550))
 await snap('剪辑')
})
