/* Exercise the note ledger only against the isolated server spawned by benchmark_audit.cjs. */
const assert = require('node:assert/strict')
const fs = require('node:fs')
const path = require('node:path')

module.exports = async ({ page, save, out, url, errors, sidebar }) => {
  const base = '/api/review/creator/xhs/outcomes/'
  const view = (sidebar||page).locator('.xn .xo')
  const button = name => view.getByRole('button', { name, exact: true })
  const field = name => view.getByLabel(name, { exact: typeof name === 'string' })
  const wait = async (suffix, action) => {
    const [res] = await Promise.all([page.waitForResponse(r => r.url().endsWith(base + suffix)), action()])
    assert.equal(res.status(), 200, await res.text())
    return res.json()
  }
  const fit = async () => {
    const tooWide = await view.evaluate(el =>
      [el, ...el.querySelectorAll('.xo-layout,.xn-input,.xo-form,.xo-version,.xo-history,.xo-counts')]
        .filter(panel => panel.clientWidth && panel.scrollWidth > panel.clientWidth + 2)
        .map(panel => [panel.className, panel.scrollWidth, panel.clientWidth])
    )
    assert.deepEqual(tooWide, [])
  }
  const shot = name => page.screenshot({ path: path.join(out, 'outcomes-' + name + '.png') })
  const desktop = page.viewportSize()
  await page.setViewportSize({ width: 1440, height: 940 })
  if (!sidebar) {
    await page.goto(url + '/#creator/xhs')
    await page.reload()
  }
  await (sidebar||page).getByRole('button', { name: '图文复盘', exact: true }).click()
  await field('账号代号').fill('陶艺试用')
  await field('目标读者').fill('周末找活动的情侣')
  await field('复盘主目标').selectOption('consult')
  await field('流量入口').selectOption('search')
  await field('流量来源').selectOption('organic')
  await field('主指标口径').fill('同一位顾客询问余位只计一次')
  await field('A 标题').fill('周六做陶艺，两个人多少钱？')
  await field('A 正文').fill('体验价每人168元，两人336元。周末需预约。')
  await field('希望验证的问题').fill('先说明双人价后有多少人询问余位')
  assert(await button('保存观察记录').isDisabled())
  await field(/我已核对内容/).check()
  const saved = await wait('lock', () => button('保存观察记录').click())
  assert.equal(saved.plan.goal, 'consult')
  assert.equal(saved.plan.mode, 'observation')
  assert.equal(saved.plan.denominator, 'readers')
  assert.equal(saved.plan.a.body, undefined)
  const [download] = await Promise.all([
    page.waitForEvent('download'),
    view.getByRole('link', { name: '下载本次 CSV 模板' }).click(),
  ])
  const template = fs
    .readFileSync(await download.path(), 'utf8')
    .replace(/^\uFEFF/, '')
    .trimEnd()
  assert(template.includes(saved.digest))
  await field('作品代号').fill('TAO-01')
  await field('数据来源').fill('脱敏运营表')
  await field('发布时间（本地）').fill('2026-01-03T09:31')
  await field('A 阅读人数').fill('1000')
  await field(/数据已齐/).uncheck()
  await field(/已核对来源/).check()
  const partial = await wait('record', () => button('保存待补数据').click())
  assert.equal(partial.outcome.status, 'incomplete')
  assert.equal(partial.outcome.primary.rate_a, null)
  await view.getByText('补齐已知数据', { exact: true }).waitFor()
  assert(await field('A 阅读人数').evaluate(e => e.readOnly))
  await button('导入 CSV').click()
  // Columns are read from the actual downloaded header and the unmodified lock row.
  const [header, row] = template.split(/\r?\n/).map(s => s.split(','))
  const fill = {
    post_id: 'TAO-01',
    source: '脱敏运营表',
    published_at: partial.outcome.record.published_at,
    window_end: partial.outcome.record.window_end,
    a_base: 1000,
    a_actions: 80,
    complete: 1,
    disjoint: 0,
  }
  const csv = header.join(',') + '\r\n' + header.map((k, i) => fill[k] ?? row[i]).join(',') + '\r\n'
  await field('选择回填文件').setInputFiles({ name: 'filled.csv', mimeType: 'text/csv', buffer: Buffer.from(csv) })
  await field(/已核对来源/).check()
  const result = await wait('import', () => button('导入并核对').click())
  assert.equal(result.revision, 2)
  assert.equal(result.outcome.status, 'observation')
  assert.equal(result.outcome.winner, null)
  assert.equal(result.outcome.primary.rate_a, 80)
  await wait('history/' + saved.id, () => view.getByText('回填凭证 · 2 次', { exact: true }).click())
  await view.getByText(/第 2 次 · 自然观察/).waitFor()
  await fit()
  await view.evaluate(el => el.scrollIntoView({ block: 'start' }))
  await shot('desktop')
  await page.setViewportSize({ width: 360, height: 820 })
  await fit()
  await view.evaluate(el => el.scrollIntoView({ block: 'start' }))
  await shot('mobile')
  await button('账号校准').click()
  await view
    .getByText(/单篇中位数/)
    .first()
    .waitFor()
  await view.locator('.xo-history button').filter({ hasText: '陶艺试用' }).first().click()
  await button('按这组条件复测').click()
  assert.equal(await field('账号代号').inputValue(), '陶艺试用')
  await button('随机 A/B').click()
  await field('每组最少分流人数').fill('100')
  await field('A 标题').fill('周末做陶艺多少钱？')
  await field('A 正文').fill('两人336元。')
  await button('将 A 复制到 B').click()
  await field('B 标题').fill('周六陶艺体验，两个人多少钱？')
  await field('选择或暂缓理由').fill('想检验双人价能否提高有效咨询')
  await field('预期方向').selectOption('B')
  await field(/确认按用户/).check()
  await field(/我已核对内容/).check()
  await fit()
  const retest = await wait('lock', () => button('锁定随机实验').click())
  assert.equal(retest.plan.parent_id, saved.id)
  assert.equal(retest.plan.factor, 'title')
  assert.equal(retest.plan.denominator, 'assigned')
  assert.equal(retest.plan.prediction, 'B')
  await field('发布时间（本地）').fill('2026-01-03T09:31')
  await view.getByText(/随机实验需先锁定/).waitFor()
  assert(await button('确认回填').isDisabled())
  await page.setViewportSize(desktop)
  assert.deepEqual(errors, [])
  save('outcomes-flow.json', { saved, partial, result, retest })
  console.log('Note outcomes passed', saved.id, 'manual partial -> CSV completed -> linked random trial')
}
