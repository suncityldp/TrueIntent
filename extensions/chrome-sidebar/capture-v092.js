/* Only the isolated-world reader runs in the active tab. It never clicks a control. */
function observeProduct({requestId, previous, quietMs = 300, timeoutMs = 5000}) {
  const site = location.hostname;
  const fixture = /^(127\.0\.0\.1|localhost)$/.test(site) ? document.body.dataset.fixture : null;
  const adapters = [
    {id:"jd", hosts:/(^|\.)jd\.com$/, root:"#product-intro,.product-intro", title:".sku-name",
      identity:()=>location.pathname.match(/\/(\d+)\.html/)?.[1],
      zones:{main:".summary-price-wrap .p-price,.summary-price-wrap:not(:has(.p-price)),.p-price",coupon:"#choose-coupon,.coupon-layer,.J-prom",sku:"#choose-attrs .item,.choose-attrs .item"}},
    {id:"tmall", hosts:/(^|\.)(tmall|taobao)\.com$/,root:"[class*='ItemHeader'],#detail",title:"[class*='MainTitle'],.tb-main-title",
      identity:()=>new URL(location.href).searchParams.get("id"),
      zones:{advertised:".tb-start-price,[data-role='start-price']",main:"[class*='Price--priceText'],.tb-rmb-num",coupon:"[class*='Coupon'],.tb-coupon",sku:".tb-sku li,[class*='SkuItem']"}},
    {id:"douyin", hosts:/(^|\.)(douyin|jinritemai)\.com$/,root:"[data-e2e='product-detail'],.goods-detail",title:"[data-e2e='product-title'],.goods-title",
      identity:()=>new URL(location.href).searchParams.get("product_id") || location.pathname.match(/\/(?:product|detail)\/(\d+)/)?.[1],
      zones:{main:"[data-e2e='product-price'],.goods-price",live:".live-price,[data-e2e='live-offer']",coupon:".promotion-panel",sku:".spec-panel [role=option],[data-e2e='sku-option']"}},
    {id:"pdd", hosts:/(^|\.)(pinduoduo|yangkeduo)\.com$/,root:"#goods-detail,.goodsDetail",title:".goodsName,[data-role=goods-name]",
      identity:()=>new URL(location.href).searchParams.get("goods_id"),
      zones:{single:".singleBuy,[aria-label=单买]",group:".groupBuy,[aria-label=拼单]",coupon:".goodsCoupon",sku:".sku-selector [role=option],.sku-item"}},
  ];
  const adapter = adapters.find(a=>a.hosts.test(site)||fixture===a.id) ??
    {id:"other", root:"main",title:"h1",identity:()=>null,zones:{main:"[itemprop=price],.p-price"}};
  const clean = value => (value||"").replace(/https?:\/\/[^\s]+/gi,"[链接]").replace(/1[3-9]\d{9}/g,"[号码]")
    .replace(/(?:cookie|账号|收货地址|凭证号|token)\s*[:=：]\s*[^\n，；]*/gi,"[已遮挡]").trim();
  const visible = el => {
    if(!el || el.closest("[hidden],[aria-hidden=true],script,style,del,s,.recommend,[data-recommend],aside,template")) return false;
    const rect = el.getBoundingClientRect();
    return rect.width>0 && rect.height>0 && rect.bottom>0 && rect.top<innerHeight && rect.left<innerWidth && rect.right>0
      && (el.checkVisibility?.({opacityProperty:true,visibilityProperty:true}) ?? true);
  };
  const all = selector => [...document.querySelectorAll(selector)].filter(visible);
  const read = () => {
    const root = all(adapter.root)[0] || document.body;
    const data = root.dataset;
    const product_id = clean(data.productId || adapter.identity()) || null;
    const title = clean(all(adapter.title+",h1")[0]?.innerText || document.title).slice(0,120);
    const rows=[], reasons=[], parts=[];
    const masked = all("[data-login-mask],.login-mask,[aria-label=请登录]").length>0;
    const zones = Object.entries(adapter.zones).map(([role,path])=>[role,path,all(path).filter(el=>{
      const owner = el.closest("[data-product-id]")?.dataset.productId;
      return (!owner || owner===product_id) && (role!=="live" || owner===product_id && product_id);
    })]);
    const active = zones.find(([role])=>role==="sku")?.[2].find(el=>el.matches("[aria-selected=true],.selected,.tb-selected,.active"));
    const sku_id = clean(active?.dataset.skuId || data.skuId) || null;
    const specs = clean(active?.dataset.specs || active?.getAttribute("aria-label") || data.specs) || null;
    const scope = {platform:adapter.id, shop:clean(data.shop)||null, product_id, sku_id, specs,
      quantity:/^[1-9]\d*$/.test(data.quantity)?Number(data.quantity):null,
      region:clean(data.region)||null,channel:"web",eligibility:clean(data.eligibility)||null,
      service:clean(data.service)||null,currency:"CNY",period:clean(data.period)||null};
    const observed_at = new Date().toISOString();
    if(masked) reasons.push("login_mask");
    if(!product_id) reasons.push("unknown_product");
    if(!sku_id) reasons.push("unknown_sku");
    for(const [role,path,nodes] of zones){
      if(masked) break;
      if(!nodes.length && ["sku","coupon"].includes(role)) reasons.push(role+"_layer_not_observed");
      for(const el of nodes) {
        const text=clean(el.innerText).slice(0,500), d=el.dataset;
        if(!text) continue;
        const ownSku=clean(d.skuId)||null;
        const selected=role==="sku"?el===active:!ownSku||ownSku===sku_id;
        const switched = previous?.scope.product_id===product_id && previous.scope.sku_id!==sku_id;
        const stale = role!=="sku" && role!=="advertised" &&
          ((!selected) || (!ownSku && switched && previous.rows.some(x=>x.price_role===role&&x.text===text)));
        if(stale) reasons.push("price_pending");
        if(!stale && (role!=="sku" || selected)) parts.push(text);
        rows.push({...scope, sku_id:ownSku || (role==="sku"?null:sku_id),
          specs:clean(d.specs||el.getAttribute("aria-label")) || specs, package:d.package||data.package||null,
          availability:el.matches(".disabled,[aria-disabled=true]") || /缺货|售罄/.test(text) ? "unavailable" : d.stock||data.stock||"unknown",
          price_role:role, selected, pending:stale, text, observed_at, path,
          eligibility:["group","live"].includes(role)?role+"_unknown":scope.eligibility,
          source_ref:requestId+"/"+rows.length});
      }
    }
    let snippet = [...new Set(parts)].join("\n");
    if(!rows.length && !masked){
      reasons.push("manual_capture_required");
      const selection=String(getSelection() || "");
      // Leaf text only. Never flatten scripts, recommendations or hidden panels.
      snippet=clean(selection || [...root.querySelectorAll("*")].filter(el=>!el.children.length&&visible(el))
        .map(el=>el.innerText).filter(Boolean).join("\n") || (!root.children.length?root.innerText:"")).slice(0,2000);
    }
    const count=rows.filter(r=>r.price_role==="sku").length;
    const total=Number(data.totalSkus)||null;
    if(!total || count<total) reasons.push("incomplete_matrix");
    return {title:masked?"":title,scope,observed_at,rows,snippet,adapter:adapter.id,adapter_version:"2.0",
      observed_count:count,total_count:total,reasons:[...new Set(reasons)],source_ref:requestId};
  };
  globalThis.__tiEndObservation?.();
  return new Promise(resolve=>{
    let quiet,limit,finished=false;
    const initial=location.href;
    const finish=(value)=>{
      if(finished) return;
      finished=true; clearTimeout(quiet);clearTimeout(limit);observer.disconnect();
      removeEventListener("pagehide",cancel); removeEventListener("popstate",cancel);
      delete globalThis.__tiEndObservation;
      resolve(initial===location.href?value:null);
    };
    const cancel=()=>finish(null);
    const schedule=()=>{
      clearTimeout(quiet);
      quiet=setTimeout(()=>{
        const value=read();
        if(!value.reasons.includes("price_pending")) finish(value);
      },quietMs);
    };
    const observer=new MutationObserver(schedule);
    observer.observe(document.body,{subtree:true,childList:true,attributes:true,characterData:true});
    globalThis.__tiEndObservation=cancel;
    addEventListener("pagehide",cancel); addEventListener("popstate",cancel);
    limit=setTimeout(()=>{const value=read();value.reasons.push("timeout");finish(value)},timeoutMs);
    schedule();
  });
}

const Capture = (() => {
  const id=key=>document.getElementById(key);
  const fields=["platform","shop","product_id","sku_id","specs","quantity","region","channel","eligibility","service","period"];
  const qualificationFields={qualMember:"member",qualCoupon:"coupon",qualTrade:"trade_in"};
  const proof=["compTrueNetPrice","compTrueListPrice","compSubsidyCap","compConditions","compRef","compKind","compTime","compServices"];
  const ledger=[...proof,...Object.keys(qualificationFields)];
  const copy=["copyA","copyB","title","price"];
  const values=keys=>Object.fromEntries(keys.map(k=>[k,id(k).value.trim()]));
  const fill=(keys,data)=>keys.forEach(k=>{id(k).value=data?.[k]??""});
  const uuid=()=>crypto.randomUUID();
  const storage=chrome.storage.local;
  const state={capture:null,copyDrafts:{},independentLedger:{},selectedScope:null,analysis:null,revision:0};
  let epoch=0, pendingTab=null, query=null, lastReportInput=null;
  const key=(scope,synthetic=false)=>(synthetic?"demo:":"")+"capture:v2:"+JSON.stringify(fields.map(k=>scope[k]));
  const readScope=()=>Object.fromEntries([...fields.map(k=>[k,id(k).value.trim() ? k==="quantity"?Number(id(k).value):id(k).value.trim():null]),["currency","CNY"]]);
  const notice=text=>{id("statusMsg").textContent=text};
  function money(input){
    if(!/^\d+(\.\d{1,2})?$/.test(input)) return null;
    const [whole,fraction=""]=input.split(".");
    const result=Number(whole+fraction.padEnd(2,"0"));
    return Number.isSafeInteger(result)?result:null;
  }
  function candidates(text){
    const all=[], normalized=text.normalize("NFKC");
    for(const m of normalized.matchAll(/(¥|RMB|人民币)?\s*(\d+(?:[.,]\d+)*)\s*(元|块)?/gi)){
      const before=normalized.slice(0,m.index).split(/[,;\n。]/).at(-1).trim();
      const prefix=before.match(/(尾款|定金|月供|每期|到手价?|赠价值|券后|价格|实付|单买|拼单|另收|低至)$/)?.[1];
      if(!prefix&&!m[1]&&!m[3]) continue;
      const role=({定金:"deposit",尾款:"balance",月供:"installment",每期:"installment",赠价值:"gift",另收:"fee",低至:"start"})[prefix] ||
        (normalized.slice(m.index+m[0].length).startsWith("起")?"start":"total");
      const amount_fen=/^(?:\d{1,3}(?:,\d{3})+|\d+)(?:\.\d{1,2})?$/.test(m[2]) ? money(m[2].replaceAll(",","")) : null;
      all.push({role,amount_fen,text:m[0].trim()});
    }
    return all;
  }
  function matrix(rows,target){
    const sale=r=>r && r.amount_fen>0 && !r.pending && r.availability==="available" && r.package &&
       !/赠品|配件|gift|accessory/.test(r.package);
    const comparable=r=>sale(r)&&sale(target)&&["product_id","package","quantity","region","channel","eligibility","service","specs","period"].every(k=>target[k]!=null && target[k]===r[k]);
    const lowest=list=>list.filter(sale).sort((a,b)=>a.amount_fen-b.amount_fen)[0]||null;
    const advertised=rows.find(r=>r.price_role==="advertised")||null;
    const base=lowest(rows.filter(comparable));
    const mismatch=Boolean(advertised&&target&&(advertised.package!==target.package||advertised.specs!==target.specs));
    return {advertised,default_selection:rows.find(r=>r.selected&&r.price_role==="sku")||null,target,
      lowest:lowest(rows.filter(r=>r.package==="整机"||r.package==="整套")),comparable_lowest:base,
      mismatch,ratio:base&&!mismatch?target.amount_fen/base.amount_fen:null};
  }
  function invalidate(){
    epoch++; query?.abort();query=null;
    if(state.analysis) notice("本次结果已失效，请重新核对。");
    state.analysis=null;lastReportInput=null;
    lastExperimentId=null;
    id("resultCard").classList.add("hidden");
    window.TI_V08?.invalidateCopyPacket?.();
    id("verification").textContent="尚未核价";
    id("complianceResultBox").replaceChildren();
    id("exportScan").disabled=id("makeDraft").disabled=true;
    id("runComplianceBtn").disabled=false;
  }
  function save(){
    if(!state.capture) return;
    state.copyDrafts=values(copy);
    state.independentLedger=values(ledger);
    state.selectedScope=readScope();
    const draftKey=key(state.selectedScope,state.capture.synthetic)+(state.selectedScope.product_id&&state.selectedScope.sku_id?"":"/"+state.capture.source_ref);
    return storage.set({[draftKey]:structuredClone(state)});
  }
  function clear(){
    invalidate();
    Object.assign(state,{capture:null,copyDrafts:{},independentLedger:{},selectedScope:null,revision:0});
    fill([...copy,...fields,...ledger],{});
    id("matrix").replaceChildren();id("captureSummary").textContent="";
    id("targetRow").replaceChildren();
    id("resultCard").classList.add("hidden");
    lastExperimentId=null;capturedPriceBanner="";capturedViewportMaterialId=null;capturedCarouselUrls=[];
  }
  function cancel(){
    if(pendingTab!=null) {
      chrome.scripting.executeScript({target:{tabId:pendingTab},func:()=>globalThis.__tiEndObservation?.()}).catch(()=>{});
      pendingTab=null;
    }
  }
  function changed(){
    cancel(); clear();notice("已切换页面，原草稿按商品和范围保留，请重新采集。");
  }
  function describe(row){
    return [row.price_role,row.specs,row.package,row.pending?"价格更新中":row.amount_fen==null?"需确认":format(row.amount_fen),row.text].filter(Boolean).join(" · ");
  }
  const format=n=>n==null?"未知":"¥"+(n/100).toFixed(2);
  function renderMatrix(){
    const rows=state.capture.rows;
    const target=rows[id("targetRow").selectedIndex];
    const info=matrix(rows,target);
    id("matrix").textContent=rows.map(describe).join("\n")+"\n"+
      (info.mismatch?"宣传规格与目标不同，请逐项核对":"同范围倍率 "+(info.ratio??"未知"))+
      "\n最低可售整机 "+format(info.lowest?.amount_fen)+" · 仅已观察规格";
    state.capture.matrix=info;
  }
  async function grab(settings={}){
    const previous=state.capture;
    cancel();clear();
    const seq=epoch, requestId=uuid();
    notice("请打开优惠或规格层。采集完成后可切换规格再补采。");
    try {
      const [tab]=await chrome.tabs.query({active:true,currentWindow:true});
      if(seq!==epoch||!tab?.id) return {ok:false};
      pendingTab=tab.id;
      const [frame]=await chrome.scripting.executeScript({target:{tabId:tab.id},func:observeProduct,
        args:[{requestId,previous:previous?{scope:previous.scope,rows:previous.rows}:null,...settings}]});
      const capture=frame?.result;
      if(seq!==epoch || !capture) return {ok:false};
      const [current]=await chrome.tabs.query({active:true,currentWindow:true});
      if(current?.id!==tab.id || current.url!==tab.url || seq!==epoch) return {ok:false};
      const {scope}=capture;
      const scopeKey=key(scope);
      const saved=scope.product_id&&scope.sku_id?(await storage.get([scopeKey]))[scopeKey]:null;
      if(seq!==epoch) return {ok:false};
      pendingTab=null;
      capture.context={tabId:tab.id,documentId:frame.documentId,scopeKey,requestId};
      capture.candidates=candidates(capture.snippet);
      for(const r of capture.rows){
        const amounts=candidates(r.text);
        r.amount_fen=!r.pending&&amounts.length===1&&["total","start"].includes(amounts[0].role)?amounts[0].amount_fen:null;
      }
      if(previous && !previous.synthetic && scope.product_id && previous.scope.product_id===scope.product_id &&
          ["platform","shop","region","period","eligibility","service","channel","quantity"].every(k=>previous.scope[k]===scope[k])){
        capture.previousRows=[...(previous.previousRows||[]),...previous.rows].slice(-300);
      }
      state.capture=capture;state.selectedScope=scope;state.revision=(saved?.revision||0)+1;
      const edited=saved?.copyDrafts?.copyA && saved.copyDrafts.copyA!==saved?.capture?.snippet;
      fill(fields,scope);fill(copy,{...saved?.copyDrafts,title:capture.title,copyA:edited?saved.copyDrafts.copyA:capture.snippet});
      fill(ledger,saved?.independentLedger);
      id("targetRow").replaceChildren(...capture.rows.map((r,i)=>new Option(describe(r),String(i))));
      id("targetRow").selectedIndex=capture.rows.findIndex(r=>r.selected&&r.amount_fen!=null&&!r.pending);
      renderMatrix();
      const reasons={incomplete_matrix:"规格未采全",login_mask:"登录遮罩",unknown_product:"商品待确认",unknown_sku:"规格待确认",
        price_pending:"规格价格待同步",coupon_layer_not_observed:"未见优惠层",sku_layer_not_observed:"未见规格层",
        timeout:"采集超时",manual_capture_required:"未定位主价区"};
      id("captureSummary").textContent=[capture.title,scope.specs,scope.region,scope.eligibility].filter(Boolean).join(" · ")+"\n"+
        capture.adapter+" · "+capture.observed_at+" · 已见 "+capture.observed_count+"/"+(capture.total_count??"未知")+
        "\n宣传候选 "+capture.candidates.map(c=>format(c.amount_fen)).join(" / ")+
        (capture.reasons.length?"\n部分采集，请手工补录 "+capture.reasons.map(reason=>reasons[reason]||reason).join("、"):"")+
        (edited?"\n已保留人工改稿。新原文 "+capture.snippet:"");
      const result={ok:true,...getGrabbedState(),capture};
      window.TI_V08?.onPageGrabbed(result);
      await save();
      if(seq!==epoch) return {ok:false};
      notice((saved?"已恢复同范围草稿，请复核依据时效。":"已采集。")+"核对范围后可无凭证初筛。");
      return result;
    } catch(err) {
      if(seq===epoch) notice("采集失败，请回到商品页重试或手工录入。"+err.message);
      return {ok:false};
    }
  }
  function inputs(){
    const form=values(ledger), draft=values(copy),scope=readScope();
    if(!draft.copyA&&!draft.title) return {error:"请先输入或采集公开文案。"};
    if(!state.capture) state.capture={manual:true,source_ref:uuid(),observed_at:new Date().toISOString(),scope,rows:[],snippet:""};
    const request={scan_version:2,revision:Math.max(1,state.revision),visible_stimulus:{display_title:draft.title||"商品",marketing_copy:draft.copyA},
      source_kind:state.capture.synthetic?"synthetic":state.capture.manual?"manual_transcription":"page_capture",
      source_ref:state.capture.source_ref,observed_at:state.capture.observed_at,scope,evidence:[],candidate_copy:draft.copyB};
    request.qualifications=Object.fromEntries(Object.entries(qualificationFields)
      .filter(([field])=>["yes","no"].includes(form[field]))
      .map(([field,key])=>[key,form[field]==="yes"]));
    if(form.compTrueNetPrice!==""||form.compRef||form.compConditions||form.compServices){
      if(!form.compRef||!form.compKind||!Number.isFinite(Date.parse(form.compTime))) return {error:"请填写凭证类型、原始依据引用和取证时间。"};
      if(form.compTrueNetPrice!==""&&money(form.compTrueNetPrice)==null) return {error:"金额最多两位小数。"};
      if(form.compSubsidyCap!==""&&money(form.compSubsidyCap)==null) return {error:"封顶金额最多两位小数。"};
      request.evidence.push({scope,source_kind:form.compKind,source_ref:form.compRef,evidence_id:form.compRef,
        observed_at:new Date(form.compTime).toISOString(),review_state:"confirmed",amount_fen:money(form.compTrueNetPrice),
        subsidy_cap_fen:money(form.compSubsidyCap),mandatory_conditions:form.compConditions.split("\n").filter(Boolean),
        included_services:form.compServices.split("\n").filter(Boolean)});
    }
    return request;
  }
  function verifiedLedger(){
    const result=state.analysis;
    if(!result || result.verification_state!=="verified" || !Number.isSafeInteger(result.verified_price_fen) ||
       !result.evidence?.length || JSON.stringify(inputs())!==lastReportInput) return null;
    const e=result.evidence[0];
    return {true_list_price:(money(id("compTrueListPrice").value)??result.verified_price_fen)/100,
      true_net_price:result.verified_price_fen/100,mandatory_conditions:e.mandatory_conditions,included_services:e.included_services};
  }
  const revisionReasons={
    unknown_scope:"补全商品和适用范围",conflict:"独立凭证冲突",rule_based:"仅有规则试算",
    unverified:"缺少同范围独立核价",unsupported_claims:"存在无依据的承诺",
    hidden_mandatory_condition:"补齐必要条件",service_fee_conflict:"服务收费与承诺冲突",
    undisclosed_subsidy_cap:"补充补贴上限",absolute_or_trap_wording:"核对绝对化承诺",
    ambiguous_amount:"核对金额格式",ambiguous_product:"拆分商品或情景",
    price_understatement_risk:"报价低于实付",conditional_price:"核对价格适用条件",
    price_outside_bounds:"实付超出宣传范围",missing_verified_price:"补齐已核实的完整价格",
    price_mismatch:"与核实价格不符",eligibility_not_met:"资格不符合",eligibility_unknown:"先确认资格（会员、领券或交旧机）",
    empty_revision:"尚无可核对的修订稿",revision_too_long:"缩短修订稿后重试",
  };
  // Only the current server verdict can authorize a draft. The raw fact list is not a verdict.
  function revisionStatus(result,candidate){
    const check=result?.revision_check;
    if(result?.scan_version!==2 || !check || !Array.isArray(check.reasons)){
      return {message:"B 稿尚无完整复核结果，请更新本机服务后重新核对。"};
    }
    const text=typeof result.usable_copy==="string"?result.usable_copy.trim():"";
    if(check.status==="ready" && !check.reasons.length && text && check.text===text &&
       (!candidate || candidate===text) && result.verification_state==="verified" &&
       !result.unsupported_claims?.length){
      return {text,message:candidate?"B 稿已通过本次核对，测试前请人工复核。":"已有核对通过的建议，可按依据重建 B 稿。"};
    }
    const why=check.reasons.map(code=>revisionReasons[code]||"请逐项检查文案与依据").join("、");
    const status=check.status==="blocked"?"未通过":"待复核";
    return {message:"B 稿"+status+"，"+(why||"请重新核对修订稿与凭证")+"。"};
  }
  function currentRevision(){
    if(!state.analysis || !lastReportInput || JSON.stringify(inputs())!==lastReportInput){
      return {message:"请在「承诺核查」核对当前商品及 B 稿。"};
    }
    return revisionStatus(state.analysis,id("copyB").value.trim());
  }
  async function scan(){
    invalidate();const seq=epoch;
    const body=inputs();
    if(body.error){notice(body.error);return}
    await save();
    if(seq!==epoch) return;
    id("runComplianceBtn").disabled=true;
    query=new AbortController();
    const current=query;
    const timeout=setTimeout(()=>current.abort(),15000);
    try{
      const response=await fetch(getServerUrl()+"/api/compliance/scan",{method:"POST",headers:{"Content-Type":"application/json"},
        signal:query.signal,body:JSON.stringify(body)});
      const result=await response.json();
      if(epoch!==seq||JSON.stringify(body)!==JSON.stringify(inputs())) return;
      if(!response.ok) throw new Error(result.detail?.[0]?.msg||"请核对金额、范围和凭证编号");
      const revision=revisionStatus(result,body.candidate_copy);
      if(!revision.text) result.usable_copy="";
      state.analysis=result;lastReportInput=JSON.stringify(body);
      await save();
      if(epoch!==seq) return;
      const label=({verified:"已有独立核价",unknown_scope:"尚未核价 · 范围不全",conflict:"依据冲突",rule_based:"规则试算"})[result.verification_state]||"尚未核价";
      id("verification").textContent=label;
      const box=id("complianceResultBox");
      box.classList.remove("hidden");
      box.textContent=[label+" · 应付 "+format(result.verified_price_fen)+" · 应付减宣传 "+format(result.gap_fen),
        ...result.findings.map(f=>f.tags.join(" / ")+" · "+f.suggested_fix),
        revision.message,
        ...(result.unsupported_claims||[]).map(p=>"B 稿缺少依据 "+p),
        ...(!revision.text && body.candidate_copy?["请修改 B 稿后重查，或清空 B 稿再核对以获取建议。"]:[]),
        "分析 "+result.analysis_id].join("\n");
      id("exportScan").disabled=false;
      id("makeDraft").disabled=!revision.text;
      notice(label+"。"+revision.message);
    }catch(e){
      if(seq===epoch) notice("未完成核查，已保留草稿。请重试。"+e.message);
    }finally{clearTimeout(timeout);if(seq===epoch) id("runComplianceBtn").disabled=false}
  }
  function init(){
    id("serverUrl").addEventListener("input",invalidate);
    for(const name of [...ledger,...copy,...fields]){
      id(name).addEventListener("input",()=>{
        invalidate();state.revision++;
        if(fields.includes(name)||Object.hasOwn(qualificationFields,name)){
          fill(fields.includes(name)?ledger:proof,{});id("price").value="";id("copyB").value="";
          notice("范围已变化，原核价已隔离，请重新确认库存及价格。");
        }
        if(state.capture) void save();
      });
    }
    id("targetRow").onchange=()=>{
      const row=state.capture.rows[id("targetRow").selectedIndex];
      if(!row) return;
      invalidate();fill(fields,row);fill(ledger,{});id("price").value="";id("copyB").value="";
      id("copyA").value=row.pending?"":row.text;state.revision++;renderMatrix();void save();
    };
    id("rescan").onclick=()=>void grab();
    id("captureDemo").onclick=()=>{
      cancel();clear();
      const scope={platform:"demo",shop:"demo",product_id:"air-demo",sku_id:"demo",specs:"1.5匹",quantity:1,
        region:"模拟地区",channel:"web",eligibility:"模拟会员",service:"基础安装",period:"示例期",currency:"CNY"};
      const snippet="到手价 ¥2,499";
      state.capture={synthetic:true,scope,source_ref:uuid(),observed_at:new Date().toISOString(),rows:[],snippet};
      fill(fields,scope);fill(copy,{title:"合成示例 · 空调",copyA:snippet});
      id("captureSummary").textContent="合成示例，仅供演示。点击开始采集返回真实页面。";
      notice("示例不会与真实凭证混合。");void save();
    };
    id("auditScope").onclick=()=>{switchTab("compliance");id("compKind").focus()};
    id("makeDraft").onclick=()=>{
      const revision=currentRevision();
      if(!revision.text){notice(revision.message);return}
      id("copyB").value=revision.text;
      state.revision++;void scan();
    };
    id("exportScan").onclick=()=>{
      if(!state.analysis||JSON.stringify(inputs())!==lastReportInput)return;
      const a=document.createElement("a");
      a.href=URL.createObjectURL(new Blob([JSON.stringify({...state,request:inputs()},null,2)],{type:"application/json"}));
      a.download="scan-"+state.analysis.analysis_id.slice(0,12)+".json";a.click();setTimeout(()=>URL.revokeObjectURL(a.href),1000);
    };
    chrome.tabs.onActivated.addListener(({tabId})=>{if((pendingTab??state.capture?.context?.tabId)!=null && tabId!==(pendingTab??state.capture?.context?.tabId)) changed()});
    chrome.tabs.onUpdated.addListener((tabId,info)=>{if(tabId===(pendingTab??state.capture?.context?.tabId)&&(info.url||info.status==="loading"))changed()});
    chrome.storage.onChanged.addListener((changes,area)=>{
      if(area==="session" && changes.captureWorkerGeneration && (pendingTab!=null || query)) {
        cancel();invalidate();notice("扩展后台已恢复，未采纳上次未完成的结果。请重试。");
      }
    });
    addEventListener("pagehide",cancel);
  }
  return {grab,inputs,scan,verifiedLedger,currentRevision,money,candidates,matrix,init,state,current:()=>epoch};
})();
document.addEventListener("DOMContentLoaded", Capture.init);
