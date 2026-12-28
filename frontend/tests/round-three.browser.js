// 在 tests.preview_sources --qa 的全新 demo 中运行，开关默认开启。
async page => {
  const url = new URL(page.url())
  if (url.hostname !== '127.0.0.1' || ['5000', '5173', '60855'].includes(url.port)) throw Error('仅限隔离预览')
  const b = name => page.getByRole('button', { name, exact: true })
  const qa = page.locator('.qa')
  const field = qa.getByRole('textbox', { name: '问题' })
  const check = (ok, message) => { if (!ok) throw Error(message) }
  let writes = 0
  const record = r => {
    if (r.method() !== 'GET' && /\/api\/memories(\/\d+)?$/.test(r.url())) writes++
  }
  const ask = async query => {
    await field.fill(query)
    const response = path => page.waitForResponse(r => r.url().endsWith(path), { timeout: 150000 }).then(r => r.json())
    const qaData = response('/api/qa')
    const analysis = response('/api/memories/suggest')
    await field.press('Control+Enter')
    const [{data}, result] = await Promise.all([qaData, analysis])
    await qa.locator('.result').waitFor()
    check(result.data.suggestion === null && !(await qa.locator('.suggestion').count()), '不应出现建议 ' + query)
    return data
  }
  page.on('request', record)
  try {
    await page.setViewportSize({width:1280, height:840})
    await b('智能问答').click()
    for (const [q, title] of [
      ['期末答辩在哪个教室？仅依据数据库实验指导作答。', '数据库实验指导'],
      ['数据库实验报告的封面要写什么？只根据评分细则回答。', '评分细则'],
      ['我习惯先看结论，限于数据库实验指导，期末答辩在哪个教室？请勿记录。', '数据库实验指导'],
    ]) {
      const data = await ask(q)
      check(data.status === 'insufficient' && !data.answer && !data.citations.length &&
        data.candidates.every(c => c.document_title === title), '资料越界 ' + q)
      check(!await qa.locator('.task-actions').count(), '出现建任务入口')
      if (q.startsWith('期末')) await page.screenshot({path:'round3-limit.png',fullPage:true})
    }
    const vetoes = ['这次不需要记住。','我不同意保存。','不必记住。','请不要记住。','请勿记录。','不用保存。']
    for (const suffix of vetoes) {
      await ask('我习惯先看结论再看解释，实验报告怎么提交？' + suffix)
      if (suffix === vetoes[0]) await page.screenshot({path:'round3-refusal.png',fullPage:true})
    }
    const penalty = await ask('《评分细则》迟交五天扣多少分？')
    check(penalty.answer_mode === 'derived' && penalty.answer.includes('扣20分') && penalty.citations.length === 1,
      '扣分上限或来源错误')
    await qa.getByText('依据原文推算').waitFor()
    await page.screenshot({path:'round3-calc.png',fullPage:true})
    const earlier = await ask('数据库实验报告和期末答辩材料哪一个先截止？')
    check(earlier.answer.includes('实验报告先截止') && earlier.citations.length === 2, '时间对比未显示')
    await b('回答偏好').click()
    await page.locator('.custom-head').getByText(/0 \/ 10/).waitFor()
    check(!writes,'出现未确认写入')
    await b('智能问答').click()
    return {limits:3, vetoes:vetoes.length, writes, calculations:2}
  } finally {
    page.off('request',record)
  }
}
