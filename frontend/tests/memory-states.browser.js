// 在 memories.browser.js 结束后的偏好页运行。临时拦截当前页面的请求，最后模拟登录过期。
async page => {
  const list = '**/api/memories'
  const detail = '**/api/memories/*'
  const button = name => page.getByRole('button', { name, exact: true })
  const order = page.getByRole('article', { name: '回答顺序' })
  const alert = page.getByRole('alert')
  const check = (ok, msg) => { if (!ok) throw new Error(msg) }
  const fail = (status, message) => route =>
    route.fulfill({ status, json: { code: status, message, data: null } })
  const once = { times: 1 }
  const passed = []
  await page.getByText('已保存 2 项偏好').waitFor()
  await page.route(list, fail(500, '测试列表异常'), once)
  await button('刷新').click()
  await alert.getByText('测试列表异常').waitFor()
  check(!await page.getByRole('switch').count(), '失败后仍可操作旧数据')
  await button('刷新').click()
  await order.getByText('已启用').waitFor()
  passed.push('列表重试')

  // 只模拟一次过时的空列表，重复 POST 由真实接口拒绝。
  await page.route(list, route => route.fulfill({ json: { code: 0, data: { items: [], total: 0 } } }), once)
  await button('刷新').click()
  await button('设置回答顺序').click()
  await page.getByRole('radio', { name: /先给结论/ }).check()
  const conflict = page.waitForResponse(r => r.request().method() === 'POST' && r.url().endsWith('/api/memories'))
  await button('确认保存').click()
  check((await conflict).status() === 409, '重复新增未返回 409')
  await alert.getByText(/已存在/).waitFor()
  await order.getByText('先列待办，再给出处').waitFor()
  passed.push('重复新增与重新加载')

  await page.route(detail, fail(404, '测试详情失效'), once)
  await order.getByText('删除').click()
  await alert.getByText(/不可用/).waitFor()
  await order.getByText('已启用').waitFor()
  check(!await page.getByRole('dialog').count(), '详情失效仍弹出确认框')
  passed.push('详情失效')

  await order.getByText('编辑').click()
  const choice = page.getByRole('radio', { name: /先给结论/ })
  await choice.check()
  let pending
  await page.route(detail, route => { pending = route }, once)
  await button('确认保存').click()
  await button('正在提交…').waitFor()
  check(await button('正在提交…').isDisabled(), '重复提交未锁定')
  await page.keyboard.press('Escape')
  check(await button('取消').isDisabled(), '提交中允许关闭')
  await fail(500, '测试写入失败')(pending)
  await alert.getByText('测试写入失败').waitFor()
  check(await choice.isChecked(), '提交失败丢失选择')
  await button('取消').click()
  await order.getByText('先列待办，再给出处').waitFor()
  passed.push('提交锁定与保留草稿')

  await page.route(detail, fail(500, '测试开关失败'), once)
  await order.getByRole('switch').click()
  await alert.getByText('测试开关失败').waitFor()
  check(await order.getByRole('switch').getAttribute('aria-checked') === 'true', '开关错误翻转')
  passed.push('开关失败')

  await page.route(list, fail(401, '测试令牌过期'), once)
  await button('刷新').click()
  await page.getByText('登录已过期，请重新登录').waitFor()
  check(!await page.getByRole('article').count(), '退出后显示上一账号偏好')
  return [...passed, '登录过期']
}
