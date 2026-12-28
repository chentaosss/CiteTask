// Playwright CLI，登录 demo 后运行。仅查看页面、切换主题和填写草稿。
async page => {
  const button = name => page.getByRole('button', { name, exact: true })
  const qa = page.getByRole('textbox', {name:'问题', exact:true})
  const review = async name => {
    await page.evaluate(() => Promise.all(document.getAnimations().filter(a =>
      a.effect?.getTiming().iterations === 1 && a.effect?.getTiming().duration <= 300
    ).map(a => a.finished.catch(() => {}))))
    const fits = await page.evaluate(() => {
      const root = document.documentElement
      return root.scrollWidth <= innerWidth && [...document.querySelectorAll('dialog[open], .workspace, .rail nav')]
        .every(el => el.scrollWidth <= el.clientWidth + 1)
    })
    if (!fits) throw Error(name + ' 横向溢出')
    await page.screenshot({ path: 'desk-' + name + '.png', fullPage: true })
  }
  if (await page.locator('.account span').innerText() !== 'demo') throw Error('仅限 demo')
  await page.setViewportSize({width: 1280, height: 825})
  await button('智能问答').click()
  if (await button('切换深色模式').isVisible()) await button('切换深色模式').click()
  await review('home')
  await button('换一组').click()
  await button('报告封面需要写哪些信息？').click()
  if (await qa.inputValue() !== '报告封面需要写哪些信息？') throw Error('示例填入失败')
  await button('指定资料').click()
  const dialog = page.getByRole('dialog')
  await dialog.getByText('报告要求', { exact: true }).waitFor()
  await review('scope')
  await dialog.getByText('报告要求', { exact: true }).click()
  if (await qa.inputValue() !== '《报告要求》报告封面需要写哪些信息？') throw Error('资料标题未写入')
  await button('收起侧栏').click()
  await button('展开侧栏').click()
  await page.locator('.recent-link').first().click()
  await dialog.locator('article').first().waitFor()
  await button('关闭').click()
  await button('切换浅色模式').click()
  await button('清空').click()
  await review('light')
  await button('切换深色模式').click()
  for (const [width, height] of [[1280,825],[375,812],[768,900],[320,698]]) {
    await page.setViewportSize({width,height})
    for (const [label,code] of [['智能问答','qa'],['个人资料库','docs'],['我的任务','tasks'],['回答偏好','prefs']]){
      await button(label).click()
      if (label === '回答偏好') await button('添加记忆').waitFor()
      await review(code+width)
    }
  }
  await page.setViewportSize({width:1280,height:825})
  await button('智能问答').click()
  return '主题、导航、资料插入、最近资料、4 个宽度下的 4 个模块通过'
}
