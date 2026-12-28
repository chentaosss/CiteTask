// 先运行 import-fixtures.mjs。在 tests.preview_sources --qa 的登录页执行，仅写临时新账号。
async page => {
  const url = new URL(page.url())
  const check = (ok, msg) => { if (!ok) throw Error(msg) }
  check(url.hostname === '127.0.0.1' && !['5000', '5173'].includes(url.port), '仅限临时同源预览')
  const button = name => page.getByRole('button', { name, exact: true })
  const qa = page.locator('.qa')
  const dialog = page.getByRole('dialog')
  const secret = await page.evaluate(() => crypto.randomUUID())
  await page.setViewportSize({ width: 1280, height: 820 })
  await button('立即注册').click()
  await page.locator('#username').fill('导入验收' + Date.now())
  await page.locator('#password').fill(secret)
  await page.locator('#confirmation').fill(secret)
  await button('注册并进入工作区').click()
  await button('个人资料库').click()
  const cases = [
    ['示例.docx', 3, '第三周的课程进度安排是什么？', 2, '现场调研'],
    ['大纲.md', 4, '课程大纲要求使用哪个数据版本？', 4, '3.14'],
    ['分段.txt', 5, '报告中规定的标准是多少米？', 3, '2.5'],
    ['讲义.pdf', 2, '讲义中实验要准备什么器材？', 2, '量筒'],
  ]
  const docs = []
  let total = 0
  for (const [file, count] of cases) {
    await button('新增资料').click()
    await page.locator('#doc-file').setInputFiles(file)
    await dialog.getByText('预计 ' + count + ' 段', { exact: false }).waitFor({ timeout: 12000 })
    const paragraphs = (await page.locator('#doc-body').inputValue()).split('\n\n')
    const pending = page.waitForResponse(r => r.url().endsWith('/api/documents') && r.request().method() === 'POST')
    await button('保存资料').click()
    const saved = await pending
    const { data } = await saved.json()
    check(saved.status() === 201 && data.chunk_count === count, file + ' 入库失败')
    await page.getByText('已保存《' + file.split('.')[0] + '》，共' + count + '段。').waitFor()
    docs.push({ id: data.id, paragraphs })
    total += count
  }
  await button('智能问答').click()
  const ask = async question => {
    // 每个独立场景从空白对话发起，避免继承上一份资料的范围。
    const reset = page.getByRole('button', { name: '新问题', exact: true })
    if (await reset.isVisible()) await reset.click()
    await qa.getByRole('textbox').fill(question)
    const pending = page.waitForResponse(r => r.url().endsWith('/api/qa'), { timeout: 420000 })
    await button('提问').click()
    const response = await pending
    const { data, message } = await response.json()
    check(response.ok(), message)
    await qa.locator('.result').waitFor()
    return data
  }
  const results = []
  for (const [i, [file, , question, position, fact]] of cases.entries()) {
    let data = await ask(question)
    const deadline = Date.now() + 60000
    while (data.ready < total && Date.now() < deadline) {
      await page.waitForTimeout(500)
      data = await ask(question)
    }
    check(data.ready === total && data.total === total, '向量未就绪或新账号读到其他资料')
    const hit = data.citations.findIndex(c => c.document_id === docs[i].id &&
      c.position === position && c.content === docs[i].paragraphs[position - 1])
    const ok = data.status === 'answered' && data.answer.includes(fact) && hit !== -1
    results.push([file, data.status, data.answer, data.citations.map(c => c.document_title + '/' + c.position), ok])
    if (ok) {
      await qa.locator('.source').nth(hit).click()
      await dialog.locator('.hit').filter({ hasText: fact }).waitFor()
      await button('关闭').click()
    }
  }
  const missing = await ask('实验器材的押金多少钱？')
  check(missing.status === 'insufficient' && !missing.answer && !missing.citations.length, '无依据问题错误作答')
  check(results.every(row => row.at(-1)), JSON.stringify(results))
  return { total, results, missing: missing.status }
}
