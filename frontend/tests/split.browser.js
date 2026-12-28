// 仅用于 tests.preview_split 刚启动的临时环境。demo 与 guest 登录后各执行一次。
async page => {
  const check = (ok, message) => { if (!ok) throw new Error(message) }
  const origin = new URL(page.url()).origin
  const account = await page.locator('.account span').innerText()
  check(origin === 'http://127.0.0.1:5173' && ['demo', 'guest'].includes(account), '请使用临时开发预览')
  const demo = account === 'demo'
  const button = name => page.getByRole('button', { name, exact: true })
  const order = page.getByRole('article', { name: '回答顺序' })
  const dialog = page.getByRole('dialog')
  const requests = []
  const record = response => {
    const url = new URL(response.url())
    if (url.pathname.startsWith('/api/')) {
      requests.push({
        method: response.request().method(), path: url.pathname, status: response.status(),
        api: url.origin, allowed: response.headers()['access-control-allow-origin'],
      })
    }
  }
  page.on('response', record)
  try {
    await page.setViewportSize(demo ? { width: 1366, height: 768 } : { width: 375, height: 812 })
    await button('我的任务').click()
    await page.getByText(demo ? /共1条 · 已完成0条/ : /共0条 · 已完成0条/).waitFor()
    await button('回答偏好').click()
    await page.getByText('尚未保存偏好').waitFor()
    await button('设置回答顺序').click()
    await dialog.getByRole('radio', { name: /先列待办/ }).check()
    await button('确认保存').click()
    await order.getByText('已启用').waitFor()
    await order.getByRole('switch').click()
    await order.getByText('已停用').waitFor()
    await order.getByRole('switch').click()
    await order.getByText('已启用').waitFor()
    await button('智能问答').click()
    // 无资料的账号显示导入入口，不显示有资料时的示例题。
    if (demo) await button('概要的篇幅有限制吗？').click()
    else await page.getByRole('textbox', {name:'问题', exact:true}).fill('概要的篇幅有限制吗？')
    const pending = page.waitForResponse(r => r.url().endsWith('/api/qa'), { timeout: 420000 })
    await button('提问').click()
    const { data } = await (await pending).json()
    const qa = page.locator('.qa')
    await qa.locator('.result').waitFor()
    if (demo) {
      check(data.status === 'answered' && data.total === 30 && data.citations.length === 1 &&
        data.citations[0].position === 2 && data.answer.includes('100～200字') &&
        data.applied_preferences.answer_order === 'tasks_first', 'demo 回答异常')
      await qa.locator('.source').click()
      await dialog.locator('.hit').getByText('第2段', { exact: true }).waitFor()
      await button('关闭').click()
    } else {
      check(data.status === 'empty' && data.total === 0 && !data.answer &&
        !data.candidates.length && !data.citations.length, 'guest 不应读到其他账号资料')
    }
    await button('回答偏好').click()
    await order.getByText('删除').click()
    await button('确认删除').click()
    await page.getByText('尚未保存偏好').waitFor()
    check(requests.length > 0 && new Set(requests.map(r => r.api)).size === 1 &&
      requests.every(r => r.api !== origin && r.allowed === origin && r.status < 400), '未直连同一跨域 API')
    for (const method of ['GET', 'POST', 'PUT', 'DELETE']) {
      check(requests.some(r => r.method === method), '缺少方法 ' + method)
    }
    await button('退出登录').click()
    return { account, status: data.status, total: data.total, requests }
  } finally {
    page.off('response', record)
  }
}
