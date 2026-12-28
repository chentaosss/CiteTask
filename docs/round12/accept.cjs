const fs=require('node:fs'), path=require('node:path')
const {chromium}=require('playwright')
const {url,password,cases}=JSON.parse(fs.readFileSync(0,'utf8'))
if(!/^http:\/\/127\.0\.0\.1:\d+\/$/.test(url)||['5000','5173','60855','55173'].includes(new URL(url).port))throw Error('临时预览限定')
const out=path.join(__dirname,'browser')
fs.mkdirSync(out,{recursive:true})
const tests=path.resolve(__dirname,'../../frontend/tests')
async function login(page,user){
 await page.locator('#username').fill(user)
 await page.locator('#password').fill(password)
 await page.getByRole('button',{name:'登录',exact:true}).click()
 await page.locator('.account span').getByText(user,{exact:true}).or(page.locator('.account span').filter({hasText:user})).first().waitFor()
}
async function main(){
 const browser=await chromium.launch({channel:'chrome',headless:true})
 try{
 for(const test of cases){
  const [user,names]=(test.includes(':')?test:'demo:'+test).split(':')
  const page=await browser.newPage({viewport:{width:1366,height:820}})
  page.setDefaultTimeout(10500)
  const errors=[]
  page.on('pageerror',e=>errors.push(e.message.slice(0,200)))
  await page.route('**/*',r=>new URL(r.request().url()).origin===new URL(url).origin?r.continue():r.abort())
  await page.goto(url)
  for(const name of names.split('+')){
   if(!/^[a-z-]+$/.test(name)) throw Error(name)
   const start=Date.now(), row={name,user,ok:false}
   try{
    if(user&&!(await page.locator('.account span').count()))await login(page,user)
    const code=fs.readFileSync(path.join(tests,name+'.browser.js'),'utf8')
    const fn=require('node:vm').runInThisContext('('+code+'\n)',{filename:name})
    const result=await fn(page)
    if(['grouped','round-eight','round-six','round-five','round-four-mixed','field-check','qa','qa-states','import-qa','memory-qa'].includes(name)){
     fs.writeFileSync(path.join(out,name+'.json'),JSON.stringify(result,null,2))
    }
    if(name==='acceptance-timing'){
     fs.writeFileSync(path.join(out,'verified-timing.json'),JSON.stringify(result,null,2))
     for(const series of Object.values(result)) if(series.filter(x=>x<2000).length<19)throw Error('latency')
    }
    if(errors.length)throw Error(errors.join(' | '))
    row.ok=true
   }catch(e){
    row.error=e.message.replaceAll(password,'***').split('\n').slice(0,4).join(' ').slice(0,360)
    row.line=e.stack.split('\n').find(line=>line.includes(name+':'))?.trim()
    await page.screenshot({path:'verified-failed-'+name+'.png'}).catch(()=>{})
    process.exitCode=1
   }
   row.ms=Date.now()-start
   console.log(JSON.stringify(row))
   fs.appendFileSync(path.join(out,'verified.jsonl'),JSON.stringify(row)+'\n')
   if(!row.ok)break
  }
  await page.close()
 }
 }finally{await browser.close()}
}
main().catch(e=>{console.error(e.message);process.exitCode=1})
