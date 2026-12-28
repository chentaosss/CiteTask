// 从 5173 的六份演示资料账号进入智能问答页。仅提问和查看引用。
async page => {
  const qa = page.locator('.qa')
  const results = []
  for (const [query, status, expected] of [
    ['《数据库实验指导》要求参考文献至少列出几篇？', 'insufficient', []],
    ['根据《评分细则》，答辩在哪个教室举行？', 'insufficient', []],
    ['材料上传截止时间是什么时候？', 'needs_review', []],
    ['数据库实验报告和课程设计报告的封面要求分别是什么？', 'answered', ['报告要求', '数据库实验指导']],
    ['期末答辩材料和数据库实验报告的提交截止时间分别是什么？', 'answered', ['期末答辩通知', '数据库实验指导']],
  ]) {
    await qa.getByRole('textbox').fill(query)
    const pending = page.waitForResponse(r => r.url().endsWith('/api/qa'), { timeout: 150000 })
    await qa.getByRole('button', { name: '提问', exact: true }).click()
    const { data } = await (await pending).json()
    await qa.locator('.result').waitFor()
    const sources = qa.locator('.source')
    const visible = expected.length || data.candidates.length
    if (data.status !== status || data.citations.length !== expected.length ||
        await sources.count() !== visible) throw Error(query)
    if (!expected.length) {
      if (data.answer || await qa.locator('.task-actions').count()) throw Error('错误绑定回答或任务')
      if (visible) await qa.getByText(/待核对的候选段落/).waitFor()
      if (query.includes('《评分细则》') && data.candidates.some(c => c.document_title !== '评分细则'))
        throw Error('候选范围越界')
    }
    for (const title of expected) {
      const i = data.citations.findIndex(r => r.document_title === title)
      if (i < 0) throw Error('漏引' + title)
      await sources.nth(i).click()
      const dialog = page.getByRole('dialog')
      await dialog.locator('.hit').filter({ hasText: data.citations[i].content }).waitFor()
      await dialog.getByRole('button', { name: '关闭' }).click()
    }
    results.push([status, expected.length])
  }
  return results
}
