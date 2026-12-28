// 已登录 tests.preview_sources --qa 临时 demo，无其他自定义记忆。
async page => {
  const url = new URL(page.url())
  if (url.hostname !== '127.0.0.1' || ['5000', '5173', '60855'].includes(url.port)) throw Error('仅限隔离预览')
  const button = name => page.getByRole('button', { name, exact: true })
  const question = page.getByRole('textbox', { name: '问题' })
  const memory = '我容易忘记时间，问到截止日期时，请在最后考考我'
  const ask = async query => {
    await question.fill(query)
    const pending = page.waitForResponse(r => r.url().endsWith('/api/qa'), { timeout: 180000 })
    await question.press('Control+Enter')
    const { data } = await (await pending).json()
    if (data.status !== 'answered') throw Error(query + data.status)
    await page.locator('.qa .answer').waitFor()
    return data
  }
  await question.fill('记住，' + memory)
  await button('确认记忆').click()
  await button('确认保存').click()
  await page.getByText(/记忆已保存/).waitFor()
  const unrelated = await ask('数据库实验报告要交纸质版吗？封面要写什么？')
  if (unrelated.applied_preferences.memory_status !== 'no_match' || await page.locator('.study-note').count())
    throw Error('不应显示自测题 ' + JSON.stringify(unrelated.applied_preferences))
  const query = '中期检查的材料什么时候交？'
  const relevant = await ask(query)
  const note = relevant.applied_preferences.study_note
  if (!note || !/[?？]/.test(note) || !relevant.answer.includes('6月12日')) throw Error(JSON.stringify(relevant.applied_preferences))
  await page.locator('.study-note').getByText(note, {exact:true}).waitFor()
  if (await page.evaluate(() => document.documentElement.scrollWidth > innerWidth)) throw Error('页面溢出')
  await page.screenshot({path:'semantic-note.png', fullPage:true})
  await button('回答偏好').click()
  const item = page.locator('article.custom').filter({hasText:memory})
  await item.getByText('删除').click()
  await button('确认删除').click()
  await item.waitFor({state:'hidden'})
  await button('智能问答').click()
  const baseline = await ask(query)
  if (baseline.answer !== relevant.answer || JSON.stringify(baseline.citations) !== JSON.stringify(relevant.citations)
      || await page.locator('.study-note').count()) throw Error('删除后资料回答或引用变化，或仍有提示')
  return { answer: relevant.answer, note, citations: relevant.citations.map(c => [c.document_title, c.position]) }
}
