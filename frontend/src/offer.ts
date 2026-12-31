export const profiles=Array.from({length:8},(_,i)=>i.toString(2).padStart(3,'0'))
export const labels=[['非会员','会员'],['未领券','已领券'],['未交旧','已交旧']]
export const person=(key:string)=>labels.map((pair,i)=>pair[Number(key[i])]).join(' · ')
export const fields={platform:'平台',shop:'店铺',product_id:'商品编号',sku_id:'SKU',specs:'规格',region:'地区',channel:'渠道',service:'服务范围',period:'活动时段',quantity:'数量'}
export type Field=keyof typeof fields
type Scope=Record<Exclude<Field,'quantity'>,string>&{quantity:number,currency:'CNY'}
type Receipt={amount:string, ref:string, at:string}
export type Form={text:string,source:string,asOf:string,scope:Record<Field,string>,receipts:Record<string,Receipt>,confirmed:boolean,demo:boolean}
export type RequestData={
  offer_version:1,source_ref:string,scope:Scope,copy_text:string,observed_at:string,synthetic:boolean,candidate_copy?:string,
  observations:{profile:string,synthetic:boolean,proof:{
    scope:Scope&{eligibility:string},source_ref:string,source_kind:string,observed_at:string,evidence_id:string,
    review_state:string,amount_fen:number,price_basis:string}}[]
}
export type Quote={clauses:{clause:string,amount_fen:number,profiles:string[]}[],promised_by_profile:Record<string,number>,unresolved:string|null,ignored?:string[]}
export type Row={profile:string,amount_fen:number|null,promised_fen:number|null,gap_fen:number|null,refs:string[],
  status:'unknown'|'consistent'|'not_targeted'|'understated'|'conflict',
  alternatives:{add:string[],profile:string,amount_fen:number,delta_fen:number}[]}
export type Report=Quote&{
  analysis_id:string,synthetic:boolean,decision:'consistent'|'understated'|'inconclusive',affected:{profile:string}[],
  missing:string[],worst_gap_fen:number|null,rows:Row[],problems:{profile:string,reason:string}[],
  repair:{text:string,verified:boolean}|null,
  candidate:{verified:boolean,reason:string|null,removed:string[],added:string[],mismatches:string[]}|null
}
export function initial(demo=false):Form{
  const at=demo?'2026-06-01T11:30':''
  const amounts=['2999','2799','2799','2599','2499','2399','2499','2299']
  const scope=demo?
    {platform:'演示商城',shop:'家电专营店',product_id:'AC',sku_id:'AC-15',specs:'1.5 匹',quantity:'1',region:'上海',channel:'App',service:'含标准安装',period:'6 月 1 日'}:
    {platform:'',shop:'',product_id:'',sku_id:'',specs:'',quantity:'1',region:'',channel:'',service:'',period:''}
  return {scope,demo,confirmed:demo,source:demo?'demo-page':'',asOf:at,
    text:demo?'普通价2999元；会员价2499元；会员且领券到手价2299元':'',
    receipts:Object.fromEntries(profiles.map((p,i)=>[p,{amount:demo?amounts[i]:'',ref:demo?'demo-pay-'+p:'',at}]))}
}
const validRef=(s:string)=>s.trim()&&!/[?#\r\n]/.test(s)&&s.trim().length<=200
export function readyToRecord(f:Form){
  return validRef(f.source)&&f.asOf&&Object.values(f.scope).every(v=>
    validRef(v)&&!['unknown','未知','待确认','*','none','null'].includes(v.trim().toLowerCase())
  )&&Number.isSafeInteger(Number(f.scope.quantity))&&Number(f.scope.quantity)>0
}
function toFen(s:string){
  const [y,f='']=s.split('.')
  const value=Number(y+f.padEnd(2,'0'))
  if(!/^\d+(\.\d{1,2})?$/.test(s)||!Number.isSafeInteger(value))throw Error('请填写人民币总额，小数最多两位')
  return value
}
export function prepare(f:Form):RequestData{
  const fieldsMissing=(Object.keys(fields) as Field[]).filter(k=>!validRef(f.scope[k]))
  if(fieldsMissing.length)throw Error('请补全同款交易范围，检查'+fieldsMissing.map(k=>fields[k]).join('、'))
  if(!f.asOf||!validRef(f.source))throw Error('请填写脱敏页面编号和核查时间')
  const quantity=Number(f.scope.quantity)
  if(!Number.isSafeInteger(quantity)||quantity<=0)throw Error('数量必须为正整数')
  const scope:Scope={...f.scope,quantity,currency:'CNY'}
  const observations=profiles.flatMap(profile=>{
    const {amount,ref,at}=f.receipts[profile]
    if(!amount&&!ref&&!at)return []
    if(!amount||!validRef(ref)||!at)throw Error('请补全实付、凭证编号与取证时间，或清空此行。'+person(profile))
    return [{profile,synthetic:f.demo,proof:{scope:{...scope,eligibility:profile},source_ref:ref,
      evidence_id:ref,source_kind:'verified_checkout',review_state:'confirmed',observed_at:new Date(at).toISOString(),
      amount_fen:toFen(amount),price_basis:'total'}}]
  })
  if(!observations.length)throw Error('至少填写一条独立实付记录，缺少的资格可留空')
  if(!f.confirmed)throw Error('请先核对所填凭证是否属于各自的资格与交易范围')
  return {offer_version:1,copy_text:f.text,source_ref:f.source,observed_at:new Date(f.asOf).toISOString(),scope,synthetic:f.demo,observations}
}
export async function post<T>(input:unknown,preview=false):Promise<T>{
  const ctrl=new AbortController()
  const timer=setTimeout(()=>ctrl.abort(),20000)
  try{
    const res=await fetch('/api/compliance/offer-check'+(preview?'/preview':''),{method:'POST',signal:ctrl.signal,
      headers:{'Content-Type':'application/json'},body:JSON.stringify(input)})
    if(!res.ok){
      const body=await res.json().catch(()=>null)
      const problem=body?.detail?.[0]
      throw Error('核查未完成，请检查输入与服务状态（'+res.status+'）'+(problem?.loc?.join(' / ')||''))
    }
    return await res.json()
  }finally{clearTimeout(timer)}
}
