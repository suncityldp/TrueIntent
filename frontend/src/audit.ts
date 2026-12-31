export const statusLabels = {
  block: '优先拦截', review: '待补证', invalid: '输入异常', consistent: '核对一致',
}
export type Status = keyof typeof statusLabels
export const statuses = Object.keys(statusLabels) as Status[]
export type Check = {status:'blocked'|'review'|'ready'; reasons:string[]}
type Result = {
  analysis_id:string
  verification_state:string
  findings:{code:string; action?:string; suggested_fix?:string}[]
  revision_check?:Check
  condition_checks?:{status:string;text:string}[]
  scenarios?:{scenario_id:string;checkout_pay_now_fen:number;total_cost_to_use_fen:number;settlement_deltas_fen:number[]}[]
}
export type Row = {
  index:number; label:string; synthetic:boolean; kind:'invalid'|'scan'|'quote'; status:Status
  sku:string|null; platform:string|null; text:string; codes:string[]
  gap_fen:number|null; advertised_fen:number|null; calculated_fen:number|null; verified_fen:number|null
  error:string|null; warnings:string[]; duplicate_of:number|null
  result:Result|null; retest:Check|null; repair:{text:string;analysis_id:string;revision:number;gap_fen:number}|null
}
export type Entry = {
  payload:{
    scope?:Record<string,unknown>; observed_at?:string; source_ref?:string; candidate_copy?:string
    evidence?:{evidence_id:string;source_kind:string;source_ref:string;amount_fen?:number;mandatory_conditions?:string[]}[]
  }
}
export type Batch = {
  batch_version:1; batch_id:string; source:Entry[]; edits:Record<string,string>; rows:Row[]
  summary: Record<Status,number> & {total:number; unique:number; synthetic:number; verified:number; verified_real:number; repaired:number}
}
const names:Record<string,string>={
  price_understatement_risk:'宣传低报', hidden_mandatory_condition:'必要条件缺失',service_fee_conflict:'服务收费冲突',
  unsupported_claims:'新增承诺缺依据', absolute_or_trap_wording:'绝对化表述', source_conflict:'来源冲突',
  price_mismatch:'金额不符', unverified:'缺少独立凭证', unknown_scope:'适用范围待补', rule_based:'仅规则试算',
  conflict:'凭证冲突', eligibility_not_met:'资格不满足', eligibility_unknown:'资格待确认',
  missing_verified_price:'缺少核实价格', empty_revision:'没有可复核文案',revision_too_long:'稿件过长',
  undisclosed_subsidy_cap:'补贴上限未披露', ambiguous_product:'商品或价格不唯一', price_outside_bounds:'价格超出区间',
  conditional_price:'价格有条件', not_comparable:'缺少可比价', multiple_scenarios:'多种支付情景',excluded_rules:'部分规则未采用',
  cash_outlay_shock:'当场支出超出宣传', settlement_conflict:'凭证与试算不符', requires_evidence:'规则缺依据',
  ambiguous_order:'优惠顺序不明确', incomplete_scenarios:'情景未穷尽', no_feasible_scenario:'没有适用情景',
  duplicate_policy_category:'政策重复', selection_unavailable:'所选优惠不可用', invalid_amount_format:'金额格式异常',
  verified:'独立核价',verified_checkout:'收银台',verified_receipt:'实付凭证',settlement_event:'结算事件',merchant_rule:'商家规则',
  local_ocr:'同源识别',page_capture:'页面采集',manual_transcription:'转录',model_estimate:'模型估算',
}
export function reason(code:string){
  return Object.hasOwn(names,code)?names[code]:code
}
export const money=(fen:number|null|undefined)=>fen==null?'—':'¥'+(fen/100).toLocaleString('zh-CN',{minimumFractionDigits:2,maximumFractionDigits:2})
export const issues=(r:Row)=>r.error||r.codes.map(reason).join(' · ')||r.warnings[0]||'未发现差异'
export function nextStep(r:Row){
  if(r.error)return '修正输入后重新导入'
  if(r.warnings.length)return r.warnings.join('；')
  const fixes=(r.result?.findings||[]).map(f=>f.suggested_fix||f.action).filter(Boolean)
  if(fixes.length)return [...new Set(fixes)].join('；')
  if(r.status==='consistent')return '保留凭证，实际发布前仍需人工终审'
  if(r.kind==='quote')return '确认规则、交易资格和收银凭证后重新核算'
  if(r.repair)return '核对建议稿的价格和条件，修改公开页面后重新采集'
  if(r.codes.includes('eligibility_not_met')||r.codes.includes('eligibility_unknown'))return '检查会员、领券及交旧资格，按实际条件再核实'
  return '补齐同范围凭证和必要条件后复检'
}
export function priority(a:Row,b:Row){
  return statuses.indexOf(a.status)-statuses.indexOf(b.status) ||
    Number(b.codes.includes('source_conflict'))-Number(a.codes.includes('source_conflict')) ||
    (b.gap_fen??0)-(a.gap_fen??0) || a.index-b.index
}
export function download(name:string, content:string, type='text/csv;charset=utf-8'){
  const link=document.createElement('a')
  link.href=URL.createObjectURL(new Blob([content],{type}))
  link.download=name
  link.click()
  setTimeout(()=>URL.revokeObjectURL(link.href),2000)
}
function cell(input:string|number|undefined|null){
  if(input==null)return ''
  if(typeof input==='number')return String(input)
  const text=input.replace(/[\r\n\t\u0000]/g,' ')
  return '"'+(/^\s*[=+\-@＝＋－＠]/u.test(text)?"'":"")+text.replaceAll('"','""')+'"'
}
export function workOrder(batch:Batch){
  const header=['输入序号','案例','材料','平台','SKU','原件结论','问题','宣传价（分）','独立核价（分）','试算（分）','应付减宣传（分）','复核动作','候选复检','通过复检的建议稿（需人工终审）','重复自序号','原分析编号','复检编号','批次']
  const rows=[...batch.rows].sort(priority).map(r=>[r.index,r.label,r.synthetic?'合成演示':'用户导入',r.platform,r.sku,statusLabels[r.status],
    issues(r),r.advertised_fen,r.verified_fen,r.calculated_fen,r.gap_fen,nextStep(r),
    r.repair?'可供终审':r.retest?.reasons.map(reason).join('、')||'未生成',r.repair?.text,r.duplicate_of,r.result?.analysis_id,r.repair?.analysis_id,batch.batch_id])
  return '\ufeff'+[header,...rows].map(row=>row.map(cell).join(',')).join('\r\n')+'\r\n'
}
