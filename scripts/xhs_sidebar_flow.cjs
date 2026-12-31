const assert=require("node:assert/strict")
const path=require("node:path")
module.exports=async({browser,url,save,out})=>{
 const errors=[]
 const worker=browser.serviceWorkers()[0]||await browser.waitForEvent('serviceworker',{timeout:15000})
 const manifest=await worker.evaluate(()=>chrome.runtime.getManifest())
 assert.equal(manifest.manifest_version,3)
 const ext=new URL(worker.url()).hostname
 const page=await browser.newPage()
 page.on('pageerror',e=>errors.push(e.message))
 page.setDefaultTimeout(14000)
 const sidebar=page.frameLocator('#xhsFrame')
 const note=sidebar.locator('.xn')
 const load=async()=>{
   await page.goto('chrome-extension://'+ext+'/'+manifest.side_panel.default_path)
   await page.click('#creatorMode')
   await page.locator('#connPanel summary').click()
   await page.fill('#serverUrl',url)
   await page.click('#creatorMode')
   await page.click('#xhsMode')
   await sidebar.getByRole('button',{name:'知识轮播'}).waitFor()
 }
 try{
   await load()
   await page.screenshot({path:path.join(out,'sidebar.png')})
   assert.equal(await sidebar.getByLabel('主要目标').locator('option').count(),14)
   const source=await browser.newPage()
   await source.goto(url+'/api/health')
   const title='双人陶艺共168元',body='这次体验每人168元，两个人一起是336元。请提前确认时间。'
   await source.evaluate(([title,body])=>{
     document.title=title
     document.body.textContent=body
     window.getSelection().selectAllChildren(document.body)
   },[title,body])
   await source.bringToFront()
   await page.evaluate(()=>document.getElementById('readNote').click())
   await page.waitForFunction(()=>document.getElementById('xhsStatus').textContent.includes('已填入'))
   await page.bringToFront()
   assert.equal(await sidebar.getByLabel('笔记标题').inputValue(),title)
   assert.equal(await sidebar.getByLabel('正文与话题').inputValue(),body)
   const [response]=await Promise.all([page.waitForResponse(r=>r.url().endsWith('/creator/xhs')),sidebar.getByRole('button',{name:'开始诊断'}).click()])
   const result=await response.json()
   assert.equal(response.status(),200,JSON.stringify(result))
   assert.equal(result.decision.state,'verify')
   assert(result.decision.first.includes('336'))
   await page.click('#videoMode')
   assert(await page.locator('#creatorForm').isVisible())
   await page.click('#xhsMode')
   assert.equal(await sidebar.getByLabel('笔记标题').inputValue(),title)
   await note.locator('.xn-decision').scrollIntoViewIfNeeded()
   await page.screenshot({path:path.join(out,'sidebar-price.png')})
   const stored=await page.evaluate(()=>chrome.storage.local.get(null))
   assert(!JSON.stringify(stored).includes(title))
   assert(!JSON.stringify(stored).includes(body))
   assert(!JSON.stringify(stored).includes('api_key'))
   const picture=await page.evaluate(()=>{
     const c=document.createElement('canvas');c.width=640;c.height=760
     const ctx=c.getContext('2d')
     ctx.fillStyle='white';ctx.fillRect(0,0,640,760)
     ctx.font='bold 72px Microsoft YaHei';ctx.fillStyle='black';ctx.fillText('陶艺体验',80,130)
     return c.toDataURL().split(',')[1]
   })
   await sidebar.getByLabel('选择封面图片').setInputFiles({name:'test.png',mimeType:'image/png',buffer:Buffer.from(picture,'base64')})
   assert(await sidebar.getByRole('button',{name:'本地读图'}).isDisabled())
   await sidebar.getByLabel('已移除个人信息').check()
   const [cover]=await Promise.all([page.waitForResponse(r=>r.url().endsWith('/xhs/cover'),{timeout:40000}),sidebar.getByRole('button',{name:'本地读图'}).click()])
   const art=await cover.json()
   assert.equal(art.width,640)
   assert.equal(art.ocr_status,'ok')
   await page.locator('#connPanel summary').click()
   await page.fill('#serverUrl','https://example.invalid')
   assert(await page.locator('#xhsFrame').isHidden())
   await page.fill('#serverUrl',url)
   await page.locator('#connPanel summary').click()
   await page.click('#xhsReconnect')
   assert.equal(await sidebar.getByLabel('笔记标题').inputValue(),title)
   save('sidebar.json',{manifest:manifest.version,origin:ext,source:'local synthetic selection',diagnosis:result.decision,ocr:art.ocr_status,errors})
   await load()
   await require('./xhs_goals_flow.cjs')({page,save,out,url,errors,sidebar})
   await load()
   await require('./xhs_outcomes_flow.cjs')({page,save,out,url,errors,sidebar})
   assert.deepEqual(errors,[])
   console.log('Loaded unpacked MV3 and exercised selection, OCR, panel, outcomes, retest')
 }catch(e){
   console.error('sidebar',errors,await page.locator('#xhsStatus').textContent({timeout:1000}).catch(()=>''))
   await page.screenshot({path:path.join(out,'failed.png')})
   throw e
 }
}
