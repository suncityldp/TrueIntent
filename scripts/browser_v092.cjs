/* Offline MV3 integration. All product pages and model responses are synthetic. */
const {chromium}=require("../frontend/node_modules/playwright");
const fs=require("node:fs");
const path=require("node:path");
const http=require("node:http");
const os=require("node:os");
const {spawn,spawnSync}=require("node:child_process");
const assert=require("node:assert/strict");
const root=path.resolve(__dirname,"..");
const sidebar=path.resolve(process.env.SIDEBAR_PATH||path.join(root,"extensions/chrome-sidebar"));
const out=path.resolve(process.env.JOURNEY_OUTPUT||path.join(root,"reports/v092/browser",Date.now().toString()));
const tmp=path.join(root,".tmp");fs.mkdirSync(tmp,{recursive:true});
const work=fs.mkdtempSync(path.join(tmp,"mv3-"));
const pause=ms=>new Promise(resolve=>setTimeout(resolve,ms));
const website=http.createServer((req,res)=>{
  const name=req.url.slice(1);
  if(name==="v1/chat/completions"){
    res.setHeader("Content-Type","application/json");
    res.end(JSON.stringify({choices:[{message:{role:"assistant",content:JSON.stringify({step_action:"continue",perceived_price_now:2499})}}]}));
    return;
  }
  if(!/^(jd|pdd|tmall|douyin)-(dynamic|partial)$/.test(name)){res.end("");return}
  res.setHeader("Content-Type","text/html;charset=utf-8");
  res.end(fs.readFileSync(path.join(root,"examples/v092/platforms",name+".html")));
});
async function port(server){
  await new Promise(resolve=>server.listen(0,"127.0.0.1",resolve));
  return server.address().port;
}
let backend,ctx;
const network=[], errors=[], checks=[];
async function main(){
  fs.mkdirSync(out,{recursive:true});
  const fixtureURL="http://127.0.0.1:"+await port(website);
  let server=process.env.JOURNEY_URL;
  if(!server){
    const probe=http.createServer();
    const available=await port(probe);await new Promise(resolve=>probe.close(resolve));
    server="http://127.0.0.1:"+available;
    const python=process.env.PYTHON_BINARY||path.join(root,".venv",os.platform()==="win32"?"Scripts/python.exe":"bin/python");
    const startServer=[
      "import sys, pathlib, uvicorn",
      "class Server(uvicorn.Server):",
      "    async def on_tick(self, n):",
      "        return pathlib.Path(sys.argv[2]).exists() or await super().on_tick(n)",
      "Server(uvicorn.Config('trueintent.api:app',host='127.0.0.1',port=int(sys.argv[1]),access_log=False)).run()",
    ].join("\n");
    backend=spawn(python,["-c",startServer,String(available),path.join(work,"shutdown")],{
      cwd:root,env:{...process.env,PYTHONPATH:path.join(root,"backend"),PYTHONUTF8:"1",TRUEINTENT_DB:path.join(work,"db.sqlite3")},
      windowsHide:true,stdio:["ignore","ignore","inherit"]});
  }
  const target=new URL(server);
  assert.ok(["127.0.0.1","localhost"].includes(target.hostname));
  server=target.origin;
  for(let i=0;i<160;i++){
    if(await fetch(server+"/api/health").then(res=>res.ok).catch(()=>false)) break;
    if(i===159||backend?.exitCode!=null) throw Error("isolated backend unavailable");
    await pause(250);
  }
  ctx=await chromium.launchPersistentContext(path.join(work,"profile"),{
    channel:"chromium", headless:true,executablePath:process.env.CHROME_PATH||chromium.executablePath(),
    args:["--disable-extensions-except="+sidebar,"--load-extension="+sidebar,"--disable-background-networking"],
    acceptDownloads:true,viewport:{width:1440,height:980},timezoneId:"Asia/Shanghai",
  });
  const worker=ctx.serviceWorkers()[0]||await ctx.waitForEvent("serviceworker");
  const extensionID=new URL(worker.url()).hostname;
  assert.equal(await worker.evaluate(()=>chrome.runtime.getManifest().manifest_version),3);
  const desktop=await ctx.newPage();
  desktop.setDefaultTimeout(10000);
  desktop.on("pageerror",e=>errors.push(String(e)));
  await desktop.setViewportSize({width:1440,height:1060});
  await desktop.goto(server);
  await desktop.click("#quote-open");
  await desktop.click("#quote-demo");
  assert.equal(await desktop.innerText("#quote-now"),"3060.00");
  assert.equal(await desktop.innerText("#quote-total"),"3180.00");
  assert.equal(await desktop.innerText("#quote-gap"),"60.00");
  const exportedQuote=desktop.waitForEvent("download");
  await desktop.click("#quote-export");
  const quote=JSON.parse(fs.readFileSync(await (await exportedQuote).path(),"utf8"));
  const scenario=quote.report.scenarios[0];
  assert.deepEqual([scenario.checkout_pay_now_fen,scenario.total_cost_to_use_fen,scenario.advertised_gap_fen,scenario.budget_shortfall_fen],[306000,318000,10000,6000]);
  assert.ok(scenario.money_flows.some(f=>f.kind==="card"&&f.amount_fen===10000));
  await desktop.screenshot({path:path.join(out,"quote.png")});
  await desktop.selectOption("#quote-grant","false");
  await desktop.waitForFunction(()=>document.getElementById("quote-now")?.innerText==="3600.00");
  assert.equal(await desktop.innerText("#quote-gap"),"600.00");
  await desktop.selectOption("#quote-grant","unknown");
  await desktop.waitForFunction(()=>document.querySelectorAll(".q92 article").length===2);
  assert.deepEqual((await desktop.locator(".q92-values > div:first-child strong").allInnerTexts()).sort(),["3060.00","3600.00"]);
  await desktop.keyboard.press("Escape");
  checks.push({case:"E2E-2",checkout_fen:scenario.checkout_pay_now_fen,gap_fen:scenario.budget_shortfall_fen,unknown_scenarios:2});
  await desktop.getByRole("button",{name:"免模型快扫",exact:true}).click();
  let sidebarReport;
  await worker.evaluate(serverUrl=>chrome.storage.local.set({serverUrl}),server);
  const panel=await ctx.newPage();
  panel.setDefaultTimeout(8000);
  panel.on("pageerror",e=>errors.push(String(e)));
  panel.on("request",req=>{
    if(new URL(req.url()).pathname==="/api/compliance/scan"){
      const data=req.postDataJSON();
      network.push({scan_version:data.scan_version,sku_id:data.scope.sku_id,source_kind:data.evidence[0]?.source_kind||null,amount_fen:data.evidence[0]?.amount_fen??null});
    }
  });
  await panel.goto("chrome-extension://"+extensionID+"/sidepanel.html");
  await panel.waitForFunction(()=>document.getElementById("healthBadge").textContent==="服务已连接");
  const product=await ctx.newPage();
  const go=async name=>{await product.goto(fixtureURL+"/"+name);await product.bringToFront();await pause(100)};
  const press=async selector=>panel.locator(selector).press("Enter");
  const capture=async()=>{
    await press("#grabBtn");
    await panel.waitForFunction(()=>!!Capture.state.capture?.context);
    return panel.evaluate(()=>Capture.state.capture);
  };
  const scan=async()=>{
    await press("#runComplianceBtn");
    await panel.waitForFunction(()=>!!Capture.state.analysis&&!document.getElementById("runComplianceBtn").disabled);
    return panel.evaluate(()=>Capture.state.analysis);
  };
  for(const width of [360,390,1440]){
    await panel.setViewportSize({width,height:980});
    await go("jd-dynamic");
    await product.evaluate(w=>document.getElementById("product-intro").dataset.period="demo-"+w,width);
    const page=await capture();
    assert.equal(page.candidates[0].amount_fen,249900);
    assert.ok(!page.snippet.includes("¥99"));
    assert.equal(await panel.inputValue("#compTrueNetPrice"),"");
    await press("#auditScope");
    const first=await scan();assert.equal(first.verification_state,"unverified");
    assert.equal(network.at(-1).amount_fen,null);
    await panel.selectOption("#compKind","local_ocr");
    await panel.fill("#compRef",page.source_ref);
    await panel.fill("#compTime","2026-05-01T10:00");
    await panel.fill("#compTrueNetPrice","2499");
    assert.equal((await scan()).verification_state,"unverified");
    await panel.selectOption("#compKind","verified_checkout");
    await panel.fill("#compRef","independent-checkout");
    await panel.fill("#compTrueNetPrice","2999");
    const verified=await scan();
    assert.equal(verified.gap_fen,50000);
    assert.equal(network.at(-1).amount_fen,299900);
    assert.ok((await panel.textContent("#complianceResultBox")).includes("500.00"));
    assert.equal(await panel.evaluate(()=>document.documentElement.scrollWidth<=innerWidth),true);
    await panel.screenshot({path:path.join(out,"audit-"+width+".png"),fullPage:true});
    const download=panel.waitForEvent("download");
    await press("#exportScan");
    const file=await download;
    const report=JSON.parse(fs.readFileSync(await file.path(),"utf8"));
    sidebarReport=report;
    assert.equal(report.analysis.gap_fen,50000);
    assert.equal(report.request.evidence[0].source_ref,"independent-checkout");
    await press("#makeDraft");
    await panel.waitForFunction(()=>Capture.state.analysis?.usable_copy==="到手价2999元");
    assert.equal(await panel.inputValue("#copyB"),"到手价2999元");
    await product.evaluate(()=>{
      document.querySelector(".sku-name").textContent="空调 B";
      document.querySelector(".p-price").textContent="到手价 ¥3599";
      document.getElementById("product-intro").dataset.productId="AC-B";
    });
    assert.equal((await capture()).candidates[0].amount_fen,359900);
    for(const field of ["compRef","compTrueNetPrice","copyB"]) assert.equal(await panel.inputValue("#"+field),"");
    assert.equal(await panel.inputValue("#title"),"空调 B");
    await product.reload();await pause(150);
    await product.evaluate(w=>document.getElementById("product-intro").dataset.period="demo-"+w,width);
    await capture();
    assert.equal(await panel.inputValue("#compTrueNetPrice"),"2999");
    assert.equal((await scan()).gap_fen,50000);
    assert.ok(await panel.evaluate(async()=>Object.values(await chrome.storage.local.get(null)).some(x=>x?.analysis?.gap_fen===50000)));
    checks.push({width,cases:["A01","A03","A04","A06","A07","K06","E2E-1"]});
  }
  for(const site of ["jd","tmall","douyin","pdd"]){
    for(const variant of ["dynamic","partial"]){
      await go(site+"-"+variant);
      if(site==="jd"&&variant==="dynamic"){
        await product.evaluate(()=>{
          document.querySelector(".p-price").textContent="¥3299";
          setTimeout(()=>document.querySelector(".coupon-layer").hidden=false,150);
        });
      }
      const c=await capture();
      assert.equal(c.adapter,site);
      assert.equal(await product.evaluate(()=>globalThis.__tiEndObservation),undefined);
      if(variant==="partial"){
        assert.ok(c.reasons.includes("sku_layer_not_observed"));
        assert.equal(c.observed_count,0);
        await product.evaluate(()=>document.querySelector("h1").setAttribute("data-login-mask",""));
        const masked=await capture();
        assert.ok(masked.reasons.includes("login_mask"));assert.equal(masked.snippet,"");
      }else if(site==="jd"){
        assert.deepEqual(c.rows.map(r=>r.amount_fen),[329900,299900,null]);
        assert.match(c.rows[1].text,/仅限会员/);
      }else if(site==="tmall"){
        assert.deepEqual(c.rows.map(r=>r.amount_fen),[199900,229900,null,229900,289900]);
        await product.evaluate(()=>{
          const [a,b]=document.querySelectorAll("li");a.className="";b.className="tb-selected";
          setTimeout(()=>{const p=document.querySelector(".tb-rmb-num");p.dataset.skuId="AC2";p.textContent="¥2899"},450);
        });
        const switched=await capture();
        assert.equal(switched.scope.sku_id,"AC2");
        assert.equal(switched.rows[1].amount_fen,289900);
        assert.equal(switched.previousRows[1].amount_fen,229900);
        assert.ok(!switched.snippet.includes("2299"));
      }else if(site==="douyin"){
        assert.equal(c.rows[0].amount_fen,199900);
        assert.equal(c.rows[1].amount_fen,99900);
        assert.equal(c.rows[1].eligibility,"live_unknown");
        assert.ok(!c.rows.some(r=>r.amount_fen===100));
      }else{
        assert.deepEqual(c.rows.map(r=>r.amount_fen),[219900,199900,null,1900,159900]);
        assert.equal(c.matrix.lowest.amount_fen,199900);
        assert.equal(c.rows[1].eligibility,"group_unknown");
      }
      checks.push({site,variant,count:c.observed_count});
    }
  }
  await go("jd-dynamic");
  await press("#captureDemo");
  assert.equal(await panel.evaluate(()=>Capture.inputs().source_kind),"synthetic");
  const fresh=await capture();
  assert.equal(fresh.adapter,"jd");
  assert.equal(await panel.evaluate(()=>Capture.inputs().source_kind),"page_capture");
  assert.equal(await panel.inputValue("#compTrueNetPrice"),"");
  const pending=panel.evaluate(()=>Capture.grab({quietMs:1100}));
  await pause(100);
  await panel.evaluate(()=>chrome.storage.session.set({captureWorkerGeneration:crypto.randomUUID()}));
  assert.equal((await pending).ok,false);
  await product.evaluate(()=>{
    const hidden=document.createElement("span");hidden.className="p-price";hidden.hidden=true;
    hidden.textContent="HIDDEN_MARK ¥899";document.body.append(hidden);
    document.querySelector(".p-price").textContent="到手价 ¥2499 https://example.invalid/link?secret=SECRET_MARK";
  });
  const privateTest=await capture();
  assert.doesNotMatch(JSON.stringify(privateTest),/HIDDEN_MARK|SECRET_MARK/);
  const inactive=panel.evaluate(()=>Capture.grab({quietMs:1000}));
  await pause(100);
  await desktop.bringToFront();
  assert.equal((await inactive).ok,false);
  await product.bringToFront();await pause(120);
  const late=panel.evaluate(()=>Capture.grab({quietMs:950}));
  await pause(120);
  await product.evaluate(()=>history.pushState({},"","/spa"));
  await pause(120);
  assert.equal((await late).ok,false);
  assert.equal(await panel.inputValue("#compTrueNetPrice"),"");
  await go("jd-dynamic");
  const delayed=panel.evaluate(()=>Capture.grab({quietMs:950}));
  await pause(100);await go("pdd-dynamic");await capture();
  assert.equal((await delayed).ok,false);
  assert.equal(await panel.inputValue("#title"),"拼多多空调");
  assert.deepEqual(errors,[]);
  checks.push({case:"A10",stale:false,worker_generation:true,tab_change:true,synthetic_separate:true});
  await desktop.getByLabel("重算侧栏报告",{exact:false}).setInputFiles({
    name:"scan.json",mimeType:"application/json",buffer:Buffer.from(JSON.stringify(sidebarReport))});
  await desktop.getByText(sidebarReport.analysis.analysis_id,{exact:false}).waitFor();
  const desktopDownload=desktop.waitForEvent("download");
  await desktop.getByRole("button",{name:"导出核对报告",exact:true}).click();
  const desktopReport=JSON.parse(fs.readFileSync(await (await desktopDownload).path(),"utf8"));
  assert.deepEqual(desktopReport.analysis,sidebarReport.analysis);
  await desktop.screenshot({path:path.join(out,"desktop-scan.png"),fullPage:true});
  checks.push({case:"K02",same_analysis:true});
  assert.deepEqual(errors,[]);
  await require("./journey_v092_browser.cjs")({base:server,out,context:ctx});
  await require("./campaign_v092_browser.cjs")({base:server,out,context:ctx});
}
main().catch(error=>{console.error(error);process.exitCode=1}).finally(async()=>{
  if(backend)fs.writeFileSync(path.join(work,"shutdown"),"");
  website.close();
  fs.writeFileSync(path.join(out,"mv3.json"),JSON.stringify({checks,network,errors,passed:!process.exitCode},null,2));
  console.log(JSON.stringify({checks,requests:network.length,errors}));
  if(!ctx)return;
  // Windows may leave a browser handle pending after the test window has exited.
  // Only clean a child with this run's random profile. Never search by executable name alone.
  const guard=setTimeout(()=>{
    const command=[
      "$ErrorActionPreference='Stop'",
      "$children=Get-CimInstance Win32_Process -Filter ('ParentProcessId='+$env:TI_TEST_PID)",
      "foreach ($p in $children) {",
      " if ($p.ProcessId -eq $PID) { continue }",
      " if ($p.Name -ne 'chrome.exe' -or !$p.CommandLine.Contains($env:TI_TEST_PROFILE)) { throw 'unexpected remaining child' }",
      " $proc=Get-Process -Id $p.ProcessId -ErrorAction SilentlyContinue",
      " if ($proc) { Stop-Process -InputObject $proc -Force -ErrorAction Stop }",
      "}",
    ].join("\n");
    const check=spawnSync("powershell.exe",["-NoProfile","-Command",command],{windowsHide:true,timeout:10000,
      env:{...process.env,TI_TEST_PID:String(process.pid),TI_TEST_PROFILE:path.join(work,"profile")}});
    console.warn("Chromium close timeout. Isolated Windows cleanup returned "+check.status);
    if(check.status!==0)console.warn(check.stderr?.toString());
    fs.writeFileSync(path.join(out,"cleanup.json"),JSON.stringify({timed_out:true,isolated_cleanup_exit:check.status}));
    process.exit(check.status===0?(process.exitCode||0):1);
  },20000);
  if(os.platform()!=="win32")clearTimeout(guard);
  try {await ctx.close()} finally {clearTimeout(guard)}
});
