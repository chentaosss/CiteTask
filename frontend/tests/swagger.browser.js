// 仅用于 tests.preview_sources --qa。先展开登录接口，在 Try it out 中填好临时凭据，暂不点 Execute。
// 用 Playwright CLI 的 run-code --filename 调用。账号、密码和令牌不会作为脚本结果返回。
async page => {
  const origin = new URL(page.url()).origin
  if (new URL(origin).hostname !== '127.0.0.1') throw Error('仅限本机临时预览')
  const check = (ok, msg) => { if (!ok) throw Error(msg) }
  const button = name => page.getByRole('button', { name, exact: true })
  const execute = async (path, status) => {
    const reply = page.waitForResponse(r => r.url() === origin + path, { timeout: 125000 })
    await button('Execute').click()
    const response = await reply
    check(response.status() === status, path + ' 返回 ' + response.status())
    return (await response.json()).data
  }
  const toggle = name => button(name).click()
  const submit = async (verb, path, status) => {
    await toggle(verb + ' ' + path)
    await toggle('Try it out')
    const result = await execute(path, status)
    await toggle(verb + ' ' + path)
    return result
  }

  const login = await execute('/api/auth/login', 200)
  check(login.user.username === 'demo', '请使用临时 demo 账号')
  await toggle('post /api/auth/login')
  await toggle('Authorize')
  const modal = page.locator('.dialog-ux')
  await modal.locator('input').fill(login.access_token)
  await modal.getByRole('button', { name: 'Authorize', exact: true }).click()
  await modal.getByRole('button', { name: 'Close', exact: true }).last().click()
  const me = await submit('get', '/api/auth/me', 200)
  check(me.id === login.user.id, '身份不一致')
  const answer = await submit('post', '/api/qa', 200)
  check(answer.status === 'answered' && answer.citations[0].content.includes('100～200字'), '问答出处不符')
  await page.reload()
  await submit('get', '/api/auth/me', 401)
  return { user: me.username, status: answer.status, source: answer.citations[0].document_title,
           position: answer.citations[0].position, afterReload: 401 }
}
