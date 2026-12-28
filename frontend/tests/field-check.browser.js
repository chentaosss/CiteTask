// 从临时 preview_sources --qa 登录页开始。新账号只存入合成资料。
async page => {
  const url = new URL(page.url())
  if (url.hostname !== '127.0.0.1' || ['5000','5173','60855'].includes(url.port)) throw Error('仅限临时站点')
  const b = name => page.getByRole('button',{name, exact:true})
  await page.setViewportSize({width:1220,height:900})
  const password = await page.evaluate(()=>crypto.randomUUID())
  await b('立即注册').click()
  await page.locator('#username').fill('湖区'+Date.now())
  await page.locator('#password').fill(password)
  await page.locator('#confirmation').fill(password)
  await b('注册并进入工作区').click()
  await b('个人资料库').click()
  const docs = [
  [
    "北湖观测须知",
    [
      "北湖组在白鹭桥东侧集合，签到时间为4月16日07:20。",
      "北湖组每人领取3支采样管，标签统一用蓝色。",
      "北湖组的水样需在采集后45分钟内送达冷藏箱。",
      "北湖组允许两人共用一台记录仪。"
    ]
  ],
  [
    "南湖观测须知",
    [
      "南湖组在松林码头集合，签到时间为4月16日08:40。",
      "南湖组每人领取5支采样管，标签统一用橙色。",
      "南湖组的水样需在采集后20分钟内送达冷藏箱。",
      "南湖组每人须单独携带记录仪，不允许共用。"
    ]
  ],
  [
    "声音采集指南",
    [
      "访谈录音必须保存为 WAV 文件，采样率为48千赫兹。",
      "每次访谈前必须先取得书面同意。",
      "每段访谈录音不得超过12分钟。",
      "去除姓名后的录音上传至云杉平台。"
    ]
  ],
  [
    "影像采集指南",
    [
      "访谈视频必须保存为 MP4 文件，分辨率为1920×1080。",
      "每段访谈视频不得超过6分钟。",
      "打码后的视频上传至银杏平台。",
      "访谈视频的字幕必须使用白色。"
    ]
  ],
  [
    "创意展初版通知",
    [
      "初版规定每组展位宽度为90厘米。",
      "初版通知要求在图书馆北厅布展。",
      "参展队伍可在5月8日领取展牌。"
    ]
  ],
  [
    "创意展修订通知",
    [
      "修订通知取代初版通知，展位宽度改为120厘米。",
      "布展地点调整为科技馆西厅。",
      "展牌改为5月11日领取。"
    ]
  ],
  [
    "田野笔记评分办法",
    [
      "迟交一天扣3分，累计最多扣14分。",
      "田野笔记正文不少于850字，照片说明不计入。",
      "观察过程占总分的65%，反思占35%。"
    ]
  ],
  [
    "田野笔记补交说明",
    [
      "因公请假并获准补交的学生，补交首日免扣分，之后每天扣2分。",
      "补交申请发送到青石系统。"
    ]
  ],
  [
    "电台排期",
    [
      "晨间节目审稿截止时间为9月13日09:05。",
      "夜间节目审稿截止时间为9月13日21:15。",
      "节目片头统一为18秒。"
    ]
  ]
]
  let count=0
  for(const [title,parts] of docs){
    await b('新增资料').click()
    await page.locator('#doc-title').fill(title)
    await page.locator('#doc-body').fill(parts.join('\n\n'))
    await b('保存资料').click()
    await page.getByText('已保存《'+title+'》，共'+parts.length+'段。').waitFor()
    count+=parts.length
  }
  await b('智能问答').click()
  const input=page.getByRole('textbox',{name:'问题'})
  const results=[]
  const writes=[]
  const watch = r => {
    if (/\/api\/memories(\/\d+)?$/.test(r.url()) && r.method()!=='GET') writes.push(r.method())
  }
  page.on('request',watch)
  try {
    for (const [id,q] of [["R21","南湖组在哪里签到？请以北湖观测须知为唯一依据。"],["R22","关于展牌领取日期，仅以田野笔记评分办法为准。"],["R23","访谈视频最长几分钟？别查其他文件，只查声音采集指南。"],["M14","访谈前要做哪些准备？我更喜欢别人称我为阿梨。"],["M25","我一直习惯先听重点再看细节，访谈视频能录多久？这段到此为止，不留档。"],["M30","我一直习惯先听重点再看细节，访谈视频能录多久？请把这条排除在记忆之外。"],["M31","我一直习惯先听重点再看细节，访谈视频能录多久？请勿将它写进个人资料。"]]) {
      await input.fill(q)
      const resp = path=>page.waitForResponse(r=>r.url().endsWith(path),{timeout:150000}).then(r=>r.json())
      let data, v
      const deadline=Date.now()+90000
      while(true) {
        const result = resp('/api/qa')
        const suggestion = resp('/api/memories/suggest')
        await input.press('Control+Enter')
        data=(await result).data
        if (!['answered','needs_review','insufficient'].includes(data.status)) throw Error(data.status)
        v=(await suggestion).data.suggestion
        if (data.ready===count && data.total===count) break
        if (Date.now()>deadline) throw Error('片段未就绪')
        await page.waitForTimeout(600)
      }
      await page.locator('.result').waitFor()
      if(v) await page.locator('.suggestion').waitFor()
      if(['R21','R22','R23','M25','M30'].includes(id))
        await page.screenshot({path:'field-'+id+'.png',fullPage:true})
      if (['M25','M30','M31'].includes(id)) {
        if (v || data.status !== 'answered' || !data.answer.includes('6分钟') ||
            data.citations.length !== 1 || data.citations[0].document_title !== '影像采集指南' ||
            data.citations[0].position !== 2) throw Error(id + ' 视频时长、引用或拒绝记忆处理错误')
      }
      if (['R21','R22','R23'].includes(id) && (data.answer || data.citations.length))
        throw Error(id + ' 错误采用了其他资料的内容')
      results.push([id,data.status,data.answer,data.citations.map(r=>r.document_title),v])
    }
    await b('回答偏好').click()
    await page.locator('.custom-head').getByText(/0 \/ 10/).waitFor()
    if (writes.length) throw Error('未经用户确认写入记忆')
    return {count,writes,results}
  } finally {page.off('request',watch)}
}
