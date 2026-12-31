/* Test the shipped panel functions and serialize exactly what gets posted. */
const assert=require("node:assert/strict");
const fs=require("node:fs");
const vm=require("node:vm");
const path=require("node:path");
const {webcrypto}=require("node:crypto");
const dir=path.join(__dirname,"..","extensions/chrome-sidebar");
const gold=require("../examples/v092/amounts.json");
const fields={}, records={}, received=[];
const el=name=>fields[name]??={get value(){return this.raw||""},set value(v){this.raw=String(v)},classList:{add(){},remove(){}},replaceChildren(){this.value=""},addEventListener(){}};
const scope={platform:"jd",shop:"shop",product_id:"AC",sku_id:"AC",specs:"1.5匹",region:"北京",channel:"web",
  quantity:1,period:"2026-05-01",service:"standard",currency:"CNY",eligibility:"member"};
let current;
const sandbox={
  document:{getElementById:el,addEventListener(){}},window:{},Option:class{},crypto:webcrypto,structuredClone,
  setTimeout,clearTimeout,AbortController,chrome:{
    tabs:{query:async()=>[{id:7,url:"https://example.invalid/sku"}]},
    scripting:{executeScript:async({args})=>[{documentId:"doc",result:{
      snippet:current,scope:{...scope},title:"空调",adapter:"jd",rows:[],reasons:[],observed_count:0,source_ref:args[0].requestId,
      observed_at:"2026-05-01T00:00:00+08:00"}}]},
    storage:{local:{get:async()=>records,set:async data=>Object.assign(records,data)}}
  },
  fetch:async(url,options)=>{
    received.push(JSON.parse(options.body));
    throw Error("offline");
  },
};
vm.createContext(sandbox);
for(const file of ["capture-v092.js","sidepanel.js"]) vm.runInContext(fs.readFileSync(path.join(dir,file),"utf8"),sandbox);
const Capture=vm.runInContext("Capture",sandbox);
const ti=sandbox.window.TI;
(async()=>{
  let released=0;
  const product={dataset:{productId:"P",skuId:"S",totalSkus:"12"},children:[],innerText:"到手价 ¥2499",querySelectorAll:()=>[]};
  const page={
    document:{body:product,title:"测试",querySelectorAll:()=>[]},location:new URL("https://item.jd.com/123.html"),
    getSelection:()=>"",setTimeout,clearTimeout,URL,addEventListener(){},removeEventListener(){},
    MutationObserver:class{observe(){}disconnect(){released++}},
  };
  const observe=vm.runInNewContext("("+vm.runInContext("observeProduct",sandbox)+")",page);
  const partial=await observe({requestId:"timeout",quietMs:100,timeoutMs:1});
  assert.ok(partial.reasons.includes("timeout")&&partial.reasons.includes("incomplete_matrix"));
  assert.equal(partial.total_count,12);
  assert.equal(partial.observed_count,0);
  assert.equal(released,1);
  assert.match(partial.snippet,/2499/);
  const cancelled=observe({requestId:"cancel",quietMs:100,timeoutMs:400});
  page.__tiEndObservation();
  assert.equal(await cancelled,null);
  assert.equal(released,2);
  const manifest=JSON.parse(fs.readFileSync(path.join(dir,"manifest.json")));
  assert.ok(manifest.permissions.includes("activeTab"));
  assert.deepEqual(manifest.host_permissions,["http://127.0.0.1/*","http://localhost/*"]);
  const results=[];
  for(const [id,text,expected] of gold){
    current=text;
    const grab=await ti.grabCurrentPage();
    assert.ok(grab.ok,el("statusMsg").textContent);
    const values=Array.from(Capture.state.capture.candidates,c=>c.amount_fen);
    assert.deepEqual(values,expected);
    assert.equal(el("compTrueNetPrice").value,"");
    assert.equal(el("price").value,"");
    assert.equal(el("copyB").value,"");
    await Capture.scan();
    const request=received.at(-1);
    assert.deepEqual(request.evidence,[]);
    assert.equal(request.visible_stimulus.marketing_copy,text);
    assert.ok(el("statusMsg").textContent.includes("保留草稿"));
    results.push([id,request]);
  }
  current="到手价 ¥2499";
  await ti.grabCurrentPage();
  el("compTrueNetPrice").value="2999";
  el("compTime").value="2026-04-29T09:00";
  el("compRef").value="verified-ref";
  el("compKind").value="verified_checkout";
  el("copyA").value="人工修改，到手价 ¥2499";
  await Capture.scan();
  assert.equal(received.at(-1).evidence[0].amount_fen,299900);
  results.push(["A04",received.at(-1)]);
  await ti.grabCurrentPage();
  assert.equal(el("copyA").value,"人工修改，到手价 ¥2499");
  assert.equal(el("compRef").value,"verified-ref");
  assert.equal(el("compTrueNetPrice").value,"2999");
  for(const field of ["region","sku_id","period","eligibility","service"]){
    const old=scope[field];scope[field]="other";await ti.grabCurrentPage();
    assert.equal(el("compTrueNetPrice").value,"");assert.equal(el("compRef").value,"");
    assert.equal(el("copyA").value,current);
    scope[field]=old;
  }
  const row={...scope,amount_fen:200000,price_role:"main",package:"整套",availability:"available"};
  const target={...row,amount_fen:250000};
  assert.equal(Capture.matrix([row,target],target).ratio,1.25);
  for(const amount_fen of [0,null]){
    assert.equal(Capture.matrix([{...row,amount_fen}],target).ratio,null);
  }
  const mismatch=Capture.matrix([{...row,source_ref:"advert",price_role:"advertised",amount_fen:99900,package:"单内机"}],
                                {...target,source_ref:"target",amount_fen:299900});
  assert.ok(mismatch.mismatch);assert.equal(mismatch.ratio,null);
  assert.equal(mismatch.advertised.source_ref,"advert");assert.equal(mismatch.target.source_ref,"target");
  assert.equal(Capture.money("0"),0);assert.equal(Capture.money(""),null);
  console.log(JSON.stringify(results));
})().catch(err=>{console.error(err);process.exitCode=1});
