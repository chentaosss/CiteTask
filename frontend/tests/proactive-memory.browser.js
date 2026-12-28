// 仅用于 tests.preview_sources --qa 新建的临时 demo。核对网络写入和保存后的实际列表。
async page => {
  const url = new URL(page.url())
  if (url.hostname !== '127.0.0.1' || ['5000','5173','60855'].includes(url.port)) throw Error('仅限隔离预览')
  const check = (ok, message) => { if (!ok) throw Error(message) }
  const button = name => page.getByRole('button', { name, exact:true })
  const qa = page.locator('.qa')
  const input = qa.getByRole('textbox', { name:'问题' })
  const dialog = page.getByRole('dialog')
  const suggestion = qa.locator('.suggestion')
  const writes = []
  const analyses = []
  const monitor = request => {
    const path = new URL(request.url()).pathname
    if (request.method() === 'GET') return
    if (path === '/api/memories/suggest') analyses.push(request.postDataJSON())
    else if (path.startsWith('/api/memories')) writes.push([request.method(),request.postDataJSON()?.value])
  }
  const ask = async (query, analyze=true) => {
    await input.fill(query)
    const data = part => page.waitForResponse(r => r.url().endsWith(part), {timeout:180000}).then(r=>r.json())
    const response = data('/api/qa')
    const proposal = analyze ? data('/api/memories/suggest') : null
    await input.press('Control+Enter')
    const { data: result } = await response
    check(result.status === 'answered', '问答状态为 '+result.status)
    await qa.locator('.answer').waitFor()
    if (!analyze) return result
    const value = (await proposal).data.suggestion
    check(JSON.stringify(analyses.at(-1)) === JSON.stringify({query}), '分析请求含问题以外的字段')
    if (value) await suggestion.getByText(value, {exact:true}).waitFor({timeout:3000})
    return {...result, value}
  }
  const once = '我习惯先看结论再看解释，数据库实验报告要交纸质版吗？'
  const other = '我比较喜欢分点回答。中期检查的材料什么时候交？'
  const edited = '以后叫我阿青，回答时分点列出'
  page.on('request', monitor)
  try {
    await page.setViewportSize({width:1080,height:880})
    const first = await ask(once)
    check(first.value === '我习惯先看结论再看解释', '未得到预期候选')
    await page.screenshot({path:'memory-suggestion.png', fullPage:true})
    await button('编辑并确认').click()
    check(await dialog.getByRole('textbox').inputValue() === first.value, '草稿错误')
    await dialog.getByRole('textbox').fill('取消编辑测试')
    await button('取消').click()
    await button('忽略').click()
    await suggestion.waitFor({state:'hidden'})
    await button('回答偏好').click()
    await page.getByText('还没有自定义记忆。',{exact:false}).waitFor()
    check(!writes.length,'未确认就保存了')
    const toggle = page.getByRole('checkbox',{name:'主动记忆建议'})
    await toggle.uncheck()
    await button('智能问答').click()
    const normal = await ask(other,false)
    await button('回答偏好').click()
    check(analyses.length===1, '关闭开关后仍有分析请求')
    await toggle.check()
    await button('智能问答').click()
    await page.setViewportSize({width:375,height:812})
    const second = await ask(other)
    check(second.value === '我比较喜欢分点回答', '第二条提取失败')
    check(normal.answer===second.answer && JSON.stringify(normal.citations)===JSON.stringify(second.citations), '建议影响了答案或引用')
    check(!writes.length,'建议自动写入')
    check(await page.evaluate(()=>document.documentElement.scrollWidth<=innerWidth),'横向溢出')
    await suggestion.scrollIntoViewIfNeeded()
    await page.screenshot({path:'memory-suggestion-mobile.png'})
    await button('编辑并确认').click()
    await dialog.getByRole('textbox').fill(edited)
    await button('确认保存').click()
    await button('查看记忆').waitFor()
    check(writes.length===1 && writes[0][0]==='POST' && writes[0][1]===edited, '仅允许保存确认过的内容')
    check(await qa.locator('.answer').innerText()===second.answer, '确认后丢失回答')
    await button('查看记忆').click()
    const item = page.locator('article.custom').filter({hasText:edited})
    await item.waitFor()
    check(await page.locator('article.custom').count()===1,'多余的记忆')
    await button('智能问答').click()
    const next = await ask('数据库实验报告要交纸质版吗？封面要写什么？')
    check(!next.value && next.answer.includes('阿青'), '下一轮没有应用确认后的记忆')
    return {analyses:analyses.length, confirmed:writes.length, first:first.value, second:second.value, next:next.answer}
  } finally {
    page.off('request',monitor)
  }
}
