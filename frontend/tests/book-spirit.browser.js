// 从未登录的首页运行。只检查动画和排版，无账号写入。
async page => {
  const check = (ok, reason) => { if (!ok) throw Error(reason) }
  const button = name => page.getByRole('button', { name, exact: true })
  const capture = file => page.screenshot({ path: 'spirit-' + file + '.png' })
  const form = page.locator('form.login')
  const spirit = page.locator('.spirit')
  const originalMedia = await page.evaluate(() => ({
    reducedMotion: matchMedia('(prefers-reduced-motion: reduce)').matches ? 'reduce' : 'no-preference',
    colorScheme: matchMedia('(prefers-color-scheme: dark)').matches ? 'dark' : 'light',
  }))
  const viewport = async (width, height) => {
    await page.setViewportSize({ width, height })
    const art = await spirit.boundingBox()
    const panel = await form.boundingBox()
    check(await page.evaluate(() => document.documentElement.scrollWidth <= innerWidth), '横向溢出')
    check(panel.y + panel.height <= height, width + '×' + height + ' 表单超出首屏')
    if (width > 760) {
      check(panel.x > width / 2 && art.x + art.width <= panel.x, '未左右分栏')
    } else {
      check(art.y + art.height <= panel.y + 1, '窄屏图文重叠')
    }
  }
  const movement = (element, axis, limit, sign = 1) => page.waitForFunction(
    ([selector, direction, bound, multiplier]) => {
      const style = getComputedStyle(document.querySelector(selector))
      const transform = new DOMMatrixReadOnly(style.transform)
      return (direction === 'x' ? transform.e : transform.f) * multiplier > bound
    }, [element, axis, limit, sign], { timeout: 3000 })
  // 用每只眼睛自己的眼眶作参照，整张脸跟着移动不能让这个检查通过。
  const gaze = async (x, y, axis, sign) => {
    await page.mouse.move(x, y)
    await page.waitForFunction(([axis, sign]) => {
      const eyes = [...document.querySelectorAll('.eye')]
      const center = node => {
        const box = node.getBoundingClientRect()
        return axis === 'x' ? box.x + box.width / 2 : box.y + box.height / 2
      }
      return eyes.length === 2 && eyes.every(eye => {
        const socket = center(eye.querySelector(':scope > ellipse'))
        const pupil = center(eye.querySelector('.pupil ellipse'))
        return (pupil - socket) * sign > 4
      })
    }, [axis, sign], { timeout: 3000 })
  }
  try {
    await page.emulateMedia({ reducedMotion: 'no-preference', colorScheme: 'light' })
    await button('立即注册').waitFor()
    await viewport(1043, 829)
    await page.waitForFunction(() => {
      const cat = document.querySelector('.arrival')
      return cat && !cat.getAnimations().length && getComputedStyle(cat).opacity === '1'
    }, null, { timeout: 7000 })
    await capture('login')
    await gaze(20, 375, 'x', -1)
    await movement('.flight', 'x', 40, -1)
    await gaze(995, 380, 'x', 1)
    await movement('.flight', 'x', 40)
    await movement('.face', 'x', 7)
    await gaze(312, 90, 'y', -1)
    await gaze(312, 770, 'y', 1)
    await page.mouse.click(312, 365)
    await page.waitForFunction(() => document.querySelector('.hearts g')?.getAnimations()[0]?.currentTime > 320,
      null, { timeout: 2000 })
    await capture('happy')
    await page.locator('.hearts').waitFor({ state: 'detached', timeout: 2000 })
    await page.locator('#password').focus()
    await movement('.paws .left', 'y', 64, -1)
    await movement('.paws .right', 'y', 64, -1)
    await page.waitForFunction(() => document.getAnimations().every(a => !(a instanceof CSSTransition)))
    await capture('password')
    await page.locator('#username').focus()
    await movement('.paws .left', 'y', -1)
    await viewport(1440, 720)
    await button('立即注册').click()
    await page.locator('#confirmation').focus()
    await movement('.paws .left', 'y', 64, -1)
    for (const [width, height] of [[1440, 720], [1043, 829], [768, 768], [375, 812], [375, 667]]) {
      await viewport(width, height)
    }
    await capture('short')
    await page.emulateMedia({ reducedMotion: 'reduce', colorScheme: 'dark' })
    await button('返回登录').click()
    await viewport(1043, 829)
    await page.mouse.move(450, 280)
    check(await spirit.evaluate(el => el.getAnimations({ subtree: true }).length === 0 &&
      getComputedStyle(el.querySelector('.flight')).transform === 'matrix(1, 0, 0, 1, 0, 0)'),
    '减少动态效果未生效')
    await capture('dark')
    return ['桌面和手机', '双眼四向跟随', '摸头回应', '密码和确认密码遮眼', '离开输入框恢复', '减少动态效果']
  } finally {
    await page.emulateMedia(originalMedia)
  }
}
