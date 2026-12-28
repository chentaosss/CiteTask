// 在未登录的首页运行。逐层检查云朵的移动范围和星光的明暗变化。
async page => {
  const original = await page.evaluate(() => ({
    reducedMotion: matchMedia('(prefers-reduced-motion: reduce)').matches ? 'reduce' : 'no-preference',
    colorScheme: matchMedia('(prefers-color-scheme: dark)').matches ? 'dark' : 'light',
  }))
  const sky = page.locator('.sky')
  try {
    await page.emulateMedia({ reducedMotion: 'no-preference', colorScheme: 'light' })
    await sky.waitFor()
    for (const [width, height] of [[1043, 829], [2560, 1440], [375, 812]]) {
      await page.setViewportSize({ width, height })
      await sky.evaluate(el => {
        const clouds = [...el.querySelectorAll('.clouds path')]
        const bounds = el.getBoundingClientRect()
        const speeds = clouds.map(cloud => {
          const [drift, lift] = cloud.getAnimations()
          const timing = drift.effect.getTiming()
          const top = lift.effect.getTiming()
          drift.pause()
          lift.pause()
          // 动画使用负延迟错开起点，选择后续周期，避免把时间设在播放前。
          lift.currentTime = top.delay + 3 * top.duration
          const positions = [2, 3].map(end => {
            drift.currentTime = timing.delay + timing.duration * end
            const box = cloud.getBoundingClientRect()
            if (box.left > bounds.left || box.right < bounds.right || box.bottom < bounds.bottom) {
              throw Error('云层边缘露出')
            }
            return box.x
          })
          return (positions[1] - positions[0]) / timing.duration
        })
        if (!(speeds[2] > speeds[1] && speeds[1] > speeds[0] && speeds[0] > 0)) {
          throw Error('云层未按远慢近快的顺序飘动')
        }
        const stars = [...el.querySelectorAll('.star')].filter(s => s.getAnimations().length)
        const delays = stars.map(s => s.getAnimations()[0].effect.getTiming().delay)
        if (new Set(delays).size < 3) throw Error('星星闪烁没有错开')
        const [star] = stars
        const [glow] = star.getAnimations()
        glow.pause()
        const { delay, duration } = glow.effect.getTiming()
        glow.currentTime = delay + duration * 2
        const dim = Number(getComputedStyle(star).opacity)
        glow.currentTime = delay + duration * 2.56
        if (Number(getComputedStyle(star).opacity) - dim < .5) throw Error('星光明暗变化不足')
      })
    }
    await page.emulateMedia({ reducedMotion: 'reduce' })
    if (await sky.evaluate(el => el.getAnimations({ subtree: true }).length)) {
      throw Error('静态模式仍有背景动画')
    }
    return ['三层云差速飘动', '桌面、大屏及手机无空边', '星光错时闪烁', '减少动态效果']
  } finally {
    await page.emulateMedia(original)
    await page.reload()
  }
}
