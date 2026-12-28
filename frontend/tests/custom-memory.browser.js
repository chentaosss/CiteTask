// 使用 tests.preview_sources --qa 的全新临时 demo，结束后重新登录并执行 custom-memory-return。
async page => {
  const url = new URL(page.url())
  if (url.hostname !== '127.0.0.1' || ['5000', '5173', '60855'].includes(url.port)) throw Error('仅限隔离预览')
  const button = name => page.getByRole('button', {name, exact:true})
  const dialog = page.getByRole('dialog')
  const input = page.getByRole('textbox', {name:'问题'})
  const writes = []
  page.on('request', r => {
    if (r.url().includes('/api/') && r.method() !== 'GET') writes.push(r.method()+new URL(r.url()).pathname)
  })
  const command = '记住，以后叫我小林，回答时分点列出'
  await input.fill(command)
  await button('确认记忆').click()
  if (await dialog.getByRole('textbox').inputValue() !== command.slice(3)) throw Error('记忆内容错误')
  await button('取消').click()
  if (writes.length || await input.inputValue() !== command) throw Error('取消写入或草稿丢失')
  await input.press('Control+Enter')
  await button('确认保存').click()
  await page.getByText(/记忆已保存/).waitFor()
  await button('回答偏好').click()
  await page.getByText(command.slice(3), {exact:true}).waitFor()
  await button('添加记忆').click()
  await dialog.getByRole('textbox').fill('提醒我核对原文后再提交')
  await button('确认保存').click()
  await page.getByText('提醒我核对原文后再提交', {exact:true}).waitFor()
  if (writes.join() !== 'POST/api/memories,POST/api/memories') throw Error(writes.join())
  await page.screenshot({path:'custom-memories.png',fullPage:true})
  await button('退出登录').click()
  return writes
}
