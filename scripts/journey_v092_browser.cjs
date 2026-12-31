// Synthetic only. Use a fresh loopback service with a disposable database.
const { chromium } = require('../frontend/node_modules/playwright')
const assert = require('node:assert/strict')
const fs = require('node:fs'), path = require('node:path')
const {createHash} = require('node:crypto')

async function testJourney({base,out,context}) {
  assert(['127.0.0.1','localhost','[::1]'].includes(new URL(base).hostname))
  fs.mkdirSync(out,{recursive:true})
  const browser=context?null:await chromium.launch({headless:true,executablePath:process.env.CHROME_PATH||chromium.executablePath()})
  let page
  try {
    page=context?await context.newPage():await browser.newPage({viewport:{width:1440,height:900},timezoneId:'Asia/Shanghai'})
    await page.setViewportSize({width:1440,height:900})
    const errors=[]
    page.on('pageerror',e=>errors.push(e.message))
    page.on('response',r=>{if(r.status()>=400)errors.push(r.status()+' '+new URL(r.url()).pathname)})
    page.setDefaultTimeout(12000)
    await page.route('**/*',r=>r.request().url().startsWith(base)?r.continue():r.abort())
    const click=name=>page.getByRole('button',{name,exact:true}).first().click()
    const getDownload=async(name)=>{
      const pending=page.waitForEvent('download')
      await click(name)
      const file=await pending
      return fs.readFileSync(await file.path())
    }
    await page.goto(base)
    await click('录屏逐屏盲测')
    assert.equal(await page.locator('.j-studio textarea[placeholder^="简述"]').first().inputValue(),'')
    await click('打开离线示例')
    await page.locator('.j-tag').first().waitFor()
    await click('检查并开始盲测')
    const report=page.locator('.j-report').first()
    await report.waitFor()
    const key=new URL(page.url()).searchParams.get('journey')
    const reportA=await (await page.request.get(base+'/api/journey/'+key)).json()
    assert.equal(reportA.features.first_mae_fen,50000)
    assert.equal(reportA.features.last_condition_step,3)
    await report.locator('summary',{hasText:'关联待投方案'}).click()
    const binding=report.locator('details').filter({has:page.locator('summary',{hasText:'关联待投方案'})})
    for (const [name,v] of Object.entries({'活动':'demo','实验':'trial','版本':'A','人群':'panel','统计开始':'2090-03-02T00:00','统计截止':'2090-03-03T00:00'})){
      await binding.getByLabel(name,{exact:true}).fill(v)
    }
    const saved=await getDownload('绑定并导出事前特征')
    assert.equal(JSON.parse(saved).snapshot_id,reportA.snapshot_id)
    await report.locator('summary',{hasText:'导出业务特征'}).click()
    await binding.getByLabel('导入已有绑定 JSON').setInputFiles({name:'frozen.json',mimeType:'application/json',buffer:saved})
    await binding.getByLabel('商家时区').fill('Asia/Shanghai')
    const input=binding.getByLabel('事前补充资料 JSON')
    const targets=JSON.parse(await input.inputValue())
    Object.assign(targets[0],{source_ref:'synthetic',product_title:'空调',product_description:'一台',final_price_fen:299900,channel:'jd',traffic_source:'search',attribution_window:'7d'})
    await input.fill(JSON.stringify(targets))
    await click('核对并导出业务特征')
    const manifest=JSON.parse(await getDownload('下载映射清单'))
    const inputs=await getDownload('下载预测输入'), features=await getDownload('下载特征 CSV')
    assert.equal(createHash('sha256').update(inputs).digest('hex'),manifest.source_sha256)
    assert.equal(createHash('sha256').update(features).digest('hex'),manifest.feature_sha256)
    assert.ok(inputs.includes('2090-03-02,2090-03-02'))
    assert.ok(features.includes(manifest.mapping[0].prediction_row_id))
    assert.ok(features.includes(reportA.snapshot_id))
    assert.ok(features.includes('first_mae_fen__missing'))
    await page.getByRole('button',{name:'复制为 B'}).first().click()
    await page.locator('#frameB0 .journey-thumb').waitFor()
    await click('检查并复测 A/B')
    await page.getByText(/模拟完成 B−A.*16.67/).first().waitFor()
    const result=await (await page.request.get(base+'/api/journey/'+new URL(page.url()).searchParams.get('journey'))).json()
    assert.equal(result.journey_b.features.first_mae_fen,0)
    assert.equal(result.comparison.leader_id,null)
    await page.reload()
    await page.locator('.j-results').waitFor()
    for (const width of [360,390,1440]){
      await page.setViewportSize({width,height:900})
      await page.locator('.j-results').scrollIntoViewIfNeeded()
      await page.screenshot({path:path.join(out,'journey-v3-'+width+'.png')})
      assert.ok(await page.evaluate(()=>document.documentElement.scrollWidth<=innerWidth+1),'overflow '+width)
    }
    assert.deepEqual(errors,[])
    fs.writeFileSync(path.join(out,'journey-v3.json'),JSON.stringify({
      ui:'G10 H10',schema:result.report_schema_version,
      sha256:manifest.source_sha256,verifiedDownload:true,featureRows:manifest.mapping.length,
      aMAE:result.journey_a.features.first_mae_fen,bMAE:result.journey_b.features.first_mae_fen,
      difference:result.comparison.terminal_completion_diff_b_minus_a_pp,errors
    },null,2))
  } finally {if(page)await page.close();if(browser)await browser.close()}
}

module.exports=testJourney
if(require.main===module)testJourney({base:process.env.JOURNEY_URL,out:process.env.JOURNEY_OUTPUT}).catch(e=>{console.error(e);process.exitCode=1})
