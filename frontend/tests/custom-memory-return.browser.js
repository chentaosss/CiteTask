// custom-memory.browser.js 退出后，重新登录同一临时账号。
async page=>{
  const url = new URL(page.url())
  if (url.hostname !== '127.0.0.1' || ['5000', '5173', '60855'].includes(url.port)) throw Error('仅限隔离预览')
  const button = name => page.getByRole('button', {name, exact:true})
  const qa=page.locator('.qa')
  const ask=async()=>{
    const question = qa.getByRole('textbox',{name:'问题'})
    await question.fill('数据库实验报告要交纸质版吗？封面要写什么？')
    const pending = page.waitForResponse(r=>r.url().endsWith('/api/qa'), {timeout:150000})
    await question.press('Control+Enter')
    const {data}=await (await pending).json()
    if (data.status!=='answered' || data.citations.length!==1 ||
        data.citations[0].document_title!=='数据库实验指导' || data.citations[0].position!==3 ||
        !data.answer.includes('实验编号')) throw Error('事实或引用变化')
    return data.answer
  }
  const first=await ask()
  if(!first.includes('小林') || !first.includes('•')) throw Error('重登后未应用记忆')
  await qa.getByText('核对原文后再提交').waitFor()
  await page.screenshot({path:'custom-answer.png', fullPage:true})
  await button('回答偏好').click()
  await page.setViewportSize({width:375,height:812})
  const row=page.locator('article.custom').filter({hasText:'小林'})
  await row.getByRole('switch').click()
  await row.getByText('已停用').waitFor()
  await row.getByText('编辑').click()
  const dialog=page.getByRole('dialog')
  await dialog.getByRole('textbox').fill('以后叫我小青，用编号分步骤回答')
  await button('确认保存').click()
  const edited=page.locator('article.custom').filter({hasText:'小青'})
  await edited.getByText('已停用').waitFor()
  if(await page.evaluate(()=>document.documentElement.scrollWidth>innerWidth))throw Error('页面溢出')
  await page.screenshot({path:'custom-mobile.png',fullPage:true})
  await button('智能问答').click()
  const paused=await ask()
  if(/小林|小青|•/.test(paused)) throw Error('停用未生效')
  await button('回答偏好').click()
  await edited.getByRole('switch').click()
  await edited.getByText('已启用').waitFor()
  await button('智能问答').click()
  const enabled=await ask()
  if(!enabled.includes('小青') || !enabled.includes('1.')) throw Error('重新启用未生效')
  await button('回答偏好').click()
  for(const text of ['小青','核对原文后再提交']){
    const item=page.locator('article.custom').filter({hasText:text})
    await item.getByText('删除').click()
    await button('确认删除').click()
    await item.waitFor({state:'hidden'})
  }
  await button('智能问答').click()
  const last=await ask()
  if(last!==paused || await qa.locator('.personal').count()) throw Error('删除后仍生效')
  return [first,paused,enabled,last]
}
