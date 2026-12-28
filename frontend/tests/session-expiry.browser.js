// 登录临时账号后运行。通过一次无效令牌触发服务端真实 401，结束时回到登录页。
async page => {
  if (!page.url().startsWith('http://127.0.0.1:')) throw Error('仅在本机预览运行')
  const button = name => page.getByRole('button', { name, exact: true })
  const username = await page.locator('.account span').innerText()
  if (!['demo', 'bench'].includes(username)) throw Error('需要临时验收账号')
  const bench = username === 'bench'
  if (!bench) {
    await button('我的任务').click()
    // 引用建任务后，预置任务可能已排到下一页。
    await page.getByRole('searchbox', { name: '标题关键词' }).fill('整理课程设计报告')
    await button('筛选').click()
    await page.locator('.task-row').filter({ hasText: '整理课程设计报告' }).getByText('查看详情').click()
    await button('添加来源').click()
    const picker = page.locator('.source-picker')
    await picker.getByRole('searchbox').fill('100～200字')
    await picker.getByText('检索原文').click()
    await picker.getByRole('checkbox', { name: /报告要求/ }).check()
    await picker.getByText('取消').click()
    await page.getByText('关联来源（0）').waitFor()
    await button('关闭').click()
  }
  // 之前勾选的资料来源会在导航名称后附加数量。
  await page.getByRole('navigation', { name: '工作区' })
    .getByRole('button', { name: bench ? '我的任务' : /^个人资料库/ }).click()
  const submit = button(bench ? '筛选' : '搜索资料')
  const path = bench ? '**/api/tasks?*' : '**/api/documents?*'
  await submit.waitFor()
  await page.route(path, route => route.continue({
    headers: { ...route.request().headers(), authorization: 'Bearer invalid' },
  }), { times: 1 })
  const response = page.waitForResponse(path, { timeout: 5000 })
  await submit.click()
  if ((await response).status() !== 401) throw Error('未触发 401')
  await page.getByText('登录已过期，请重新登录').waitFor({ timeout: 3000 })
  if (await page.locator('.workspace, dialog[open]').count()) throw Error('仍显示工作区')
  return { path, expired: true }
}
