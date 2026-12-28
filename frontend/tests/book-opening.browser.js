// 在未登录的首页运行。暂停书本动画，按时间点检查翻页、展开和漂浮。
async page => {
  const check = (ok, message) => { if (!ok) throw Error(message) }
  const button = name => page.getByRole('button', { name, exact: true })
  const book = page.locator('.book')
  const reducedMotion = await page.evaluate(() =>
    matchMedia('(prefers-reduced-motion: reduce)').matches ? 'reduce' : 'no-preference')
  const sample = ms => book.evaluate((el, time) => {
    const scene = el.closest('.spirit')
    const arrival = scene.querySelector('.arrival')
    const icons = scene.querySelector('.satellites')
    for (const animation of scene.getAnimations({ subtree: true })) {
      animation.pause()
      animation.currentTime = time
    }
    const matrix = node => new DOMMatrixReadOnly(getComputedStyle(node).transform)
    const fold = matrix(el.querySelector('.wing'))
    const binding = matrix(el.querySelector('.binding'))
    const pages = [...el.querySelectorAll('.turn')]
      .filter(p => Number(getComputedStyle(p).opacity) > .1)
    const bounds = el.getBoundingClientRect()
    return {
      bookWidth: bounds.width,
      bookCenter: bounds.y + bounds.height / 2,
      iconsOpacity: Number(getComputedStyle(icons).opacity),
      positions: [...icons.children].map(node => {
        const { x, y } = new DOMPoint().matrixTransform(node.getCTM())
        return { x, y }
      }),
      catOpacity: Number(getComputedStyle(arrival).opacity),
      catY: matrix(arrival).f,
      visible: pages.length,
      firstX: pages[0]?.getBoundingClientRect().x,
      width: fold.a, rotation: binding.b, y: matrix(el).f,
      x: bounds.x + bounds.width / 2,
    }
  }, ms)
  try {
    await page.emulateMedia({ reducedMotion: 'no-preference' })
    await page.setViewportSize({ width: 1043, height: 829 })
    await page.reload()
    await book.waitFor()
    const initial = await sample(200)
    const flipping = await sample(800)
    check(initial.visible === 1 && flipping.visible === 3 && flipping.firstX < initial.firstX,
      '书页翻动方向或间隔不符')
    await page.locator('#username').fill('测试输入')
    await button('立即注册').click()
    check(await page.locator('#username').inputValue() === '测试输入', '开场阻塞表单')
    check(await book.evaluate(el => el.getAnimations({ subtree: true })
      .every(a => a.playState === 'paused' && a.currentTime === 800)), '切换表单重播开场')
    await button('返回登录').click()
    const folded = await sample(1650)
    const opening = await sample(2200)
    const open = await sample(2750)
    const emerging = await sample(3250)
    check(flipping.bookWidth > open.bookWidth * 1.25 &&
      flipping.bookCenter < open.bookCenter - 100, '开场书本没有放大并移到主画面')
    check(!folded.visible && folded.rotation < -.25 && opening.rotation > 0 &&
      folded.width < .8 && opening.width > .95 && open.width === 1 && open.rotation === 0,
    '旋转展开或归位错误')
    const revealed = await sample(4350)
    const high = await sample(5100)
    check(!flipping.iconsOpacity && !emerging.iconsOpacity && !revealed.iconsOpacity &&
      revealed.catOpacity === 1 && high.iconsOpacity > .9, '问卷和问号应在猫咪浮现后出场')
    check(initial.catOpacity === 0 && opening.catOpacity === 0 &&
      open.catOpacity < .15 && emerging.catOpacity > .2 && emerging.catOpacity < .8 &&
      high.catOpacity === 1 && open.catY > emerging.catY && emerging.catY > high.catY,
    '猫咪应在书本展开后缓缓浮现')
    const next = await sample(7550)
    check(!high.visible && !next.visible && high.y < open.y - 10 &&
      Math.abs(next.y - open.y) < .1 && Math.abs(high.x - open.x) < 1, '漂浮位置发生偏移')
    const opposite = await sample(17100)
    const lap = await sample(29100)
    check(high.positions.length === 2 && high.positions.every(({ x, y }, index) =>
      Math.abs(opposite.positions[index].x - x) > 250 &&
      Math.abs(opposite.positions[index].y - y) > 100 &&
      Math.hypot(lap.positions[index].x - x, lap.positions[index].y - y) < 1),
    '问卷和问号应各自绕行一圈并回到起点')
    await page.emulateMedia({ reducedMotion: 'reduce' })
    const still = await sample(0)
    check(!still.visible && still.width === 1 && still.rotation === 0 && !still.y, '减少动态效果未生效')
    check(still.catOpacity === 1 && still.catY === 0, '静态模式下猫咪未直接显示')
    check(still.iconsOpacity === 1 && Math.abs(still.bookWidth - open.bookWidth) < 1 &&
      Math.abs(still.bookCenter - open.bookCenter) < 1, '归位后的书本与静态位置不一致')
    return ['放大翻页', '切换表单不重播', '旋转展开归位', '猫咪浮现', '问卷和问号环绕', '原位循环漂浮', '静态模式']
  } finally {
    await page.emulateMedia({ reducedMotion })
    await page.reload()
  }
}
