// Local synthetic files only. The test stores neither merchant data nor human responses.
const assert = require('node:assert/strict')
const path = require('node:path')
const fs = require('node:fs')

module.exports = async function testCampaign({ base, out, context }) {
  assert(['127.0.0.1', 'localhost'].includes(new URL(base).hostname))
  const page = await context.newPage()
  const errors = []
  page.on('pageerror', (e) => errors.push(e.message))
  page.setDefaultTimeout(15000)
  try {
    const load = (name) =>
      JSON.parse(fs.readFileSync(path.resolve(__dirname, '../frontend/public/', name + '-v2.json')))
    const dialog = page.locator('dialog.campaign')
    const upload = (name, data) =>
      dialog.locator('[name="' + name + '"]').setInputFiles({
        name: name + '.json',
        mimeType: 'application/json',
        buffer: Buffer.from(JSON.stringify(data)),
      })
    const save = async (name) => {
      const pending = page.waitForEvent('download')
      await dialog.getByRole('link', { name, exact: true }).click()
      return JSON.parse(fs.readFileSync(await (await pending).path()))
    }
    const press = async (name) => {
      const button = dialog.getByRole('button', { name, exact: true })
      await button.focus()
      await button.press('Enter')
    }
    await page.goto(base + '/#campaign')
    await dialog.waitFor()
    const data = load('campaign')
    await upload('campaign', data)
    await press('生成预测报告')
    const first = await save('保存预测报告')
    assert.equal(first.economic_pick, 'B')
    assert.equal(first.publication_status_by_variant.A, 'blocked')
    data.offers.A.unit_fen.subsidy = 5000
    await upload('campaign', data)
    await press('生成预测报告')
    await dialog.getByText(/经济首选 A.*可测试版本 B/).waitFor()
    const changed = await save('保存预测报告')
    assert.equal(changed.economic_pick, 'A')
    assert.equal(changed.release_pick, 'B')
    assert.equal(changed.publish_enabled, false)
    assert.equal(changed.versions.A.yuan_per_1000, 160720)
    for (const width of [360, 390, 1440]) {
      await page.setViewportSize({ width, height: 900 })
      await dialog.evaluate((d) => (d.scrollTop = 0))
      assert(await dialog.evaluate((d) => d.scrollWidth <= d.clientWidth + 1), 'campaign overflow ' + width)
      await page.screenshot({ path: path.join(out, 'campaign-' + width + '.png') })
    }
    await press('第 14 天 · 揭盲')
    await upload('campaign', data)
    await upload('saved', changed)
    await upload('settlement', load('settlement'))
    await press('核对摘要并揭盲')
    const result = await save('保存结算报告')
    assert.equal(result.sha256, changed.sha256)
    assert.equal(result.accounts['2'].refund_fen, 10000)
    assert.equal(result.accounts['3'].price_protection_fen, 10000)
    assert.equal(result.accounts['3'].subsidy_reversal_fen, 4000)
    await page.route(base + '/test-human-trial', (r) =>
      r.fulfill({
        path: path.resolve(__dirname, '../examples/v092/field/human-trial.html'),
        contentType: 'text/html; charset=utf-8',
      }),
    )
    await page.goto(base + '/test-human-trial')
    await page.locator('#participant').fill('offline-qa')
    await page.locator('#start').click()
    const height = await page.locator('#condition').evaluate((el) => getComputedStyle(el).fontSize)
    assert(['11px', '18px'].includes(height))
    await page.locator('#exit').click()
    assert(await page.locator('#stimulus').isHidden())
    await page.locator('[name=payment_recall]').fill('不知道')
    await page.locator('[name=condition_recall]').fill('不知道')
    const download = page.waitForEvent('download')
    await page.getByText('保存匿名记录').click()
    const participant = JSON.parse(fs.readFileSync(await (await download).path()))
    assert.equal(participant.arm, height === '11px' ? 'A' : 'B')
    assert.equal(participant.uncertain, '是')
    await page.reload()
    await page.locator('#participant').fill('offline-qa')
    await page.locator('#start').click()
    assert(await page.locator('#stimulus').isHidden())
    assert.deepEqual(errors, [])
    fs.writeFileSync(
      path.join(out, 'campaign.json'),
      JSON.stringify(
        {
          synthetic: true,
          economic: [first.economic_pick, changed.economic_pick],
          release: [first.release_pick, changed.release_pick],
          final_sha256: result.settlement_sha256,
          trial_form_smoke: true,
          human_participants: 0,
          errors,
        },
        null,
        2,
      ),
    )
  } finally {
    await page.close()
  }
}
