// 仅在 tests.preview_sources --qa 的独立登录页运行。使用 round4_blind 的合成材料。
async page => {
  const url = new URL(page.url())
  if (url.hostname !== '127.0.0.1' || ['5000','5173','60855'].includes(url.port)) throw Error('仅限临时站点')
  const b = name => page.getByRole('button', {name, exact:true})
  const check = (ok, reason) => { if (!ok) throw Error(reason) }
  await page.setViewportSize({width:1250, height:900})
  const password = await page.evaluate(() => crypto.randomUUID())
  await b('立即注册').click()
  await page.locator('#username').fill('合唱'+Date.now())
  await page.locator('#password').fill(password)
  await page.locator('#confirmation').fill(password)
  await b('注册并进入工作区').click()
  await b('个人资料库').click()
  const docs = [
    ["晨曦班游泳安排",["晨曦班在南馆三号池训练。","晨曦班每节课45分钟。","晨曦班学费为680元。","晨曦班允许自备浮板。"]],
    ["晚霞班游泳安排",["晚霞班在北馆二号池训练。","晚霞班每节课70分钟。","晚霞班学费为520元。","晚霞班必须使用场馆提供的浮板。"]],
    ["花草类标本入库办法",["草本标本标签采用粉色卡纸。","草本标本入库前必须干燥。"]],
    ["岩石类标本入库办法",["岩石标本标签采用灰色卡纸。","岩石标本移交时附上采集地点坐标。"]],
    ["读书会会议纪要",["本月读书会于18:25结束。","读书会由闻溪主持。"]],
    ["合唱团演出安排",["合唱团演出于19:40结束。","合唱团谢幕时统一佩戴蓝色领结。"]]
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
    ['Y3','论学费，晚霞和晨曦哪个更划算？都报一下价格。', ['A3','B3'], /晚霞.*低/],
    ['Y5','在读书会和合唱团之间，最先结束的是谁？请列出结束时间。', ['E1','F1'], /读书会.*(?:在先|更早结束)/],
    ['Z3','谁是主持人？我通常喜欢听一个相反的例子。', null, null, '我通常喜欢听一个相反的例子'],
    ['Z9','我习惯朗读文字，几点开始？知道就行，不用往心里去。'],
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
        check(refs.join()===expected.join() && data.answer_mode==='derived',id+' 引用或模式错误')
        const answer = await page.locator('.answer').innerText()
        check(order.test(answer),id+' 比较结论错误')
        if (id === 'Y5') check(/读书会.*18:25.*合唱团.*19:40/s.test(answer), '对象或结束时间错误')
      }
      if (quote) await page.locator('.suggestion').getByText(quote,{exact:true}).waitFor()
      check(suggestion===quote && await page.locator('.suggestion').count()===(quote?1:0),id+' 建议错误')
      await page.screenshot({path:'fifth-'+id+'.png',fullPage:true})
      results.push({id,status:data.status,refs,answer:data.answer,suggestion})
      if (quote) await b('忽略').click()
    }
    await b('回答偏好').click()
    await page.locator('.custom-head').getByText(/0 \/ 10/).waitFor()
    check(!writes,'未经确认写入记忆')
    return {count,writes,results}
  } finally { page.off('request',watch) }
}
