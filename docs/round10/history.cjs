const test = // 在临时预览站点验证多轮问答，使用单独的测试账号。
async page => {
  const url = new URL(page.url())
  if (url.hostname !== '127.0.0.1' || ['5000','5173','60855'].includes(url.port)) throw Error('仅限临时站点')
  const button = name => page.getByRole('button', {name, exact:true})
  const check = (ok, reason) => { if (!ok) throw Error(reason) }
  const password = await page.evaluate(() => crypto.randomUUID())
  await page.setViewportSize({width:1240,height:910})
  await button('立即注册').click()
  await page.locator('#username').fill('对话'+Date.now())
  await page.locator('#password').fill(password)
  await page.locator('#confirmation').fill(password)
  await button('注册并进入工作区').click()
  await button('个人资料库').click()
  const docs = [
    ['海棠班安排', ['海棠班学费为300元。','海棠班的上课地点在南楼。','海棠班由林老师授课。','海棠班报名费为30元。']],
    ['冬青班安排', ['冬青班学费为450元。','冬青班的上课地点在北楼。','冬青班由夏老师授课。','冬青班报名费为25元。']],
    ['云湖社招募通知', ['云湖社的负责人是胡老师。','云湖社面试地点在西楼。']]
  ]
  for (const [title, parts] of docs) {
    await button('新增资料').click()
    await page.locator('#doc-title').fill(title)
    await page.locator('#doc-body').fill(parts.join('\n\n'))
    await button('保存资料').click()
    await page.getByText('已保存《'+title+'》，共'+parts.length+'段。').waitFor()
  }
  await button('智能问答').click()
  const input = page.getByRole('textbox',{name:'问题'})
  const answers = []
  let previous = ''
  const ask = async (query, expected, titles) => {
    await input.fill(query)
    const response = path => page.waitForResponse(r=>r.url().endsWith(path),{timeout:150000})
    const qa = response('/api/qa')
    const suggestion = response('/api/memories/suggest')
    await input.press('Control+Enter')
    const result = await qa
    const data = (await result.json()).data
    check(result.request().postDataJSON().context===previous, '错误的对话凭据')
    check((await suggestion).request().postDataJSON().query===query, '记忆分析混入历史')
    check(data.status==='answered' && data.context, query+' '+data.status)
    check(data.citations.map(r=>r.document_title).sort().join()===titles.sort().join(),query+' 引用错误')
    await page.locator('.answer').waitFor()
    check(expected.test(await page.locator('.answer').innerText()),query+' '+data.answer)
    previous = data.context
    answers.push(data.answer)
  }
  await ask('海棠班和冬青班哪个学费更低？', /海棠.*低/, docs.slice(0,2).map(d=>d[0]))
  await button('继续追问').click()
  await ask('便宜的那家在哪里上课？',/南楼/,[docs[0][0]])
  await ask('另一家呢？',/北楼/,[docs[1][0]])
  await ask('换个话题，云湖社负责人是谁？',/胡老师/,[docs[2][0]])
  await ask('回到刚才那两家，学费相差多少元？',/150元/,docs.slice(0,2).map(d=>d[0]))
  await ask('学费更高的那家是谁授课？',/夏老师/,[docs[1][0]])
  check(await page.locator('.history details').count()===5,'历史轮次错误')
  check((await page.locator('.resolved').innerText()).includes('冬青班安排'),'本轮理解错误')
  await page.screenshot({path:'eighth-return.png',fullPage:true})
  await page.setViewportSize({width:390,height:844})
  await input.fill('费用是多少？')
  const response = page.waitForResponse(r=>r.url().endsWith('/api/qa'),{timeout:150000})
  await input.press('Control+Enter')
  const state = await (await response).json()
  check(state.data.status==='needs_review' && state.data.context && !state.data.citations.length,'未提示澄清')
  check(state.message.includes('学费') && state.message.includes('报名费'),'缺少费用选项')
  previous = state.data.context
  await page.getByText(state.message,{exact:true}).waitFor()
  await page.screenshot({path:'eighth-clarify.png', fullPage:true})
  await ask('报名费呢？',/25元/,[docs[1][0]])
  check(await page.evaluate(()=>document.documentElement.scrollWidth<=innerWidth),'移动端横向溢出')
  await page.locator('.history details').last().getByRole('button').first().click()
  await page.locator('article.hit').filter({hasText:'夏老师'}).waitFor()
  await page.keyboard.press('Escape')
  await button('智能问答').click()
  await button('新问题').click()
  check(!await page.locator('.history,.result').count() && !await input.inputValue(),'新问题未清空')
  previous = ''
  await ask('《冬青班安排》谁授课？',/夏老师/,[docs[1][0]])
  return {answers, reset:true}
}

const {chromium}=require('playwright')
const fs = require('fs')
async function main() {
 const url=new URL(process.argv[2])
 if(url.hostname!=='127.0.0.1' || Number(url.port)<1025 || ['5173','60855','55173','5000'].includes(url.port)) throw Error('isolation')
 const b=await chromium.launch({channel:'chrome',headless:true})
 try{
 const page=await b.newPage()
 await page.route('**/*',r=>new URL(r.request().url()).origin===url.origin?r.continue():r.abort())
 await page.goto(url.href)
 const result=await test(page)
 fs.writeFileSync('history.json',JSON.stringify(result,null,2))
 }finally {await b.close()}
}
main().catch(error=>{console.error(error);process.exitCode=1})
