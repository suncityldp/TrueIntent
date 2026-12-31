import { useEffect, useRef, useState } from 'react'
import sample from '../../examples/v092/air-conditioner.json'
import './quote.css'

type Rule = { rule_id: string; eligibility: boolean | null; source_ref: string }
type Request = { quote_version: 2; rules: Rule[]; synthetic?: boolean; scope?: { product_id?: string; sku_id?: string; region?: string; eligibility?: string }; observed_at?: string }
type Scenario = {
  scenario_id: string
  checkout_pay_now_fen: number
  total_cost_to_use_fen: number
  effective_post_rebate_fen: number
  advertised_gap_fen: number | null
  budget_shortfall_fen: number | null
  verification_state: string
  rule_trace: {rule_id:string;basis_fen:number;discount_fen:number;after_fen:number;reason?:string;source_ref:string}[]
  money_flows: {event_id:string;kind:string;amount_fen:number;condition:string;status:string}[]
  pending_event_ids: string[]
  findings: {code:string;action:string}[]
}
type Report = {analysis_id:string;status:string;verification_state:string;scenarios:Scenario[]}
const money=(v:number|null)=>v===null?'未知':(v/100).toFixed(2)
const labels:Record<string,string>={rule_based:'规则试算',verified:'已核实',unknown_scope:'待补范围',conflict:'凭证冲突',unverified:'尚未核价'}
const display:Record<string,string>={service_now:'当场服务费',service_later:'后续服务费',card:'E 卡（不抵现金）',asset_credit:'旧机抵付',asset_income:'旧机回收收入',deposit:'已付定金',rebate:'现金返还',points:'积分',coupon:'优惠券',merchant_receivable:'商家补足',paid:'已支付',received:'已到账',confirmed:'已确认',conditional:'有条件',pending:'待确认',shop:'店铺券',grant:'专项补贴',below_threshold:'未达门槛',ineligible_or_not_selected:'资格未满足或未选用',cash_outlay_shock:'即时支付与宣传有落差',settlement_conflict:'独立凭证与试算不符'}
const nameOf=(key:string)=>display[key]||key
const empty=JSON.stringify({quote_version:2,currency:'CNY',lines:[],rules:[],flows:[],evidence:[]},null,2)

export default function QuoteWorkbench(){
  const dialog=useRef<HTMLDialogElement>(null)
  const [raw,setRaw]=useState(empty)
  const [data,setData]=useState<{input:Request;report:Report}>()
  const [error,setError]=useState('')
  const [busy,setBusy]=useState(false)
  const active=useRef<AbortController|null>(null)
  useEffect(()=>()=>active.current?.abort(),[])
  function reset(text:string){
    active.current?.abort()
    setData(undefined);setError('');setRaw(text);setBusy(false)
  }
  async function calculate(text:string){
    reset(text)
    const request=new AbortController()
    active.current=request
    setBusy(true)
    try{
      const parsed=JSON.parse(text)
      if (parsed && 'input' in Object(parsed) && 'quote_version' in Object(parsed)) throw new Error('核价单含两份输入，请只保留一份')
      const input=(parsed?.input??parsed) as Request
      if(input.quote_version!==2) throw new Error('请导入 quote_version 为 2 的核价单')
      if(parsed.input)setRaw(JSON.stringify(input,null,2))
      const res=await fetch('/api/promotions/quote',{method:'POST',headers:{'Content-Type':'application/json'},body:JSON.stringify(input),signal:request.signal})
      const result=await res.json()
      if(!res.ok) throw new Error(Array.isArray(result.detail)?result.detail.map((v:{loc:string[];msg:string})=>v.loc.join('.')+' '+v.msg).join(' / '):JSON.stringify(result.detail))
      if(!request.signal.aborted)setData({input,report:result})
    }catch(e){if(!request.signal.aborted)setError(String(e))}
    finally{if(!request.signal.aborted)setBusy(false)}
  }
  function download(){
    if(!data)return
    const url=URL.createObjectURL(new Blob([JSON.stringify(data,null,2)],{type:'application/json'}))
    const a=document.createElement('a');a.download='quote-'+data.report.analysis_id.slice(0,10)+'.json';a.href=url;a.click()
    setTimeout(()=>URL.revokeObjectURL(url),1000)
  }
  function quick(e:React.FormEvent<HTMLFormElement>){
    e.preventDefault()
    const form=new FormData(e.currentTarget)
    const read=(key:string)=>String(form.get(key)||'').trim()
    const fen=(key:string)=>{
      const value=read(key)
      if(!value)return undefined
      if(!/^\d+(?:\.\d{1,2})?$/.test(value))throw Error('请输入非负元金额，最多两位小数')
      const [whole,frac='']=value.split('.')
      return Number(whole+frac.padEnd(2,'0'))
    }
    try{
      const coupon=fen('coupon'), grant=read('grant')
      const rules=[]
      if(coupon!==undefined)rules.push({rule_id:'shop',amount_fen:coupon,stage:'discount',kind:'fixed',applies_to:['L1'],source_ref:read('source'),eligibility:null})
      if(grant)rules.push({rule_id:'grant',stage:'policy',kind:'rate',rate_bps:Number(grant),cap_fen:fen('cap'),applies_to:['L1'],source_ref:read('source'),eligibility:null})
      const sku_id=read('sku')
      void calculate(JSON.stringify({quote_version:2,currency:'CNY',observed_at:new Date().toISOString(),scope:{sku_id,region:read('region'),product_id:read('product'),quantity:1},lines:[{line_id:'L1',sku_id,quantity:1,unit_promo_fen:fen('amount')}],advertised_price_fen:fen('advert'),budget_now_fen:fen('budget'),rules},null,2))
    }catch(cause){reset(raw);setError(String(cause))}
  }
  const scope=data?.input.scope
  return <>
    <button id="quote-open" onClick={()=>dialog.current?.showModal()}>优惠与实际支出</button>
    <dialog className="q92" ref={dialog} aria-labelledby="quote-title">
      <header><button type="button" onClick={()=>dialog.current?.close()}>关闭</button><h2 id="quote-title">核算这笔订单</h2>
        <div>{data?.input.synthetic?'合成演示 · ':''}{scope?.product_id||'商品待确认'} / {scope?.sku_id||'规格待确认'} / {scope?.region||'地区待确认'} / {scope?.eligibility||'资格待确认'} · {data?.input.observed_at||'时点待确认'} · {labels[data?.report.verification_state||'unverified']}</div>
      </header>
      <div className="action-row"><button id="quote-demo" onClick={()=>calculate(JSON.stringify(sample,null,2))}>加载空调示例</button>
        <label>导入订单和凭证 JSON<input type="file" accept=".json" onChange={async e=>{
          const f=e.target.files?.[0];e.target.value=''
          if(!f)return
          reset(empty)
          const read=new AbortController()
          active.current=read
          try{
            if(f.size>8*1024*1024)throw Error('核价单超过 8 MiB，请拆分')
            const text=await f.text()
            if(!read.signal.aborted)await calculate(text)
          }catch(cause){if(!read.signal.aborted)setError(String(cause))}
        }}/></label>
        <button onClick={()=>reset(empty)}>新建</button>
      </div>
      <details><summary>手工试算单件商品 · 金额用元，资格初始未知</summary>
        <form onSubmit={quick} className="q92-fields">
          <label>商品<input name="product" required/></label><label>规格编号<input name="sku" required/></label>
          <label>地区<input name="region" required/></label><label>优惠依据编号<input name="source" required/></label>
          <label>活动价<input name="amount" inputMode="decimal" required/></label><label>店铺券减额<input name="coupon" inputMode="decimal"/></label>
          <label>券后补贴（基点，15% 填 1500）<input type="number" name="grant" min={0} max={10000}/></label>
          <label>补贴上限<input name="cap" inputMode="decimal"/></label><label>宣传即付价<input name="advert" inputMode="decimal"/></label>
          <label>即时预算<input name="budget" inputMode="decimal"/></label>
          <button className="primary" type="submit">生成试算情景</button>
        </form>
      </details>
      <details><summary>编辑商品、优惠规则、资格、费用和凭证（金额用分）</summary>
        <textarea rows={14} value={raw} aria-label="核价规则" onChange={e=>reset(e.target.value)}/>
      </details>
      <div className="action-row"><button className="primary" disabled={busy} onClick={()=>calculate(raw)}>{busy?'计算中…':'按规则核算'}</button><button id="quote-export" disabled={!data} onClick={download}>导出凭证、假设和明细</button></div>
      {error&&<p role="alert">{error}</p>}
      {data&&<>
        <div className="q92-fields">{data.input.rules?.map((r,i)=><label key={r.rule_id}>{nameOf(r.rule_id)} · {r.source_ref}
          <select id={'quote-'+r.rule_id} value={r.eligibility===null?'unknown':String(r.eligibility)} onChange={e=>{
            const next=structuredClone(data.input)
            next.rules[i].eligibility=e.target.value==='unknown'?null:e.target.value==='true'
            void calculate(JSON.stringify(next,null,2))
          }}><option value="unknown">未知，列出情景</option><option value="true">符合</option><option value="false">不符合</option></select>
        </label>)}</div>
        {data.report.status!=='quoted'&&<p role="alert">{data.report.status} · 请检查购物篮、政策时点、互斥关系和执行顺序。未算完的情景不能当作完整范围。</p>}
        {data.report.scenarios.map((s,i)=><article key={s.scenario_id}>
          <h3>情景 {i+1} · {labels[s.verification_state]} · 人民币元</h3>
          <div className="q92-values">
            <div>今天还要付<strong id={!i?'quote-now':undefined}>{money(s.checkout_pay_now_fen)}</strong></div>
            <div>装好累计支出<strong id={!i?'quote-total':undefined}>{money(s.total_cost_to_use_fen)}</strong></div>
            <div>即时预算缺口<strong id={!i?'quote-gap':undefined}>{money(s.budget_shortfall_fen)}</strong></div>
          </div>
          <p>即时支付与宣传差额 {money(s.advertised_gap_fen)} 元 · 扣已到账现金后累计 {money(s.effective_post_rebate_fen)} 元</p>
          <h4>之后可能拿到与其他费用</h4>
          {s.money_flows.map(f=><p key={f.event_id}>{nameOf(f.kind)} · {money(f.amount_fen)} 元 · {f.condition} · {nameOf(f.status)}</p>)}
          {s.rule_trace.map(t=><p key={t.rule_id}>{nameOf(t.rule_id)} · 基数 {money(t.basis_fen)} − 优惠 {money(t.discount_fen)} · 余额 {money(t.after_fen)}　{t.reason&&nameOf(t.reason)}（{t.source_ref}）</p>)}
          {s.findings.map(f=><p key={f.code}>{nameOf(f.code)} · {f.action}</p>)}
          <details><summary>分摊、情景和凭证差额（分）</summary><pre>{JSON.stringify(s,null,2)}</pre></details>
        </article>)}
      </>}
    </dialog>
  </>
}
