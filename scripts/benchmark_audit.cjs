/* Same 40 synthetic documents, browser uploads, real HTTP and reading the generated export blob.
   Usage: node scripts/benchmark_audit.cjs <new output directory> [single|both] */
const fs = require('node:fs')
const path = require('node:path')
const http = require('node:http')
const { spawn, spawnSync } = require('node:child_process')
const { createHash } = require('node:crypto')
const assert = require('node:assert/strict')
const { chromium } = require('../frontend/node_modules/playwright')
const root = path.resolve(process.env.TI_BENCH_ROOT || path.join(__dirname, '..'))
const out = path.resolve(process.argv[2])
const singleOnly = process.argv[3] === 'single'
const flowOnly = process.argv[3] === 'flow'
const sleep = ms => new Promise(resolve => setTimeout(resolve, ms))
const sha = x => createHash('sha256').update(JSON.stringify(x)).digest('hex')
const save = (name, o) => fs.writeFileSync(path.join(out, name), JSON.stringify(o, null, 2))
const now = '2026-06-10T11:00:00+08:00'
function fixture(i) {
  const sku = 'AC-' + (100 + i)
  const amount = 2996 + (i % 4)
  const condition = ['须交旧','须领券','仅限会员','高空作业另收100元/台','仅限北京'][i % 5]
  const scope = { platform:['jd','tmall','douyin','pdd'][i % 4], shop:'fixture', product_id:sku, sku_id:sku, specs:'1.5匹',
    region:'北京', quantity:1, channel:'app', eligibility:'已确认', service:'标准', period:'2026-06-10' }
  const text = '到手价'+amount+'元'
  const req = {scan_version:2,scope,source_ref:'page-'+i,observed_at:now,qualifications:{member:true,trade_in:true,coupon:true},
    visible_stimulus:{display_title: (i>=20 && i%2 ? '到手价2499元' : text)+'，'+condition},
    candidate_copy: i<20 ? text : text+'，'+condition,
    evidence:[{scope,source_ref:'check-'+i,source_kind:'verified_checkout',evidence_id:'proof-'+i,
      observed_at:now,review_state:'confirmed',amount_fen:amount*100,mandatory_conditions:[condition]}]}
  return {name:sku+'.json',mimeType:'application/json',buffer:Buffer.from(JSON.stringify({request:req,analysis:{analysis_id:'discard-this'}}))}
}
const files = Array.from({length:40}, (_,i)=>fixture(i))
function metrics(list) {
  const byId = list.slice().sort((a,b)=>a.source_ref.localeCompare(b.source_ref))
  assert.equal(new Set(list.map(x=>x.source_ref)).size, 40)
  assert.equal(list.filter(x=>x.gap_fen>0).length,10)
  const used = list.filter(x=>!!x.usable_copy)
  const isMissing = x=>Number(x.source_ref.split('-')[1])<20
  return {input_sha256:sha(files.map(f=>f.buffer.toString())), documents:list.length,
    pricing_sha256:sha(byId.map(x=>[x.analysis_id,x.verification_state,x.verified_price_fen,x.advertised_price_fen,x.gap_fen,x.findings.map(f=>f.code)])),
    omitted_condition_usable:used.filter(isMissing).length, complete_usable:used.filter(x=>!isMissing(x)).length,
    detected_understatements:list.filter(x=>x.gap_fen>0).length}
}
async function download(page, button) {
  const event=page.waitForEvent('download')
  await button.click()
  return JSON.parse(fs.readFileSync(await (await event).path(),'utf8'))
}
async function exported(page, button) {
  // Avoid the OS download manager in the timed loop. The flow test exercises actual downloads separately.
  await page.evaluate(()=>{
    window.exportedReport=new Promise((resolve,reject)=>{
      const timeout=setTimeout(()=>reject(new Error('export did not complete')),12000)
      const receive=event=>{
        const a=event.target
        if(!(a instanceof HTMLAnchorElement) || !a.download || !a.href.startsWith('blob:'))return
        event.preventDefault()
        fetch(a.href).then(r=>r.text()).then(resolve,reject).finally(()=>clearTimeout(timeout))
      }
      // These download links are detached from the document.
      const click=HTMLAnchorElement.prototype.click
      HTMLAnchorElement.prototype.click=function(){
        HTMLAnchorElement.prototype.click=click
        this.addEventListener('click',receive,{once:true})
        return click.call(this)
      }
    })
  })
  await button.click()
  return JSON.parse(await page.evaluate(()=>window.exportedReport))
}
async function runSingle(page, docs) {
  const list=[]
  const input=page.getByLabel('重算侧栏报告',{exact:false})
  for (const f of docs) {
    const [response]=await Promise.all([page.waitForResponse(r=>r.url().endsWith('/api/compliance/scan')),input.setInputFiles(f)])
    assert.equal(response.status(),200)
    const file=await exported(page,page.getByRole('button',{name:'导出核对报告',exact:true}))
    assert.equal(file.analysis.source_ref,JSON.parse(f.buffer.toString()).request.source_ref)
    list.push(file.analysis)
  }
  return list
}
async function runBatch(page, docs) {
  const [response]=await Promise.all([
    page.waitForResponse(r=>r.url().endsWith('/api/compliance/batch')),
    page.locator('#audit-json').setInputFiles(docs)
  ])
  assert.equal(response.status(),200)
  const file=await exported(page,page.locator('#audit-export'))
  assert.equal(file.rows.length,docs.length)
  return file.rows.map(x=>x.result)
}
async function main(){
  fs.mkdirSync(path.dirname(out),{recursive:true})
  fs.mkdirSync(out)
  const scratch=path.resolve(__dirname,'../.tmp')
  fs.mkdirSync(scratch,{recursive:true})
  const tmp=fs.mkdtempSync(path.join(scratch,'audit-'))
  const probe=http.createServer()
  await new Promise(r=>probe.listen(0,'127.0.0.1',r))
  const port=probe.address().port
  await new Promise(r=>probe.close(r))
  const url='http://127.0.0.1:'+port
  const shutdown=path.join(tmp,'shutdown')
  const server=spawn(process.env.PYTHON_BINARY || 'python',['-c',[
    'import pathlib,sys,uvicorn',
    'class Test(uvicorn.Server):',
    '    async def on_tick(self,n): return pathlib.Path(sys.argv[2]).exists() or await super().on_tick(n)',
    "Test(uvicorn.Config('trueintent.api:app', host='127.0.0.1',port=int(sys.argv[1]),access_log=False)).run()"].join('\n'),String(port),shutdown],
    {cwd:root,windowsHide:true,stdio:['ignore','ignore','inherit'],env:{...process.env,PYTHONPATH:path.join(root,'backend'),TRUEINTENT_DB:path.join(tmp,'test.sqlite3')}})
  let browser,finished=false
  try{
    for(let i=0;i<160;i++){
      if(await fetch(url+'/api/health').then(r=>r.ok).catch(()=>false))break
      if(server.exitCode!=null||i===159)throw Error('No isolated API')
      await sleep(250)
    }
    if(process.argv[3]==='xhs-sidebar'){
      const sidebar=path.resolve(process.env.SIDEBAR_PATH||path.join(root,'extensions/chrome-sidebar'))
      browser=await chromium.launchPersistentContext(path.join(tmp,'mv3'),{
        channel:'chromium',headless:true,executablePath:process.env.CHROME_PATH||chromium.executablePath(),
        viewport:{width:400,height:940},timezoneId:'Asia/Shanghai',acceptDownloads:true,
        args:['--disable-extensions-except='+sidebar,'--load-extension='+sidebar,'--disable-background-networking','--disable-background-timer-throttling']
      })
      await require('./xhs_sidebar_flow.cjs')({browser,url,save,out})
      finished=true
      return
    }
    browser=await chromium.launch({executablePath:chromium.executablePath(),headless:true, args:['--disable-background-timer-throttling','--disable-renderer-backgrounding']})
    const single=await browser.newPage({acceptDownloads:true,viewport:{width:1440,height:940}})
    const errors=[]
    const open=async p=>{
      p.setDefaultTimeout(12000)
      p.on('pageerror',e=>errors.push(e.message))
      await p.goto(url)
    }
    await open(single)
    if(process.argv[3]==='xhs') {
      await require('./xhs_flow.cjs')({page:single,save,out,errors,url})
      await require('./xhs_goals_flow.cjs')({page:single,save,out,errors,url})
      await require('./xhs_outcomes_flow.cjs')({page:single,save,out,errors,url})
      finished=true
      return
    }
    if(process.argv[3]==='offers') {
      await require('./offer_flow.cjs')({page:single,save,out,errors,download})
      finished=true
      return
    }
    await single.getByRole('button',{name:'免模型快扫',exact:true}).click()
    const batch=singleOnly?null:await browser.newPage({viewport:{width:1440,height:940}})
    if(batch){
      await open(batch)
      await batch.locator('#audit-open').click()
    }
    if(flowOnly) {
      await require('./audit_flow.cjs')({batch,files,download,out,url,errors,save})
      finished=true
      return
    }
    await runSingle(single,files.slice(-1))
    if(batch)await runBatch(batch,files.slice(-1))
    const record={browser:browser.version(),mode:singleOnly?'previous-single':'paired',single_ms:[],batch_ms:[]}
    for(let i=0;i<5;i++){
      for(const kind of (i%2 ? ['batch','single']:['single','batch'])){
        if(!batch && kind==='batch')continue
        const page=kind==='single'?single:batch
        await page.bringToFront()
        if(kind==='batch')await batch.getByRole('button',{name:'导入新批次'}).click()
        const start=performance.now()
        const list=kind==='single'?await runSingle(page,files):await runBatch(page,files)
        const elapsed=+(performance.now()-start).toFixed(2)
        record[kind+'_ms'].push(elapsed)
        const stat=metrics(list)
        if(record.metrics)assert.deepEqual(stat,record.metrics)
        record.metrics=stat
        if(!singleOnly){
          assert.equal(stat.omitted_condition_usable,0)
          assert.equal(stat.complete_usable,20)
        }
        console.log(kind,elapsed,stat.omitted_condition_usable,stat.complete_usable)
      }
    }
    const median=a=>a.slice().sort((x,y)=>x-y)[2]
    record.single_median_ms=median(record.single_ms)
    if(batch){
      record.batch_median_ms=median(record.batch_ms)
      record.ratio=record.single_median_ms/record.batch_median_ms
    }
    assert.deepEqual(errors,[])
    save('benchmark.json',record)
    if(batch)await require('./audit_flow.cjs')({batch,files,download,out,url,errors,save})
    finished=true
  } catch (error) {
    console.error('Audit failed before browser cleanup',error)
    throw error
  } finally {
    fs.writeFileSync(shutdown,'')
    if(browser) {
      // On Windows a dead Chromium process can keep the Playwright pipe open.
      // Bound the wait only when all children have already exited. Never kill a browser by name.
      const guard=process.platform==='win32'?setTimeout(()=>{
        const check=spawnSync('powershell.exe',['-NoProfile','-Command',[
          "$ErrorActionPreference='Stop'",
          "$children=Get-CimInstance Win32_Process -Filter ('ParentProcessId='+$env:TI_AUDIT_PID)",
          "foreach ($child in $children) {",
          " if ($child.ProcessId -eq $PID) { continue }",
          " $p=Get-Process -Id $child.ProcessId -ErrorAction SilentlyContinue",
          " if ($p -and !$p.HasExited) { exit 1 }",
          "}",
        ].join('\n')],{windowsHide:true,timeout:10000,env:{...process.env,TI_AUDIT_PID:String(process.pid)}})
        save('cleanup.json',{timeout:true,child_check:check.status,assertions_complete:finished})
        process.exit(finished && check.status===0 ? 0 : 1)
      },15000):null
      try {await browser.close()} finally {if(guard)clearTimeout(guard)}
    }
  }
}
main().catch(e=>{console.error(e);process.exitCode=1})
