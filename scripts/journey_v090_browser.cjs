const { chromium } = require('playwright-core')
const assert = require('node:assert/strict'),
  fs = require('node:fs'),
  path = require('node:path')
const base = process.env.JOURNEY_URL || 'http://127.0.0.1:18909',
  root = path.resolve(process.env.SIDEBAR_PATH || 'extensions/chrome-sidebar')
const out = process.env.JOURNEY_OUTPUT
  ? path.resolve(process.env.JOURNEY_OUTPUT) + path.sep
  : 'reports/journey-v090/'
fs.mkdirSync(out, { recursive: true })
;(async () => {
  const ctx = await chromium.launchPersistentContext('', {
    headless: true,
    executablePath: process.env.CHROME_PATH,
    args: ['--disable-extensions-except=' + root, '--load-extension=' + root],
    viewport: { width: 1440, height: 900 },
  })
  const errors = [],
    network = [],
    requests = []
  const stub = require('node:http').createServer((req, res) => {
    let body = ''
    req.on('data', (part) => (body += part))
    req.on('end', () => {
      const data = JSON.parse(body)
      const content = data.messages[1].content
      assert.ok(!body.includes('13800000000'))
      requests.push({
        step: JSON.parse(content[0].text)['当前正在经历的步骤']['当前步序号'],
        count: content.length,
        sha: require('node:crypto')
          .createHash('sha256')
          .update(Buffer.from(content[1].image_url.url.split(',')[1], 'base64'))
          .digest('hex'),
      })
      res.setHeader('Content-Type', 'application/json')
      res.end(
        JSON.stringify({
          model: 'http-fixture',
          choices: [
            {
              message: {
                content: JSON.stringify({
                  step_action: 'continue',
                  perceived_price_now: null,
                  price_unknown_reason: '只测图片传输',
                }),
              },
            },
          ],
        }),
      )
    })
  })
  await new Promise((resolve) => stub.listen(0, '127.0.0.1', resolve))
  await ctx.addInitScript((port) => {
    if (location.protocol === 'http:')
      localStorage.setItem(
        'trueintent-provider-v2',
        JSON.stringify({
          chat_model: 'http-fixture',
          base_url: 'http://127.0.0.1:' + port + '/v1',
          enable_vision: true,
          use_cache: false,
        }),
      )
  }, stub.address().port)
  ctx.setDefaultTimeout(8000)
  ctx.on('page', (p) => p.on('pageerror', (e) => errors.push(e.message)))
  await ctx.route('**/*', (route) => {
    const u = route.request().url()
    if (u.startsWith(base) || u.startsWith('chrome-extension:') || u.startsWith('blob:')) return route.continue()
    network.push(u.split('?')[0])
    return route.abort()
  })
  let p = await ctx.newPage()
  p.on('response', async (r) => {
    if (r.status() >= 400) console.log(r.url(), (await r.text()).slice(0, 500))
  })
  const click = (name) => p.getByRole('button', { name, exact: true }).first().click()
  const screenshot = async (name) => {
    await p.screenshot({ path: out + name + '.png' })
    const overflow = await p.evaluate(() => document.documentElement.scrollWidth - innerWidth)
    console.log(name, overflow)
    assert.ok(overflow <= 1)
  }
  try {
    await p.goto(base)
    await click('录屏逐屏盲测')
    await p
      .locator('.j-studio input[accept="video/*"]')
      .first()
      .setInputFiles('examples/journey-v090/recording.mp4')
    await p.locator('.j-strip button').nth(24).waitFor()
    await p.locator('.j-studio .j-frame summary').first().click()
    const mid = await p.locator('.j-photo img').first().getAttribute('src')
    const summary = p.locator('.j-studio textarea[placeholder^="简述"]').first()
    await summary.fill('13800000000')
    await click('遮挡并预览')
    await p.waitForFunction((m) => document.querySelector('.j-photo img')?.getAttribute('src') !== m, mid)
    assert.equal(await summary.inputValue(), '')
    await click('检查并开始盲测')
    await p.locator('.j-studio [role=alert]').first().waitFor()
    await click('确认已选画面和文字均已脱敏')
    await click('检查并开始盲测')
    await p.locator('.j-results').waitFor({ timeout: 30000 })
    assert.equal(requests.length, 9)
    const uploadReport = await (
      await p.request.get(base + '/api/journey/' + new URL(p.url()).searchParams.get('journey'))
    ).json()
    assert.ok(!JSON.stringify(uploadReport).includes('13800000000'))
    for (const row of requests) {
      assert.equal(row.count, 2)
      assert.equal(row.sha, uploadReport.steps[row.step - 1].image_hash)
    }
    fs.writeFileSync(out + 'browser-wire.json', JSON.stringify(requests, null, 2))
    await click('打开离线示例')
    await p.locator('.j-tag').first().waitFor()
    await click('检查并开始盲测')
    await p.locator('.j-results').waitFor()
    await p.getByRole('button', { name: '定位第 3 屏' }).first().press('Enter')
    await p.locator('.j-proof').first().scrollIntoViewIfNeeded()
    await screenshot('desktop')
    await p.getByRole('button', { name: '复制为 B' }).press('Enter')
    await p.locator('#frameB0 .journey-thumb').waitFor()
    await click('检查并复测 A/B')
    await p
      .getByText(/模拟完成 B−A.*16.67/)
      .first()
      .waitFor()
    for (const ext of ['json', 'md']) {
      const download = p.waitForEvent('download')
      await p.locator('.j-results a[href$="=' + ext + '"]').click()
      await (await download).saveAs(out + 'comparison.' + ext)
    }
    const data = JSON.parse(fs.readFileSync(out + 'comparison.json'))
    assert.ok(data.comparison.single_variable, JSON.stringify(data.comparison.confounds))
    assert.equal(data.comparison.metrics.mae.value, 500)
    assert.equal(data.journey_a.steps[1].vs_previous.delta, 166.67)
    assert.equal(data.journey_a.steps[2].vs_previous.delta, 333.33)
    assert.equal(data.journey_a.steps[2].vs_first.delta, 500)
    assert.deepEqual(
      data.journey_a.steps.map((m) => m.time_label),
      ['00:02', '00:11', '00:23'],
    )
    assert.ok(fs.readFileSync(out + 'comparison.md', 'utf8').includes('00:23'))
    await p.reload()
    await p.locator('.j-results').waitFor()
    await p.setViewportSize({ width: 390, height: 844 })
    await p.locator('.j-results').scrollIntoViewIfNeeded()
    await p
      .locator('.j-results h2')
      .first()
      .evaluate((el) => el.scrollIntoView({ block: 'start' }))
    await screenshot('mobile')
    const qr = await (await p.request.post(base + '/api/mobile-capture/sessions', { data: {} })).json()
    await p.goto(base + '/mobile-capture?s=' + qr.session_id + '&t=' + qr.token)
    await p
      .locator('input[accept="image/*"][multiple]')
      .setInputFiles(['examples/journey-v090/screen0.png', 'examples/journey-v090/screen1.png'])
    await p.locator('.mobile-thumb-item').first().waitFor()
    await screenshot('capture')
    await p.getByRole('checkbox').check()
    const long = p.locator('input[accept="image/*"]:not([multiple])')
    await long.setInputFiles({ name: 'corrupt.png', mimeType: 'image/png', buffer: Buffer.from('bad') })
    await p.getByRole('alert').waitFor()
    assert.match(await p.getByRole('alert').innerText(), /图片无法解码/)
    assert.equal(await p.locator('.mobile-thumb-item').count(), 2)
    const png = await p.evaluate(() => {
      const canvas = document.createElement('canvas')
      canvas.width = 540
      canvas.height = 2880
      const c = canvas.getContext('2d')
      c.fillStyle = 'white'
      c.fillRect(0, 0, 540, 2880)
      c.fillStyle = 'black'
      c.font = '32px sans-serif'
      c.fillText('2499', 90, 200)
      c.fillText('2999', 90, 2500)
      return canvas.toDataURL().split(',')[1]
    })
    await long.setInputFiles({ name: 'long.png', mimeType: 'image/png', buffer: Buffer.from(png, 'base64') })
    await p.getByText(/已自动切片/).waitFor()
    assert.equal(await p.getByRole('alert').count(), 0)
    assert.match(await p.locator('.mobile-synced-list').innerText(), /阅读顺序/)
    const upload = p.waitForResponse((r) => r.url().endsWith('/upload') && r.ok(), { timeout: 30000 })
    await p.locator('input[accept="video/*"]').setInputFiles('examples/journey-v090/recording.mp4')
    const session = await (await upload).json()
    assert.ok(session.items.length > 12)
    assert.ok(session.items.some((s) => s.timestamp_ms >= 23000))
    assert.ok(session.items.every((s) => s.reviewed === false))
    console.log(
      'mobile candidates',
      session.items.length,
      'retained',
      session.items.filter((s) => s.selected).length,
    )
    const worker = ctx.serviceWorkers()[0] || (await ctx.waitForEvent('serviceworker'))
    p = await ctx.newPage()
    await p.setViewportSize({ width: 360, height: 900 })
    await p.goto('chrome-extension://' + new URL(worker.url()).host + '/sidepanel.html')
    await p.locator('#healthBadge').filter({ hasText: /服务已连接|后端未启动/ }).waitFor()
    const service = p.locator('#serverUrl')
    if (!(await service.isVisible())) await p.locator('#connPanel summary').click()
    await service.fill(base)
    await service.press('Tab')
    await p.locator('#healthBadge').filter({ hasText: '服务已连接' }).waitFor()
    if (await service.isVisible()) await p.locator('#connPanel summary').click()
    await p.locator('#tabBtnJourney').click()
    await p.locator('#journeyDemo').click()
    await p.locator('#journeyResultBox a').first().waitFor()
    await p
      .locator('#journeyResultBox a')
      .first()
      .evaluate((el) => el.scrollIntoView({ block: 'start' }))
    await screenshot('sidebar')
    assert.match(await p.locator('#journeyResultBox').innerText(), /333.33/)
    const link = new URL(await p.locator('#journeyResultBox a').first().getAttribute('href'))
    assert.deepEqual([...link.searchParams.keys()], ['journey'])
    const history = await (await p.request.get(base + '/api/journey/' + link.searchParams.get('journey'))).json()
    assert.deepEqual(
      await p
        .locator('#journeyResultBox [data-evidence]')
        .evaluateAll((nodes) => nodes.map((n) => n.dataset.evidence)),
      history.steps.map((s) => s.evidence_ids.join(',')),
    )
    await p.locator('#creatorMode').click()
    const draft = {
      a: '空调安装只要 100 元',
      b: '高空安装另收 200 元',
      script: '标准安装免费，高空安装另收 200 元。安装前先确认楼层和打孔位置。',
      cover_a: '安装费 100 元',
      cover_b: '高空费 200 元',
    }
    for (const [key, value] of Object.entries(draft))
      await p.locator('#creatorForm [name="' + key + '"]').fill(value)
    await p.locator('#creatorForm button[type="submit"]').click()
    await p.locator('#creatorFindings').waitFor()
    assert.match(await p.locator('#creatorFindings p').nth(0).innerText(), /未找到.*100/)
    assert.match(await p.locator('#creatorFindings p').nth(1).innerText(), /未发现缺失数字/)
    await screenshot('creator-sidebar')
    const openDesk = async (selector, route) => {
      const page = ctx.waitForEvent('page')
      await p.locator(selector).click()
      const desk = await page
      await desk.waitForURL(base + '/#' + route)
      return desk
    }
    const editor = await openDesk('#sendDraft', 'creator/draft')
    await p
      .locator('#creatorStatus')
      .filter({ hasText: /已带入草稿/ })
      .waitFor({ timeout: 20000 })
    for (const [key, value] of Object.entries(draft))
      assert.equal(
        await editor
          .locator('.cr [name="' + key + '"]:visible')
          .first()
          .inputValue(),
        value,
      )
    await editor.close()
    for (const [route, title] of Object.entries({
      'creator/compare': '标题与封面 A/B',
      'creator/forecast': '播放预测与回测',
      'creator/ledger': '预测与复盘',
    })) {
      const desk = await openDesk('[data-desk="' + route + '"]', route)
      await desk.locator('.cr .r-buttons button[aria-pressed="true"]').filter({ hasText: title }).first().waitFor()
      await desk.close()
    }
    await p.locator('#reviewMode').click()
    await p.locator('#reviewDemo').click()
    await p.locator('#reviewArms li').first().waitFor()
    const review = await openDesk('#openDesk', 'review')
    await review.locator('.review h1').first().waitFor()
    await review.close()
    const campaign = await openDesk('[data-desk="campaign"]', 'campaign')
    await campaign.locator('dialog[open] #campaign-title').waitFor()
    await campaign.close()
    console.log('Creator preflight, draft handoff, five desktop links and review sample OK')
    await p.goto(link.href)
    await p.locator('.j-results').waitFor()
    assert.match(await p.locator('.j-results').innerText(), /333.33/)
    assert.equal(requests.length, 9)
    assert.deepEqual(errors, [])
    assert.ok(!network.some((x) => x.includes('completions')))
    console.log('V09-18 V09-20 OK', ctx.browser()?.version(), JSON.stringify(network))
  } catch (e) {
    console.error(errors, network, (await p.locator('body').innerText()).slice(-280))
    await p.screenshot({ path: out + 'failed09.png' })
    throw e
  } finally {
    stub.close()
    // Close the report and extension tabs before shutting down the persistent Chromium profile.
    for (const page of ctx.pages()) await page.close()
    await ctx.close()
  }
})().catch((e) => {
  console.error(e)
  process.exitCode = 1
})
