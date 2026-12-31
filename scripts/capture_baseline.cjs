// Run from the repository root. Never writes the working tree or a real database.
const {execFileSync}=require("node:child_process");
const vm=require("node:vm");
const assert=require("node:assert/strict");
const js=execFileSync("git",["show","8618c78f520da5689ed7b2970f6c86c244d81c51:extensions/chrome-sidebar/sidepanel.js"],{encoding:"utf8"});
const page={body:{innerText:""},title:"空调",querySelector:()=>null,querySelectorAll:()=>[]};
const fields={};
const sandbox={window:{},document:{addEventListener(){},getElementById:id=>fields[id]??={value:""}},chrome:{
tabs:{query:async()=>[{id:1}],captureVisibleTab:async()=>null},
scripting:{executeScript:async({func})=>[{result:vm.runInNewContext("("+func+")()",{document:page})}]}
}};
vm.runInNewContext(js,sandbox);
(async()=>{
  const result={};
  for(const [id,text] of Object.entries({A01:"到手价 ¥2,499",A02:"到手价 2,499 元",A03:"到手价 ¥2499",A05:"定金 ¥100，尾款 ¥2899"})){
    fields.compTrueNetPrice={value:"2999"};
    page.body.innerText=text;
    const grab=await sandbox.window.TI.grabCurrentPage();
    const inputs=sandbox.window.TI.getComplianceInputs();
    result[id]={text,price:grab.price,ledger:inputs.ground_truth_ledger.true_net_price,copyB:grab.copyB};
  }
  fields.compTrueNetPrice={value:"2999"};
  page.body.innerText="到手价 ¥2499";
  await sandbox.window.TI.grabCurrentPage();
  page.body.innerText="到手价 ¥3599";
  page.title="空调 B";
  const b=await sandbox.window.TI.grabCurrentPage();
  result.A06={title:b.title,price:b.price,ledger:sandbox.window.TI.getComplianceInputs().ground_truth_ledger.true_net_price,copyB:b.copyB};
  assert.deepEqual(Object.values(result).map(r=>r.ledger),[2,499,2499,100,2499]);
  assert.match(result.A03.copyB,/免费送装拆旧/);
  console.log(JSON.stringify(result,null,2));
})();
