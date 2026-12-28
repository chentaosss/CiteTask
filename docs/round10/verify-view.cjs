const {chromium}=require('playwright')
const fs=require('fs'),path=require('path'),{pathToFileURL}=require('url'),assert=require('assert').strict
async function run(){
 const b=await chromium.launch({channel:'chrome',headless:true})
 const target=pathToFileURL(path.resolve('docs/round10/逐题复核.html')).href
 try{
  const page=await b.newPage({viewport:{width:1360,height:900}})
  await page.route('**/*',r=>r.request().url()===target?r.continue():r.abort())
  page.on('pageerror',e=>console.log('error',e.message))
  await page.goto(target)
  const button=(s)=>page.getByRole('button',{name:s})
  assert.match(await page.locator('#count').innerText(),/970/)
  await button('第九轮').click()
  await page.locator('#query').fill('D14')
  assert.match(await page.locator('article').innerText(),/3.10/)
  await page.screenshot({path:'docs/round10/detail.png'})
  await button('重置').click()
  await page.locator('#filter').selectOption({label:'未通过'})
  const failures=JSON.parse(fs.readFileSync('docs/round10/summary.json'))['全部'].failures
  assert((await page.locator('#count').innerText()).includes('共 '+failures.length+' 项'))
  await page.locator('#sort').selectOption({label:'耗时从高到低'})
  await button('新题复测').click()
  for(const [buttonName,group] of [['新题复测','独立'],['追加首测','追加']]){
    await button(buttonName).click()
    const n=JSON.parse(fs.readFileSync('docs/round10/summary.json'))[group].failures.length
    assert((await page.locator('#count').innerText()).includes('共 '+n+' 项'))
  }
  await page.setViewportSize({width:390,height:844})
  assert(await page.evaluate(()=>document.documentElement.scrollWidth<=innerWidth))
  await button('重置').click()
  await button('下一页').click()
  assert.match(await page.locator('#count').innerText(),/31 – 60/)
  console.log('970 cases, failures, search, pagination, sort, mobile ok')
 }finally{await b.close()}
}
run().catch(e=>{console.error(e);process.exitCode=1})
