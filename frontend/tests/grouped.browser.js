// 只在隔离站点上创建临时账号。逐轮检查正文、可点击的证据和前端实际发出的凭据。
async page => {
  const url = new URL(page.url())
  if (url.hostname !== '127.0.0.1' || ['5000','5173','60855','55173'].includes(url.port)) throw Error('仅限隔离站点')
  const button = name => page.getByRole('button', {name, exact: true})
  const secret = await page.evaluate(() => crypto.randomUUID())
  await button('立即注册').click()
  await page.locator('#username').fill('活动' + Date.now())
  await page.locator('#password').fill(secret)
  await page.locator('#confirmation').fill(secret)
  await button('注册并进入工作区').click()
  await button('个人资料库').click()
  const title = '海风调研计划'
  const lines = [
    '签到时间为7月12日08:15。', '签到地点在码头服务站。', '调研前需提交安全承诺书。',
    '集合时间为7月12日08:50。', '集合地点在海洋馆。', '请上传个人照片。', '调研时长为90分钟。'
  ]
  await button('新增资料').click()
  await page.locator('#doc-title').fill(title)
  await page.locator('#doc-body').fill(lines.join('\n\n'))
  await button('保存资料').click()
  await page.getByText('已保存《'+title+'》',{exact:false}).first().waitFor()
  await button('智能问答').click()
  const input = page.getByRole('textbox',{name:'问题'})
  const answers = []
  let context = ''
  for (const [query, ids] of [['《海风调研计划》时间安排是什么？',[1,4]],['地点呢？',[2,5]],['需要交哪些材料？',[3,6]]]) {
    await input.fill(query)
    const reply = page.waitForResponse(r=>r.url().endsWith('/api/qa'),{timeout:90000})
    await input.press('Control+Enter')
    const res = await reply
    const data = (await res.json()).data
    if (res.request().postDataJSON().context !== context || data.status !== 'answered' || !data.context)
      throw Error(query+' '+data.status)
    context = data.context
    await page.locator('.qa .answer').filter({hasText:lines[ids[0]-1]}).waitFor()
    if (data.citations.map(r=>r.position).join()!==ids.join() ||
        data.citations.some(r=>r.document_title!==title || r.content!==lines[r.position-1]) ||
        ids.some(i=>!data.answer.includes(lines[i-1])) || await page.locator('.qa .source').count()!==ids.length)
      throw Error(query+' 分项或引用不符')
    answers.push({query,answer:data.answer,ids})
  }
  await page.screenshot({path:'grouped.png',fullPage:true})
  return answers
}