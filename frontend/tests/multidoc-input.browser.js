// 在项目上级目录运行。只读取已选文件的预览，取消保存。输出含私有正文，勿提交。
async page => {
  if (new URL(page.url()).hostname !== '127.0.0.1') throw Error('仅供本机复测')
  const button = name => page.getByRole('button', { name, exact: true })
  await button('个人资料库').click()
  const docs = []
  for (const file of ['《Web系统设计与开发实践》任务书.docx', '选题申报/课程设计选题设计文档.md']) {
    await button('新增资料').click()
    await page.locator('#doc-file').setInputFiles(file)
    await page.locator('span.import-note').waitFor({ timeout: 15000 })
    docs.push({
      title: await page.locator('#doc-title').inputValue(),
      body: await page.locator('#doc-body').inputValue(),
    })
    await button('取消').click()
  }
  return page.evaluate(data => {
    const bytes = new TextEncoder().encode(JSON.stringify(data))
    return 'INPUT_BEGIN' + btoa(Array.from(bytes, n => String.fromCharCode(n)).join('')) + 'INPUT_END'
  }, docs)
}
