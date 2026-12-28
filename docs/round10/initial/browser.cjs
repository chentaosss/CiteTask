// 在新的临时站点验证失败追问、版本、引用定位和重置。
const {chromium}=require('playwright')
const assert=require('node:assert/strict'), fs=require('node:fs'), path=require('node:path')
const url=new URL(process.argv[2])
assert(url.hostname==='127.0.0.1' && Number(url.port)>1024 && !['5173','60855','55173','5000'].includes(url.port))
async function check(){
  const browser=await chromium.launch({channel:'chrome',headless:true})
  try{
    const page=await browser.newPage({viewport:{width:1240,height:900}})
    await page.route('**/*',r=>new URL(r.request().url()).origin===url.origin?r.continue():r.abort())
    const button=name=>page.getByRole('button',{name,exact:true})
    await page.goto(url.href)
    await button('立即注册').click()
    await page.locator('#username').fill('追问验收')
    const password=require('node:crypto').randomUUID()
    for (const id of ['password','confirmation']) await page.locator('#'+id).fill(password)
    await button('注册并进入工作区').click()
    await button('个人资料库').click()
    for(const [title,body] of [['手工社2024版须知','报名地点在银杏楼。'],['手工社2025版须知','报名地点在雨花楼。']]){
      await button('新增资料').click()
      await page.locator('#doc-title').fill(title)
      await page.locator('#doc-body').fill(body)
      await button('保存资料').click()
      await page.getByText('已保存《'+title+'》',{exact:false}).first().waitFor()
    }
    await button('智能问答').click()
    const input=page.getByRole('textbox',{name:'问题'})
    const records=[]
    let context=''
    async function ask(query){
      await input.fill(query)
      const response=page.waitForResponse(r=>r.url().endsWith('/api/qa'),{timeout:150000})
      await input.press('Control+Enter')
      const resp=await response, data=(await resp.json()).data
      assert.equal(resp.request().postDataJSON().context,context)
      context=data.context
      records.push([query,data.status,data.resolved_query,data.answer,data.citations.map(r=>r.document_title)])
      console.log(records.at(-1))
      return data
    }
    const missing=await ask('《手工社2024版须知》的社团邮箱是什么？')
    assert(['needs_review','insufficient'].includes(missing.status) && context && !missing.citations.length && !missing.answer)
    await button('继续追问').click()
    const next=await ask('它的报名地点呢？')
    assert(next.answer.includes('银杏楼') && next.citations.length===1 && next.citations[0].document_title.includes('2024'))
    await page.locator('.answer').waitFor()
    await page.screenshot({path:path.join(__dirname,'recovery.png'),fullPage:true})
    await button('新问题').click()
    context=''
    await page.setViewportSize({width:390,height:844})
    const newer=await ask('报名地点在哪儿？仅引2025版。')
    assert(newer.answer.includes('雨花楼') && newer.citations.length===1 && newer.citations[0].document_title.includes('2025'))
    await page.locator('.answer').waitFor()
    assert(await page.evaluate(()=>document.documentElement.scrollWidth<=innerWidth))
    await page.screenshot({path:path.join(__dirname,'version.png'),fullPage:true})
    fs.writeFileSync(path.join(__dirname,'browser.json'),JSON.stringify(records,null,2))
  } finally {await browser.close()}
}
check().catch(e=>{console.error(e);process.exitCode=1})
