const { chromium } = require('playwright')
const fs = require('node:fs'), path = require('node:path')
const dir = process.argv[3], local = process.argv[4]
const roster = JSON.parse(fs.readFileSync(path.join(dir, 'roster.json')))
const url = new URL(process.argv[2])
if(url.hostname!=='127.0.0.1'||['5173','60855','5000',''].includes(url.port)) throw Error('只允许隔离实例')
async function run(){
 const b = await chromium.launch({channel:'chrome',headless:true})
 try {
 const page=await b.newPage({viewport:{width:1280,height:900}})
 await page.route('**/*', route=>new URL(route.request().url()).origin===url.origin?route.continue():route.abort())
 const button=name=>page.getByRole('button',{name,exact:true})
 await page.goto(url.href)
 await button('立即注册').click()
 await page.locator('#username').fill('第十轮资料验收')
 const pw=require('node:crypto').randomUUID()
 for (let id of ['password','confirmation']) await page.locator('#'+id).fill(pw)
 await button('注册并进入工作区').click()
 await button('个人资料库').click()
 const stats=[]
 for(const f of roster){
   await button('新增资料').click()
   const start=Date.now()
   await page.locator('#doc-file').setInputFiles(path.join(local,f.file))
   const row={id:f.id}
   try{
    await page.getByText('已读取 '+f.file,{exact:false}).first().waitFor({timeout:45000})
    row.parse_ms=Date.now()-start
    row.title=await page.locator('#doc-title').inputValue()
    row.parsed_chars=(await page.locator('#doc-body').inputValue()).length
    row.note=await page.locator('.editor-form div.import-note').first().innerText()
    const saved=page.waitForResponse(r=>r.url().endsWith('/api/documents') && r.request().method()==='POST',{timeout:20000})
    await button('保存资料').click()
    const resp=await saved
    const body=await resp.json()
    if(resp.status()!==201) throw Error(body.message)
    row.document=body.data.id
    row.chunks=body.data.chunk_count
    await page.getByText('已保存《'+row.title+'》',{exact:false}).first().waitFor()
    row.total_ms=Date.now()-start
   }catch(e){
    row.error=String(e).slice(0,200)
    if(await page.locator('.editor-form').isVisible()){
      row.notice=(await page.locator('.editor-form').innerText()).slice(0,340)
      await page.keyboard.press('Escape')
    }
   }
   stats.push(row)
   console.log(row.id,row.chunks,row.parsed_chars,row.error||'')
   fs.writeFileSync(path.join(dir,'imports.json'),JSON.stringify(stats,null,2))
 }
 await page.screenshot({path:path.join(dir,'library.png')})
 } finally {await b.close()}
}
run().catch(e=>{console.error(e);process.exitCode=1})
