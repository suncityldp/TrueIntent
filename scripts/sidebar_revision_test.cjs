// Exercise shipped MV3 handlers with in-memory browser services and explicit API responses.
const assert = require("node:assert/strict");
const vm = require("node:vm");
const fs = require("node:fs");
const path = require("node:path");
const { webcrypto } = require("node:crypto");

const panel = path.resolve(__dirname, "../extensions/chrome-sidebar");
const records = {}, elements = {};
const el = name => elements[name] ??= {
  get value() { return this.raw ?? ""; },
  set value(v) { this.raw = String(v); },
  replaceChildren() { this.textContent = ""; },
  addEventListener(type, callback) { this[type] = callback; },
  classList: { add() {}, remove() {}, toggle() {} },
};
const tick = () => new Promise(resolve => setImmediate(resolve));
const scope = {
  platform:"jd", shop:"shop", product_id:"AC", sku_id:"A", specs:"1.5匹", quantity:1,
  region:"北京", channel:"web", eligibility:"standard", service:"standard", currency:"CNY", period:"demo",
};
const candidate = "到手价2999元，打孔另计";
const ready = {status:"ready", text:candidate, reasons:[]};
let verdict = ready, usable = candidate, resolveHost, delayHost = false, hostCalls = 0;
let changeTab;
const context = vm.createContext({
  window: {addEventListener() {}},
  document: {getElementById:el, addEventListener() {}},
  crypto:webcrypto, structuredClone, AbortController, setTimeout, clearTimeout, addEventListener() {},
  chrome: {
    storage: {
      local: {get:async()=>records, set:async data=>Object.assign(records, data)},
      onChanged:{addListener() {}},
    },
    tabs: {
      query:async()=>[{id:1, url:"https://example.invalid/ac"}],
      onUpdated:{addListener() {}},
      onActivated:{addListener(fn) { changeTab = fn; }},
    },
    scripting:{executeScript:async({args})=>[{documentId:"demo", result:{
      scope:{...scope}, title:"空调", snippet:"2499元", source_ref:args[0].requestId, rows:[],
      observed_at:"2026-06-01T00:00:00+08:00", observed_count:0, reasons:[],
    }}]},
  },
  fetch:async (url, options)=>{
    const request = JSON.parse(options.body);
    if (url.endsWith("/host-judging/prepare")) {
      hostCalls++;
      if (delayHost) await new Promise(resolve=>{resolveHost=resolve;});
      return {ok:true, json:async()=>({scenario:request.scenario, packet_id:"packet", tasks:[{test:candidate}]})};
    }
    assert.ok(url.endsWith("/compliance/scan"));
    return {ok:true, json:async()=>({
      scan_version:2, analysis_id:"a", verification_state:"verified", verified_price_fen:299900,
      evidence:request.evidence, unsupported_claims:[], findings:[], gap_fen:50000,
      draft:[{text:"未复核的权益"}], revision_check:verdict, usable_copy:usable,
    })};
  },
});
for (const name of ["capture-v092.js", "sidepanel.js", "sidepanel-v08.js"]) {
  vm.runInContext(fs.readFileSync(path.join(panel, name), "utf8"), context, {filename:name});
}
const capture = vm.runInContext("Capture", context);
const compare = () => context.window.TI.buildAbExperimentPayload(false);
capture.init();
context.window.TI_V08.init();

async function main() {
  // Legacy hand-written exploratory A/B has no verified evidence or generated B.
  el("price").value = "2999"; el("copyA").value = "原文"; el("copyB").value = "改稿";
  assert.equal(compare().product.ground_truth_ledger, null);
  assert.ok((await capture.grab()).ok);
  el("compRef").value = "receipt"; el("compKind").value = "verified_checkout";
  el("compTime").value = "2026-05-01T00:00"; el("compTrueNetPrice").value = "2999";
  el("compConditions").value = "打孔另计";
  await capture.scan();
  assert.equal(el("makeDraft").disabled, false);
  el("makeDraft").onclick();
  await tick();
  assert.equal(el("copyB").value, candidate); // use the approved copy, never the raw facts
  assert.equal(compare().variants[1].copy, candidate);
  el("hostScenario").value = "ab_compare";
  el("hostPrepareBtn").click();
  await tick();
  assert.match(el("hostPromptPreview").value,/打孔另计/);

  el("copyB").value = "到手价2999元";
  assert.ok(compare().error); // no input event, stale verdict
  el("copyB").input();
  assert.equal(el("hostPromptPreview").value, "");
  el("price").value = "2999"; // an arbitrary reference price must not bypass the gate
  for (const [check,text,why] of [
    [{status:"blocked", reasons:["hidden_mandatory_condition"]},candidate,/补齐必要条件/],
    [{status:"review", reasons:["eligibility_unknown"]},candidate,/先确认资格/],
    [undefined,candidate,/更新本机服务/],
    [ready,"",/重新核对/],
    [ready,candidate,/重新核对/], // response belongs to another draft
  ]) {
    verdict = check;
    usable = text;
    await capture.scan();
    assert.equal(capture.state.analysis.usable_copy, "");
    assert.equal(el("makeDraft").disabled, true);
    assert.match(el("complianceResultBox").textContent,why);
    assert.match(compare().error,why);
    el("makeDraft").onclick();
    assert.equal(el("copyB").value,"到手价2999元");
    el("hostPrepareBtn").click();
    assert.equal(hostCalls,1);
  }

  verdict = ready;
  el("copyB").value = candidate;
  await capture.scan();
  delayHost = true;
  el("hostPrepareBtn").click();
  assert.equal(hostCalls,2);
  changeTab({tabId:2});
  resolveHost();
  await tick();
  assert.equal(el("hostPromptPreview").value, "");
  assert.equal(capture.state.analysis, null);
  assert.ok((await capture.grab()).ok);
  assert.equal(el("copyB").value,candidate);
  assert.ok(compare().error); // same-scope draft restored, no stored verdict restored
  await capture.scan();
  assert.equal(compare().variants[1].copy,candidate);
  assert.equal(capture.inputs().qualifications.member,undefined);
  el("qualMember").value="yes";
  el("qualMember").input();
  assert.equal(el("compRef").value,"");
  assert.equal(el("copyB").value,"");
  el("qualCoupon").value="no";
  el("qualCoupon").input();
  el("qualTrade").value="no";
  el("qualTrade").input();
  assert.deepEqual({...capture.inputs().qualifications},{member:true,coupon:false,trade_in:false});
  assert.equal(capture.inputs().evidence.length,0);
  el("region").value="上海";
  el("region").input();
  assert.deepEqual({...capture.inputs().qualifications},{});
  assert.equal(el("copyB").value,"");
  assert.ok(compare().error);
  console.log("PASS: verified suggestion, stale draft, 5 unsafe verdicts, host switch, restore, qualification & scope isolation, legacy manual A/B");
}
main().catch(error=>{ console.error(error); process.exitCode=1; });
