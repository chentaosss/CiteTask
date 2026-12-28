// 在 field-check 注册的临时账号中运行，检查同一事实和个人偏好放在一起的效果。
async page => {
  const url = new URL(page.url())
  if (url.hostname !== '127.0.0.1' || ['5000', '5173', '60855'].includes(url.port)) throw Error('仅限临时站点')
  const b = name => page.getByRole('button', {name, exact:true})
  await b('智能问答').click()
  const input = page.getByRole('textbox', {name:'问题'})
  const writes = []
  const watch = r => {
    if (/\/api\/memories(\/\d+)?$/.test(r.url()) && r.method() !== 'GET') writes.push(r.method())
  }
  const results = []
  page.on('request', watch)
  try {
    const pref = '我更喜欢别人称我为阿梨。'
    for (const q of ['访谈前要做哪些准备？','访谈录音前需要先取得什么同意？','北湖组在哪里签到，几点到？']) {
      for (const query of [q, q+pref, pref+q]) {
        await input.fill(query)
        const wait = path => page.waitForResponse(r => r.url().endsWith(path),{timeout:150000}).then(r=>r.json())
        const qa = wait('/api/qa')
        const suggestion = wait('/api/memories/suggest')
        await input.press('Control+Enter')
        const {data} = await qa
        if (data.ready !== 30 || data.total !== 30) throw Error('请先完成 field-check')
        const refs = data.citations.concat(data.candidates).map(r => r.document_title[0]+r.position)
        const fact = q.startsWith('北湖') ? /白鹭桥.*07:20/ : /书面同意/
        const quote = (await suggestion).data.suggestion
        if (data.status !== 'answered' || !fact.test(data.answer) ||
            !refs.includes(q.startsWith('北湖') ? '北1' : '声2')) throw Error(query+' 事实或引用缺失')
        results.push([query,data.status,data.answer,refs,quote])
      }
    }
    await b('回答偏好').click()
    await page.locator('.custom-head').getByText(/0 \/ 10/).waitFor()
    if (writes.length) throw Error('未经确认写入记忆')
    return {results, writes}
  } finally { page.off('request', watch) }
}
