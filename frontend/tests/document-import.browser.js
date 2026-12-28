// 仅在 tests.preview_sources 的一次性 demo 账号上运行。先用 import-fixtures.mjs 生成样本。
async page => {
  const check = (ok, message) => { if (!ok) throw Error(message) }
  const url = new URL(page.url())
  check(url.hostname === '127.0.0.1' && !['5000', '5173'].includes(url.port) &&
    await page.locator('.account span').innerText() === 'demo', '请在临时同源预览中验收')
  const button = name => page.getByRole('button', { name, exact: true })
  const editor = page.locator('.document-editor')
  const title = page.locator('#doc-title')
  const body = page.locator('#doc-body')
  const file = page.locator('#doc-file')
  const results = []
  const writes = []
  const record = r => {
    if (r.method() === 'POST' && r.url().endsWith('/api/documents')) writes.push(r.postDataJSON())
  }
  page.on('request', record)
  try {
    await button('个人资料库').click()
    await page.setViewportSize({ width: 1043, height: 829 })
    await button('新增资料').click()
    await title.fill('自选标题')
    await body.fill('已有草稿')
    for (const [name, message] of [['错误.docx', 'Word'], ['空白.txt', '正文'], ['旧版.doc', '.docx'],
      ['无文字.pdf', 'OCR']]) {
      await file.setInputFiles(name)
      await editor.getByRole('alert').filter({ hasText: message }).waitFor({ timeout: 5000 })
      check(await body.inputValue() === '已有草稿', '导入失败覆盖草稿')
    }
    await editor.locator('.import-file').evaluate(el => {
      const dataTransfer = new DataTransfer()
      dataTransfer.items.add(new File(['甲'], 'a.txt'))
      dataTransfer.items.add(new File(['乙'], 'b.txt'))
      el.dispatchEvent(new DragEvent('drop', { dataTransfer }))
    })
    await editor.getByRole('alert').filter({ hasText: '一次只能' }).waitFor()
    await button('取消').click()
    check(!writes.length, '预览期间不应写入资料')
    for (const [name, count, keyword, hit] of [
      ['示例.docx', 3, '现场调研', '第三周 | 现场调研'],
      ['大纲.md', 4, '数据版本', '3.14'],
      ['讲义.pdf', 2, '准备量筒', '准备量筒'],
      ['分段.txt', 5, '标准为', '2.5 米'],
    ]) {
      await button('新增资料').click()
      await file.setInputFiles(name)
      await editor.getByText('已读取', { exact: false }).waitFor({ timeout: 8000 })
      const parts = (await body.inputValue()).split('\n\n')
      check(parts.length === count && parts.every(p => [...p].length <= 480), name + ' 分段错误')
      check(await title.inputValue() === name.split('.')[0], '没有自动填写标题')
      if (name.endsWith('.pdf')) {
        await editor.getByText(/有 1 页未提取到文字/).waitFor()
        await page.screenshot({ path: 'import-pdf.png' })
      }
      if (name.endsWith('.txt')) {
        check(parts.slice(-2).join('') === '甲'.repeat(310) + '。' + '乙'.repeat(300), '长段截断')
        await page.setViewportSize({ width: 375, height: 812 })
        check(await editor.evaluate(el => el.scrollWidth <= el.clientWidth), '移动端弹窗横向溢出')
        await page.screenshot({ path: 'import-mobile.png' })
      }
      const edited = '验收' + Date.now() + name
      await title.fill(edited)
      await body.fill((await body.inputValue()) + '\n\n校对完毕')
      await editor.getByText('预计 ' + (count + 1) + ' 段', { exact: false }).waitFor()
      const saved = page.waitForResponse(r => r.request().method() === 'POST' && r.url().endsWith('/api/documents'))
      await button('保存资料').click()
      const response = await saved
      const data = (await response.json()).data
      check(response.status() === 201 && data.chunk_count === count + 1, '实际入库段数错误')
      check(Object.keys(writes.at(-1)).sort().join() === 'body,title', '只应提交标题和正文')
      await page.getByText('已保存《' + edited + '》，共' + (count + 1) + '段。').waitFor()
      const query = page.getByRole('searchbox', { name: '关键词' })
      await query.fill(keyword)
      await button('检索原文').click()
      await page.locator('.library article').filter({ hasText: edited }).getByText('定位原文').click()
      const detail = page.getByRole('dialog')
      await detail.locator('.hit').filter({ hasText: hit }).waitFor()
      await detail.getByText('校对完毕').waitFor()
      await button('关闭').click()
      results.push([name, data.chunk_count])
    }
    check(writes.length === 4, '重复保存')
    await button('新增资料').click()
    await title.fill('手动录入')
    await button('保存资料').click()
    await editor.getByRole('alert').filter({ hasText: '资料正文不能为空' }).waitFor()
    await body.fill('手动第一段\n\n手动第二段')
    await button('保存资料').click()
    await page.getByText('已保存《手动录入》，共2段。').waitFor()
    await button('新增资料').click()
    await body.fill('已有草稿')
    page.once('dialog', d => d.dismiss())
    await file.setInputFiles('大纲.md')
    check(await body.inputValue() === '已有草稿', '拒绝替换后正文丢失')
    await button('取消').click()
    return { results, manual: true, invalid: true }
  } finally {
    page.off('request', record)
  }
}
