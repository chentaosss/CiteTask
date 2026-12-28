// 在全新的 --qa 预览中用 demo 登录，从智能问答首页运行。全程调用真实接口。
async page => {
  const button = name => page.getByRole('button', { name, exact: true })
  const qa = page.locator('.qa')
  const input = qa.getByRole('textbox', { name: '问题', exact: true })
  const order = page.getByRole('article', { name: '回答顺序' })
  const detail = page.getByRole('article', { name: '详略程度' })
  const check = (ok, message) => { if (!ok) throw new Error(message) }
  const results = []
  const capture = async name => {
    check(await page.evaluate(() => document.documentElement.scrollWidth <= innerWidth), '页面横向溢出')
    await page.screenshot({ path: 'memory-qa-' + name + '.png', fullPage: true })
  }
  async function ask(query, orderValue, detailValue, expected = 'answered') {
    await input.fill(query)
    const pending = page.waitForResponse(r => r.url().endsWith('/api/qa'), { timeout: 420000 })
    await input.press('Control+Enter')
    const { data } = await (await pending).json()
    await qa.locator('.result').waitFor()
    check(data.status === expected, query + ' 状态异常')
    check(data.applied_preferences.answer_order === orderValue &&
      data.applied_preferences.answer_detail === detailValue, '本轮偏好不符')
    check(await qa.locator('.preferences').count() === Number(!!(orderValue || detailValue)), '偏好提示异常')
    if (expected === 'answered') {
      check(await qa.locator('.answer').textContent() === data.answer, '正文与接口不符')
      check(await qa.locator('.source').count() === data.citations.length, '引用数量异常')
    }
    results.push([query, data.applied_preferences, data.status, data.answer])
    return data
  }
  async function save(option) {
    const dialog = page.getByRole('dialog')
    await dialog.getByRole('radio', { name: option }).check()
    await button('确认保存').click()
    await dialog.waitFor({ state: 'hidden' })
  }
  async function remove(article) {
    await article.getByText('删除').click()
    await button('确认删除').click()
    await page.getByRole('dialog').waitFor({ state: 'hidden' })
  }
  check(page.url().startsWith('http://127.0.0.1:') &&
    await page.locator('.account span').innerText() === 'demo', '请使用临时 demo 账号')
  await page.setViewportSize({ width: 1366, height: 768 })
  const query = '概要的篇幅有限制吗？'
  const initial = await ask(query)
  const verify = data => {
    check(data.answer.includes('100～200字'), '丢失摘要字数')
    check(data.citations.length === 1 && data.citations[0].position === 2 &&
      data.citations[0].chunk_id === initial.citations[0].chunk_id, '引用改变')
  }
  await button('回答偏好').click()
  await page.getByText('尚未保存偏好').waitFor()
  await button('设置回答顺序').click()
  await save(/先列待办/)
  await button('设置详略程度').click()
  await save(/简明回答/)
  await button('智能问答').click()
  check(!await qa.locator('.preferences').count(), '旧回答被重排')
  const tasks = await ask(query, 'tasks_first', 'brief')
  verify(tasks)
  check(tasks.answer.startsWith('待办') && !await qa.locator('.preview').count(), '未按简明待办展示')
  await capture('tasks')
  await qa.locator('.source').click()
  await page.getByRole('dialog').locator('.hit').getByText('第2段', { exact: true }).waitFor()
  await button('关闭').click()
  await button('从引用创建任务').click()
  await page.getByRole('dialog').getByRole('textbox', { name: '任务标题' }).waitFor()
  await button('取消').click()
  await button('回答偏好').click()
  await order.getByRole('switch').click()
  await order.getByText('已停用').waitFor()
  await detail.getByText('编辑').click()
  await save(/详细说明/)
  await button('智能问答').click()
  check(await qa.locator('.answer').textContent() === tasks.answer, '停用影响了上一次回答')
  verify(await ask(query, undefined, 'expanded'))
  await button('回答偏好').click()
  await order.getByText('编辑').click()
  await save(/先给结论/)
  await order.getByRole('switch').click()
  await order.getByText('已启用').waitFor()
  await button('智能问答').click()
  await page.setViewportSize({ width: 375, height: 812 })
  const conclusion = await ask(query, 'conclusion_first', 'expanded')
  verify(conclusion)
  check(conclusion.answer.startsWith('结论') && await qa.locator('.preview.expanded').textContent()
    === initial.citations[0].content, '未展示完整引用')
  await capture('conclusion')
  await ask('中期检查的进度摘要要写多少字？', 'conclusion_first', 'expanded')
  await qa.locator('.preview.expanded').getByText(/遗留问题/).waitFor()
  await capture('detail')
  await ask('摘要用什么字体？', undefined, undefined, 'insufficient')
  check(!await qa.locator('.task-actions').count() && await qa.locator('.preview').count() > 0,
    '候选段落状态异常')
  await button('回答偏好').click()
  await remove(order)
  await remove(detail)
  await button('智能问答').click()
  // 与初始无对话的默认输出比较。上一问涉及另一份资料，不能携带该资料的追问范围。
  await button('新问题').click()
  const restored = await ask(query)
  verify(restored)
  check(restored.answer === initial.answer, '未恢复默认回答')
  await button('我的任务').click()
  await page.getByText(/共1条 · 已完成0条/).waitFor()
  await button('智能问答').click()
  return results
}
