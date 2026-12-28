// 在 tests.preview_sources --qa 的 demo 问答页运行，只读模拟资料。
async page => {
  const check = (ok, msg) => { if (!ok) throw Error(msg) }
  const qa = page.locator('.qa')
  const dialog = page.getByRole('dialog')
  const ask = async query => {
    // 每个独立场景从空白对话发起，避免继承上一份资料的范围。
    const reset = page.getByRole('button', { name: '新问题', exact: true })
    if (await reset.isVisible()) await reset.click()
    await qa.getByRole('textbox').fill(query)
    const pending = page.waitForResponse(r => r.url().endsWith('/api/qa'), { timeout: 420000 })
    await qa.getByRole('button', { name: '提问', exact: true }).click()
    const { data } = await (await pending).json()
    await qa.locator('.result').waitFor()
    return data
  }
  await page.setViewportSize({ width: 1280, height: 810 })
  const answer = await ask('数据库实验报告要交纸质版吗？封面要写什么？')
  check(answer.status === 'answered' && answer.citations.length === 1 &&
    answer.citations[0].document_title === '数据库实验指导' && answer.citations[0].position === 3 &&
    answer.answer.includes('纸质版') && answer.answer.includes('实验编号') &&
    !/无需|姓名|班级|学号/.test(answer.answer), '串用了其他报告的规定')
  await qa.locator('.source').click()
  await dialog.locator('.hit').getByText('实验报告以纸质版提交，封面注明实验编号。').waitFor()
  await dialog.getByRole('button', { name: '关闭' }).click()
  await page.screenshot({ path: 'scope-lab.png', fullPage: true })
  const both = await ask('课程设计报告与数据库实验报告的提交形式分别是什么？')
  check(both.status === 'answered' && both.citations.length === 2 && both.answer.includes('PDF') &&
    both.answer.includes('以纸质版提交') && (await qa.locator('.source').count()) === 2, '比较时漏掉一方')
  await page.setViewportSize({ width: 375, height: 812 })
  const review = await ask('报告要交纸质版吗？')
  check(review.status === 'needs_review' && !review.answer && !review.citations.length &&
    !await qa.locator('.task-actions').count(), '范围不清时不能绑定确定引用')
  await qa.getByText(/请指明报告类型/).waitFor()
  await page.screenshot({ path: 'scope-review.png', fullPage: true })
  await page.setViewportSize({ width: 1280, height: 810 })
  return [answer.answer, both.answer, review.status]
}
