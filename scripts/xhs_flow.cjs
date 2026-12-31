const assert=require('node:assert/strict')
const path=require('node:path')
const fs=require('node:fs')
module.exports=async({page,save,out,errors,url})=>{
  const box=page.locator('.xn')
  const api='/api/review/creator/xhs'
  const btn=name=>box.getByRole('button',{name,exact:true})
  const label=t=>box.getByLabel(t,{exact:true})
  const shot=name=>page.screenshot({path:path.join(out,name+'.png')})
  const requests=[]
  page.on('request',req=>{if(req.url().includes(api))requests.push(new URL(req.url()).pathname)})
  async function wait(action,route=''){
    const [r]=await Promise.all([page.waitForResponse(v=>v.url().endsWith(api+route),{timeout:55000}),action()])
    assert.equal(r.status(),200,await r.text())
    return r.json()
  }
  async function fit(){
    assert.deepEqual(await box.evaluate(el=>[el,...el.querySelectorAll('.xn-goals,.xn-layout,.xn-preview,.xn-input,.xn-output,.xn-variant')].filter(i=>i.scrollWidth-i.clientWidth>2||i.getBoundingClientRect().right>innerWidth+2).map(i=>[i.className,i.clientWidth,i.scrollWidth])),[])
  }
  await page.getByRole('button',{name:'内容运营',exact:true}).click()
  await page.getByRole('button',{name:'小红书笔记',exact:true}).click()
  const demo=await wait(()=>btn('试用租房空调示例').click())
  await box.getByRole('heading',{name:'改稿备选'}).waitFor()
  assert(demo.findings.some(x=>x.code==='terms_cover'))
  assert(demo.findings.some(x=>x.code==='hype_title'))
  assert.deepEqual(demo.unmatched,['3款'])
  assert.equal(demo.drafts.titles[0],'租房空调｜3项核对清单')
  assert.equal(demo.drafts.cover,'先量卧室面积')
  assert(demo.drafts.lead.includes('仅限会员')&&demo.drafts.lead.includes('2299'))
  assert(demo.drafts.cover_plan&&await box.getByText(demo.drafts.cover_plan,{exact:false}).count()===1)
  assert(demo.drafts.outline&&await box.getByText(demo.drafts.outline,{exact:false}).count()===1)
  await page.evaluate(()=>window.scrollTo(0,0))
  await fit()
  await shot('desktop')
  const edited=await wait(()=>btn('采用并复检').first().click())
  await box.locator('.xn-diff').waitFor()
  assert(!edited.findings.some(x=>x.code==='hype_title'))
  assert(edited.findings.some(x=>x.code==='terms_cover'))
  await label('封面大字').fill(demo.drafts.cover)
  assert.equal(await box.locator('.xn-summary').count(),0)
  const end=await wait(()=>btn('复检当前稿').click())
  assert(!end.findings.some(x=>x.code==='terms_cover'))
  const [dl]=await Promise.all([page.waitForEvent('download'),btn('导出诊断与改稿').click()])
  const file=fs.readFileSync(await dl.path(),'utf8')
  assert(file.includes(end.drafts.outline)&&file.includes(demo.drafts.titles[0])&&file.includes('与原稿比较')&&!file.includes('api_key'))
  fs.writeFileSync(path.join(out,'revised.txt'),file)
  await page.goto(url+'/#creator/xhs')
  await page.reload()
  await label('笔记标题').fill('第一次选空调怎么核价')
  await label('正文与话题').fill('第一款是入门机型，第二款有静音模式，第三款省空间。先量尺寸，再核对安装报价。仅限会员可以领取优惠。')
  const picture=await page.evaluate(async()=>{
    const canvas=document.createElement('canvas')
    canvas.width=900;canvas.height=1200
    const ctx=canvas.getContext('2d')
    ctx.fillStyle='white';ctx.fillRect(0,0,900,1200)
    for(const [msg,y,size,color] of [['家用空调怎么选',120,96,'#152843'],['实测 3 款',570,72,'#17304b'],['仅限会员',820,35,'#b0b0b0']]){
      ctx.font='700 '+size+'px "Microsoft YaHei","Noto Sans CJK SC",sans-serif'
      ctx.fillStyle=color;ctx.fillText(msg,60,y)
    }
    return canvas.toDataURL().split(',')[1]
  })
  await label('选择封面图片').setInputFiles({name:'demo.png',mimeType:'image/png',buffer:Buffer.from(picture,'base64')})
  assert(await btn('本地读图').isDisabled())
  await label('已移除个人信息').check()
  const image=await wait(()=>btn('本地读图').click(),'/cover')
  assert.equal(image.width,900)
  if(image.ocr_status==='ok'){
    await btn('确认并填入识别文字').click()
    assert.equal(await label('封面大字').inputValue(),image.ocr_text)
  }else{
    assert.equal(image.ocr_status,'unavailable')
    await label('封面大字').fill('家用空调怎么选')
  }
  await label('居中方裁预览').check()
  const photo=await wait(()=>btn('开始诊断').click())
  assert(!photo.findings.some(f=>f.code==='terms_title'))
  await box.locator('.xn-summary').waitFor()
  await box.locator('.xn-preview').scrollIntoViewIfNeeded()
  await shot('cover')
  for(const width of [390,360]){
    await page.setViewportSize({width,height:820})
    await fit()
    await box.locator('.xn-output').evaluate(el=>el.scrollIntoView({block:'start'}))
    if(width===390)await shot('mobile')
  }
  await btn('移除').click()
  assert.equal(await box.locator('.xn-image').count(),0)
  assert(!requests.includes(api+'/reader'))
  assert.deepEqual(errors,[])
  save('flow.json',{demo,edited,end,image,photo,requests,viewports:[1440,390,360],errors})
  console.log('Note flow passed',image.ocr_status,image.ocr_text)
}
