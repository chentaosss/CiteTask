// 登录 tests.preview_sources --acceptance 的 bench 后运行。各预热一次，计时不含输入。
async page => {
  const button = name => page.getByRole('button', { name, exact: true })
  const check = (ok, reason) => { if (!ok) throw Error(reason) }
  check(await page.locator('.account span').innerText() === 'bench', '需要计时账号')
  await page.setViewportSize({ width: 1366, height: 768 })
  const samples = { keyword: [], filter: [], progress: [] }
  async function measure(key, submit, path, visible) {
    const pending = page.waitForResponse(path, { timeout: 10000 })
    const start = await page.evaluate(() => performance.now())
    await button(submit).click()
    const response = await pending
    await response.finished()
    await visible.waitFor({ timeout: 10000 })
    const end = await page.evaluate(() => new Promise(resolve =>
      requestAnimationFrame(() => requestAnimationFrame(() => resolve(performance.now())))))
    const { data } = await response.json()
    check(response.ok() && data.total === (key === 'progress' ? 200 : 1), key + ' 数据异常')
    if (key === 'progress') check(data.completed === 50 && data.completion_rate === 25, '统计错误')
    samples[key].push(Math.round(end - start))
  }
  await button('个人资料库').click()
  await page.getByText(/共 100 份资料/).waitFor()
  for (let i = 1; i <= 21; i++) {
    const q = '第' + i + '组的摘要字数'
    await page.getByRole('searchbox', { name: '关键词', exact: true }).fill(q)
    await measure('keyword', '检索原文', '**/api/search?*', page.locator('article .content').filter({ hasText: q }))
  }
  await button('我的任务').click()
  const progress = page.getByText('完成率25%', { exact: true })
  await progress.waitFor()
  for (let i = 1; i <= 21; i++) {
    const title = '计时任务' + String(i).padStart(3, '0')
    await page.locator('#filter-keyword').fill(title)
    await measure('filter', '筛选', '**/api/tasks?*', page.getByText(title, { exact: true }))
  }
  for (let i = 1; i <= 21; i++) {
    await measure('progress', '刷新', '**/api/stats/tasks', progress)
  }
  for (const series of Object.values(samples)) series.shift()
  return samples
}
