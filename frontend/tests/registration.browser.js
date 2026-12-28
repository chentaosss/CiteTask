// 在 preview-demo.ps1 的登录页运行，创建一个随机的临时账号。
async page => {
  if (new URL(page.url()).origin !== 'http://127.0.0.1:5173') throw Error('仅限本机开发预览')
  const check = (condition, error) => { if (!condition) throw Error(error) }
  const button = name => page.getByRole('button', { name, exact: true })
  const input = name => page.getByLabel(name, { exact: true })
  const user = input('用户名')
  const password = input('密码')
  const confirmation = input('确认密码')
  const submit = button('注册并进入工作区')
  const alert = page.getByRole('alert')
  const username = '测试同学' + Date.now()
  const secret = await page.evaluate(() => crypto.randomUUID())
  const calls = []
  function record(req) {
    if (req.method() === 'POST' && req.url().endsWith('/api/auth/register')) {
      calls.push(Object.keys(req.postDataJSON()).sort().join())
    }
  }
  const fit = async () => check(await page.evaluate(() =>
    document.documentElement.scrollWidth <= innerWidth), '页面横向溢出')
  page.on('request', record)
  try {
    await page.setViewportSize({ width: 1366, height: 768 })
    await button('立即注册').click()
    await confirmation.waitFor()
    await fit()
    await page.screenshot({ path: 'registration-desktop.png' })
    await user.fill('demo')
    await password.fill('short')
    await submit.click()
    await alert.filter({ hasText: /密码长度/ }).waitFor()
    await password.fill(secret)
    await confirmation.fill('different')
    await submit.click()
    await alert.filter({ hasText: /不一致/ }).waitFor()
    check(calls.length === 0, '无效输入发起了注册请求')
    await confirmation.fill(secret)
    await submit.click()
    await alert.filter({ hasText: /已被使用/ }).waitFor()
    await button('返回登录').click()
    check(!await confirmation.count() && !await password.inputValue(), '切换后保留了密码')
    await page.setViewportSize({ width: 375, height: 812 })
    await button('立即注册').click()
    await user.fill('')
    await fit()
    await page.screenshot({ path: 'registration-mobile.png' })
    await user.fill('  ' + username + '  ')
    await password.fill(secret)
    await confirmation.fill(secret)
    await confirmation.press('Enter')
    await page.locator('.account span').getByText(username, { exact: true }).waitFor()
    check(calls.join('|') === 'password,username|password,username', '请求次数或字段不对')
    await button('我的任务').click()
    await page.getByText(/共0条 · 已完成0条/).waitFor()
    await button('个人资料库').click()
    await page.getByText('暂无资料', { exact: true }).waitFor()
    await button('回答偏好').click()
    await page.getByText('尚未保存偏好').waitFor()
    await button('退出登录').click()
    check(await user.inputValue() === username && !await password.inputValue(), '退出后凭据状态错误')
    await password.fill(secret)
    await button('登录').click()
    await page.getByText(username, { exact: true }).waitFor()
    await fit()
    await button('退出登录').click()
    return ['校验', '重名', '切换清空密码', '注册后自动登录', '独立空工作区', '重新登录', '桌面和窄屏']
  } finally {
    page.off('request', record)
  }
}
