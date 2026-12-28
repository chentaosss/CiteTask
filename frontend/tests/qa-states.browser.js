// 仅拦截本次页面的请求。最后模拟 401，页面应退出登录。
async page => {
  const panel = page.locator('.qa')
  const input = panel.getByRole('textbox', { name: '问题' })
  const button = name => page.getByRole('button', { name, exact: true })
  const check = (ok, reason) => { if (!ok) throw new Error(reason) }
  const source = {
    document_id: 123, chunk_id: 456, document_title: '模拟课程', position: 2,
    content: '请提交课设报告。'
  }
  const answer = { status: 'answered', answer_mode: 'generated', answer: '提交报告', citations: [source] }
  const base = { ready: 2, total: 2, answer: null, answer_mode: null, candidates: [], citations: [] }
  let response, delayed, calls = 0
  const path = '**/api/qa'
  const detail = '**/api/documents/123'
  const taskPath = '**/api/tasks'
  const passed = []
  const respond = async route => {
    calls++
    if (route.request().postDataJSON().query === '等待测试') {
      delayed = route
      return
    }
    await route.fulfill(response)
  }
  async function submit(data, title) {
    response = { json: { code: 0, data: { ...base, ...data }, message: '测试提示' } }
    await input.fill(data.status)
    await button('提问').click()
    await panel.getByRole('heading', { name: title }).waitFor({ timeout: 4000 })
    if (data.status !== 'answered') {
      check(!await panel.locator('.answer').count(), '显示了不可靠的回答')
      check(!await panel.getByText(/引用原文/).count(), '候选被当作引用')
    }
    passed.push(data.status)
  }
  await page.setViewportSize({ width: 375, height: 812 })
  await page.route(path, respond)
  try {
    await input.fill('等待测试')
    await input.press('Control+Enter')
    await button('停止等待').waitFor()
    await input.press('Control+Enter')
    await button('停止等待').click()
    await panel.getByText(/已停止等待/).waitFor()
    check(calls === 1 && delayed, '重复请求')
    await submit({ status: 'empty', ready: 0, total: 0 }, '资料库还是空的')
    await delayed.fulfill({ json: { data: { ...base, ...answer } } }).catch(() => {})
    await panel.getByText('资料库还是空的').waitFor()
    passed.push('cancel')
    await panel.getByRole('button', { name: '新增资料' }).click()
    await page.getByRole('dialog').getByLabel('资料正文').waitFor()
    await button('取消').click()
    await button('智能问答').click()
    await submit({ status: 'not_ready', ready: 0 }, '资料正在准备中')
    await submit({ status: 'needs_review', candidates: [source] }, '需要核对原文')
    await submit({ status: 'generation_failed', candidates: [source] }, '未能生成可靠回答')
    await panel.getByText(/待核对的候选段落/).waitFor()
    await page.route(detail, route => route.fulfill({ json: { data: {
      id: 123, title: '模拟课程', chunk_count: 1,
      chunks: [{ id: 789, position: 2, content: '更新后的正文' }]
    } } }), { times: 1 })
    await panel.locator('.source').click()
    await page.getByText(/原片段无法定位/).waitFor()
    check(!await page.locator('dialog .hit').count(), '误定位到同段号新片段')
    await button('关闭').click()
    passed.push('stale')
    await submit({ status: 'sources_changed', candidates: [source] }, '资料已变化')
    check(!await panel.locator('.source').count(), '显示了失效片段')
    await submit({ ...answer, ready: 1, answer: '<b>纯文本</b>\n' + 'A'.repeat(500),
      citations: [{ ...source, content: 'B'.repeat(1200), document_title: 'C'.repeat(200) }] }, /模型生成/)
    await panel.getByText(/未覆盖全部资料/).waitFor()
    check(!await panel.locator('b').count(), '回答被解析成 HTML')
    check(await page.evaluate(() => document.documentElement.scrollWidth <= innerWidth), '窄屏长文本溢出')
    passed.push('partial + text')
    // 模拟引用失效，只允许用户明确确认后再发起无来源请求。
    const submissions = []
    await page.route(taskPath, async route => {
      const body = route.request().postDataJSON()
      submissions.push(body.source_chunk_ids)
      if (submissions.length === 1) return route.fulfill({ status: 404, json: { code: 404 } })
      await route.fulfill({ status: 201, json: { data: { id: 101, title: body.title } } })
    })
    await button('从引用创建任务').click()
    const dialog = page.getByRole('dialog')
    await dialog.getByRole('textbox', { name: '任务标题' }).fill('模拟无来源')
    await button('确认创建').click()
    await dialog.getByText(/整项任务未保存/).waitFor()
    await dialog.getByRole('checkbox', { name: /不关联任何来源/ }).check()
    check(submissions.length === 1, '失效后自动创建了无来源任务')
    await button('确认无来源创建').click()
    await panel.getByText(/已创建「模拟无来源」，无来源/).waitFor()
    check(JSON.stringify(submissions) === '[[456],[]]', '无来源请求异常')
    passed.push('explicit unlinked task')
    response = { json: { data: { ...base, ...answer, citations: [] } } }
    await button('重新提问').click()
    await panel.getByText(/引用不完整/).waitFor()
    passed.push('invalid citations')
    for (const status of [400, 503, 500, 401]) {
      response = { status, json: { code: status, message: '请缩短问题' } }
      await input.fill('模拟' + status)
      await button('提问').click()
      if (status === 401) {
        await button('登录').waitFor()
        check(!await panel.count(), '仍显示上个账号的问答')
      } else {
        await panel.getByRole('alert').waitFor()
        check(await input.inputValue() === '模拟' + status, '问题丢失')
        if (status === 503) await button('去资料库检索原文').waitFor()
      }
      passed.push(status)
    }
    return passed
  } finally {
    await page.unroute(path, respond)
    await page.unroute(detail)
    await page.unroute(taskPath)
  }
}
