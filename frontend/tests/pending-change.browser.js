// 临时预览中验证待确认上下文失效。浏览器只操作本次新注册的账号。
async page => {
  const url = new URL(page.url())
  if (url.hostname !== '127.0.0.1' || ['5000', '5173', '60855'].includes(url.port)) throw Error('仅限隔离预览')
  const button = name => page.getByRole('button', {name, exact: true})
  const secret = await page.evaluate(() => crypto.randomUUID())
  await button('立即注册').click()
  await page.locator('#username').fill('核对' + Date.now())
  await page.locator('#password').fill(secret)
  await page.locator('#confirmation').fill(secret)
  await button('注册并进入工作区').click()
  async function add(title, text) {
    await button('个人资料库').click()
    await button('新增资料').click()
    await page.locator('#doc-title').fill(title)
    await page.locator('#doc-body').fill(text)
    await button('保存资料').click()
    await page.getByText('已保存《' + title + '》', {exact: false}).first().waitFor()
    await button('智能问答').click()
  }
  const input = page.getByRole('textbox', {name: '问题'})
  await add('摄影社通知', '摄影社的报名地点在银杏楼。')
  async function submit(text) {
    await input.fill(text)
    const response = page.waitForResponse(r => r.url().endsWith('/api/qa'), {timeout: 90000})
    await input.press('Control+Enter')
    const res = await response
    const {data} = await res.json()
    await page.locator('.qa .result').waitFor()
    return {data, context: res.request().postDataJSON().context}
  }
  let response
  for (let n = 0; n < 8; n++) {
    response = await submit('《摄影社通知》的邮箱是什么？')
    if (response.data.status !== 'not_ready') break
    await page.waitForTimeout(250)
  }
  if (response.data.answer || !response.data.context || response.data.citations.length) throw Error('没有待确认状态')
  await button('继续追问').click()
  await add('摄影社补充通知', '新成员到白杨楼领取资料。')
  await page.locator('.qa').getByText('资料库已更新，请重新提问。').waitFor()
  const next = await submit('《摄影社通知》的报名地点在哪？')
  if (next.context || !next.data.answer?.includes('银杏楼')) throw Error('发送了失效凭据或引用错误')
}
