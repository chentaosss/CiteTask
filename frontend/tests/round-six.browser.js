// 仅用于 tests.preview_sources --qa。浏览器开发场景与独立评测题库分开。
async page => {
  const url = new URL(page.url())
  if (url.hostname !== '127.0.0.1' || ['5000','5173','60855'].includes(url.port)) throw Error('仅限临时站点')
  const b = name => page.getByRole('button', {name, exact:true})
  const check = (ok, reason) => { if (!ok) throw Error(reason) }
  await page.setViewportSize({width:1250, height:900})
  const password = await page.evaluate(() => crypto.randomUUID())
  await b('立即注册').click()
  await page.locator('#username').fill('站点'+Date.now())
  await page.locator('#password').fill(password)
  await page.locator('#confirmation').fill(password)
  await b('注册并进入工作区').click()
  await b('个人资料库').click()
  const docs = [
    ["枫叶号列车时刻表",["枫叶号发车时间为2032年2月28日23:52。","枫叶号用时1小时。","枫叶号票价为28.6元。"]],
    ["紫荆号列车时刻表",["紫荆号发车时间为2032年3月1日00:12。","紫荆号用时90分钟。","紫荆号票价为39.5元。"]]
  ]
  let count = 0
  for (const [title, parts] of docs) {
    await b('新增资料').click()
    await page.locator('#doc-title').fill(title)
    await page.locator('#doc-body').fill(parts.join('\n\n'))
    await b('保存资料').click()
    await page.getByText('已保存《'+title+'》，共'+parts.length+'段。').waitFor()
    count += parts.length
  }
  await b('智能问答').click()
  const input = page.getByRole('textbox',{name:'问题'})
  const cases = [
    ['cost','枫叶号和紫荆号哪趟车票价更低？', ['A3','B3'], /枫叶.*低.*28.6.*39.5/],
    ['time','枫叶号与紫荆号发车时间差多少分钟？', ['A1','B1'], /1460分钟/],
    ['sum','紫荆号和枫叶号票价合计多少元？', ['A3','B3'], /68\.1元/],
    ['filter','枫叶号和紫荆号谁票价低于39.5元且用时不超过90分钟？', ['A2','A3','B2','B3'], /只有枫叶号符合/],
  ]
  const results = []
  let writes = 0
  const watch = r => {
    if (/\/api\/memories(\/\d+)?$/.test(r.url()) && r.method() !== 'GET') writes++
  }
  page.on('request',watch)
  try {
    for (const [id, query, expected, order, quote=null] of cases) {
      await input.fill(query)
      const response = path => page.waitForResponse(r=>r.url().endsWith(path),{timeout:150000}).then(r=>r.json())
      let data, suggestion
      const deadline = Date.now()+120000
      do {
        const qa = response('/api/qa')
        const analysis = response('/api/memories/suggest')
        await input.press('Control+Enter')
        data = (await qa).data
        suggestion = (await analysis).data.suggestion
        if (data.ready === count && data.total === count) break
        check(Date.now()<deadline,'向量未就绪')
        await page.waitForTimeout(500)
      } while(true)
      await page.locator('.result').waitFor()
      const refs = data.citations.map(r => {
        const i = docs.findIndex(d=>d[0]===r.document_title)
        check(i>=0 && r.content===docs[i][1][r.position-1],id+' 来源错误')
        return String.fromCharCode(65+i)+r.position
      }).sort()
      if (expected) {
        check(refs.join()===expected.join() && data.answer_mode==='derived',id+' 引用或模式错误 '+JSON.stringify(data))
        check(order.test(await page.locator('.answer').innerText()),id+' 比较结论错误')
      }
      if (quote) await page.locator('.suggestion').getByText(quote,{exact:true}).waitFor()
      check(suggestion===quote && await page.locator('.suggestion').count()===(quote?1:0),id+' 建议错误')
      await page.screenshot({path:'sixth-'+id+'.png',fullPage:true})
      results.push({id,status:data.status,refs,answer:data.answer,suggestion})
      if (quote) await b('忽略').click()
    }
    const hit = page.locator('.sources .source').first()
    await hit.click()
    await page.locator('article.hit').filter({hasText:docs[0][1][2]}).waitFor()
    await page.keyboard.press('Escape')
    await b('回答偏好').click()
    await page.locator('.custom-head').getByText(/0 \/ 10/).waitFor()
    check(!writes,'未经确认写入记忆')
    return {count,writes,results}
  } finally { page.off('request',watch) }
}
