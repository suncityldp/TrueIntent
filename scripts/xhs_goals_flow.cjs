/* End-to-end local test. The loopback server is a scripted protocol fixture, not an LLM. */
const assert=require('node:assert/strict')
const path=require('node:path')
const http=require('node:http')

module.exports=async({page,save,out,url,errors,sidebar})=>{
  const box=(sidebar||page).locator('.xn')
  const btn=name=>box.getByRole('button',{name,exact:true})
  const field=name=>box.getByLabel(name,{exact:true})
  const steps=[]
  const calls=[]
  const issues=[]
  const fix=http.createServer(async(req,res)=>{
    try{
      assert.equal(req.url,'/v1/chat/completions')
      const chunks=[]
      for await (const chunk of req)chunks.push(chunk)
      const data=JSON.parse(Buffer.concat(chunks).toString())
      assert.equal(data.model,'fixture-note')
      assert.deepEqual(Object.keys(data).sort(),['messages','model','temperature'])
      const msg=data.messages[1].content
      const prompt=JSON.parse(msg.slice(msg.lastIndexOf('\n')+1))
      let reply
      if(prompt.card){
        assert(!('objective' in prompt)&&!('goal' in prompt))
        assert(!msg.includes('我用两轮对话重现了问题'))
        reply={decision:'open',expectation:'想看操作',hesitation:'能找到设置吗',reason:'问题贴合',quote:prompt.card.title}
      }else if(prompt.options){
        const prefer=prompt.options.findIndex(o=>o.title.includes('设置在哪'))
        reply={pick:prefer+1,reason:'说清楚操作入口'}
      }else{
        assert.equal(typeof prompt.text,'string')
        reply={decision:prompt.last?'finish':'continue',quote:prompt.text.slice(0,12),reason:'检查操作入口',retelling:'要核对客户端设置',action:'收藏'}
      }
      calls.push({stage:prompt.stage|| (prompt.card?'card':'vote'),objective:prompt.objective||null,keys:Object.keys(prompt),model:data.model})
      res.writeHead(200,{'Content-Type':'application/json'})
      res.end(JSON.stringify({choices:[{message:{content:JSON.stringify(reply)}}]}))
    }catch(e){issues.push(e.message);res.writeHead(400);res.end()}
  })
  await new Promise(resolve=>fix.listen(0,'127.0.0.1',resolve))
  const api='/api/review/creator/xhs'
  const wait=async(action,suffix='')=>{
    const [res]=await Promise.all([page.waitForResponse(r=>r.url().endsWith(api+suffix),{timeout:40000}),action()])
    assert.equal(res.status(),200,await res.text())
    return res.json()
  }
  const shot=async(name,locator)=>{
    if(locator)await locator.evaluate(el=>el.scrollIntoView({block:'start'}))
    await page.screenshot({path:path.join(out,name+'.png')})
  }
  async function fit(width){
    await page.setViewportSize({width,height:width===1440?940:820})
    const overflow=await box.evaluate(el=>[el,...el.querySelectorAll('.xn-layout,.xn-fields,.xn-input,.xn-output,.xn-switch,.xn-person-edit,.xn-variant,.xn-more')].filter(n=>n.clientWidth&&n.scrollWidth-n.clientWidth>3).map(n=>[n.className,n.clientWidth,n.scrollWidth]))
    assert.deepEqual(overflow,[])
  }
  try{
    if(sidebar){
      await page.locator('#connPanel summary').click()
      await page.fill('#baseUrl','http://127.0.0.1:'+fix.address().port+'/v1')
      await page.fill('#chatModel','fixture-note')
      await page.locator('#connPanel summary').click()
    }else{
    await page.goto(url+'/#creator/xhs')
    await page.evaluate(base=>localStorage.setItem('trueintent-provider-v2',JSON.stringify({base_url:base,chat_model:'fixture-note',enable_vision:false})), 'http://127.0.0.1:'+fix.address().port+'/v1')
    await page.reload()
    }
    await fit(1440)
    const first=await wait(()=>btn('知识轮播').click())
    assert.equal(first.decision.objective,'save')
    assert.equal(first.pages.length,2)
    assert(!first.findings.some(f=>f.code==='topic_missing'))
    await box.locator('.xn-decision').waitFor()
    await shot('knowledge',box)
    await field('主要目标').selectOption('comment')
    const comments=await wait(()=>btn('复检当前稿').click())
    assert.notEqual(comments.drafts.lead,first.drafts.lead)
    assert.equal(comments.decision.state,'keep')
    await field('主要目标').selectOption('save')
    await field('笔记标题').fill('千问4设置在哪？')
    await field('封面大字').fill('排查重复操作')
    const second=await wait(()=>btn('复检当前稿').click())
    assert.deepEqual(second.pages,first.pages)
    await btn('读者盲测').click()
    await btn('添加读者').click()
    await field('模拟读者 2').fill('刚开始使用的开发者')
    await box.getByLabel(/固定标题或封面/).check()
    const estimate=await wait(()=>btn('预估调用量').click(),'/panel/estimate')
    assert.equal(estimate.factor,'bundle')
    assert.equal(calls.length,0)
    assert(await btn('开始逐页试读').isDisabled())
    await box.getByLabel(/确认本次向/).check()
    if(sidebar){
      await page.locator('#connPanel summary').click()
      await page.fill('#chatModel','changed-model')
      await btn('开始逐页试读').waitFor({state:'detached'})
      await page.fill('#chatModel','fixture-note')
      await page.locator('#connPanel summary').click()
      await wait(()=>btn('预估调用量').click(),'/panel/estimate')
      assert(await btn('开始逐页试读').isDisabled())
      await box.getByLabel(/确认本次向/).check()
    }
    await field('模拟读者 2').fill('想核对配置的开发者')
    assert.equal(await btn('开始逐页试读').count(),0)
    const receipt=await wait(()=>btn('预估调用量').click(),'/panel/estimate')
    assert.notEqual(receipt.fingerprint,estimate.fingerprint)
    await box.getByLabel(/确认本次向/).check()
    const run=await wait(()=>btn('开始逐页试读').click(),'/panel/run')
    assert.deepEqual(issues,[])
    assert.equal(run.calls,calls.length)
    assert.equal(run.summary.valid,2,JSON.stringify(run))
    assert.equal(run.pick,'B')
    assert.equal(run.results[0].cross.length,4)
    assert(!calls.some(c=>c.stage!=='vote'&&c.objective))
    await btn('导出试读记录').waitFor()
    await fit(1440)
    await shot('readers',box)
    await fit(360)
    await shot('readers-mobile',box.locator('.xn-person').first())
    const [dl]=await Promise.all([page.waitForEvent('download'),btn('导出试读记录').click()])
    const recorded=await require('node:fs/promises').readFile(await dl.path(),'utf8')
    assert(!recorded.includes('api_key')&&!recorded.includes('base_url'))
    await btn('图文复盘').click()
    await box.locator('.xo').waitFor()
    assert.equal(await field('A 标题').inputValue(), '千问4越聊越笨？先查历史思考')
    assert.equal(await field('B 标题').inputValue(), '千问4设置在哪？')
    assert.equal(await field('预期方向').inputValue(),'B')
    await btn('笔记诊断').click()
    await btn('退出示例').click()
    const shop=await wait(()=>btn('陶艺体验').click())
    assert(shop.decision.source.includes('336'))
    await fit(1440)
    await shot('consult',box)
    await field('正文与话题').fill('本周末体验陶艺，到店取件。')
    await wait(()=>btn('复检当前稿').click())
    await box.locator('.xn-lost').first().waitFor()
    assert.deepEqual(errors,[])
    save('goals-flow.json',{fixture:'local scripted HTTP replies',first,comments,second,receipt,run,calls,shop,errors,steps})
    console.log('Goals, page-by-page panel and handoff passed',calls.length,'scripted HTTP requests')
  }finally{
    await page.evaluate(()=>localStorage.removeItem('trueintent-provider-v2'))
    fix.closeAllConnections()
    await new Promise(resolve=>fix.close(resolve))
  }
}
