const fs=require('node:fs'),path=require('node:path')
const {pathToFileURL}=require('node:url')
const {chromium}=require('playwright')
const cfg=JSON.parse(fs.readFileSync(0,'utf8'))
const {ui,api}=cfg
for(const x of [ui,api])if(!/^http:\/\/127\.0\.0\.1:\d+$/.test(x)||['5000','5173','60855','55173'].includes(new URL(x).port))throw Error('临时预览限定')
const root=path.resolve(__dirname,'../../frontend')
const readScript=name=>{
 const code=fs.readFileSync(path.join(root,'tests',name+'.browser.js'),'utf8')
 // 只改测试断言中绑定的本机端口，继续精确核对来源。
 return require('node:vm').runInThisContext('('+code.replaceAll('http://127.0.0.1:5173',ui)+'\n)',{filename:name})
}
async function main(){
 process.env.VITE_API_ORIGIN=api
 const vite=await import(pathToFileURL(path.join(root,'node_modules/vite/dist/node/index.js')).href)
 const server=await vite.createServer({root,server:{host:'127.0.0.1',port:Number(new URL(ui).port),strictPort:true}})
 const records={}
 let chrome
 try{
  await server.listen()
  chrome=await chromium.launch({channel:'chrome',headless:true})
  for(const name of ['registration','split','swagger']){
    const page=await chrome.newPage()
    page.setDefaultTimeout(15000)
    await page.route('**/*',r=>[ui,api].includes(new URL(r.request().url()).origin)?r.continue():r.abort())
    const button=name=>page.getByRole('button',{name,exact:true})
    const test=readScript(name)
    if(name==='swagger'){
      await page.goto(api+'/api/docs')
      await button('post /api/auth/login').click()
      await button('Try it out').click()
      await page.locator('textarea.body-param__text').fill(JSON.stringify({username:'demo',password:cfg.demo}))
      records.swagger=await test(page)
    }else{
      await page.goto(ui)
      if(name==='registration') records.registration=await test(page)
      else for(const user of ['demo','guest']){
       await page.locator('#username').fill(user)
       await page.locator('#password').fill(cfg[user])
       const reply=page.waitForResponse(r=>r.url()===api+'/api/auth/login')
       await button('登录').click()
       if(!(await reply).ok())throw Error('无法登录')
       records[user]=await test(page)
      }
    }
    console.log(name,'passed')
    await page.close()
  }
  fs.mkdirSync(path.join(__dirname,'results'),{recursive:true})
  fs.writeFileSync(path.join(__dirname,'results','split.json'),JSON.stringify(records,null,2),{flag:'wx'})
 }finally{if(chrome)await chrome.close();await server.close()}
}
main().catch(err=>{console.error(err.message.replaceAll(cfg.demo,'***').replaceAll(cfg.guest,'***').slice(0,520));process.exitCode=1})
