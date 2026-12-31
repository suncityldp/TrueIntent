import { useRef, useState } from 'react'
import { api } from './types'
import {reason,type Check} from './audit'

const fields = {
  platform: '平台', shop: '店铺', product_id: '商品编号', sku_id: 'SKU',
  specs: '规格与套装', quantity: '数量', region: '地区', channel: '渠道',
  eligibility: '会员、优惠券及补贴资格', service: '送装服务', period: '活动适用时段',
}
type Inputs = Record<string, string>
type Scan = {
  analysis_id: string
  revision: number
  verification_state: 'verified' | 'unverified' | 'rule_based' | 'unknown_scope' | 'conflict'
  price_facts: { role: string; amount_fen: number | null; text: string; fact_id: string }[]
  findings: { tags: string[]; suggested_fix: string; text: string }[]
  condition_checks: { text: string; status: string }[]
  advertised_price_fen: number | null
  verified_price_fen: number | null
  calculated_price_fen: number | null
  gap_fen: number | null
  usable_copy: string
  revision_check?: Check
  blockers: string[]
}
const labels = {verified:'已有独立核价', unverified:'尚未核价', rule_based:'规则试算', unknown_scope:'待补范围', conflict:'依据冲突'}
const yuan = (value: number | null) => value == null ? '待确认' : '¥' + (value / 100).toFixed(2)
function amount(input?: string) {
  if (!input) return null
  if (!/^\d+(\.\d{1,2})?$/.test(input)) throw new Error('金额请填非负元数，最多两位小数')
  const [whole, decimal = ''] = input.split('.')
  const fen = Number(whole + decimal.padEnd(2, '0'))
  if (!Number.isSafeInteger(fen)) throw new Error('金额过大')
  return fen
}
const proofKeys = ['amount', 'kind', 'reference', 'observed', 'conditions', 'services']
export default function ComplianceCheck() {
  const [form, setForm] = useState<Inputs>({})
  const [answer, setAnswer] = useState<{request:unknown; analysis:Scan} | null>(null)
  const [error, setError] = useState('')
  const [busy, setBusy] = useState(false)
  const revision = useRef(1)
  const report = answer?.analysis
  function edit(key: string, value: string) {
    revision.current++
    const next = {...form, [key]: value}
    if (key in fields || key === 'pageRef'||['member','coupon','trade_in'].includes(key)) for (const name of proofKeys) delete next[name]
    setForm(next)
    setAnswer(null)
    setBusy(false)
    setError('')
  }
  function input(key: string, label: string, type = 'text') {
    return <label key={key}>{label}<input type={type} maxLength={180} value={form[key] || ''} onChange={e=>edit(key,e.target.value)} /></label>
  }
  function area(key: string, label: string) {
    return <label>{label}<textarea rows={3} value={form[key] || ''} onChange={e=>edit(key,e.target.value)}/></label>
  }
  function requestBody() {
    if (!form.copy?.trim()) throw new Error('请填写页面原文')
    const scope = Object.fromEntries(Object.keys(fields).map(k=>[k,form[k] ? k === 'quantity' ? Number(form[k]) : form[k] : null]))
    const evidence = []
    if (proofKeys.some(k=>form[k])) {
      if (!form.kind || !form.reference?.trim() || !form.observed) throw new Error('请补齐凭证类型、原始引用与取证时间')
      evidence.push({
        scope, source_kind:form.kind, source_ref:form.reference, evidence_id:form.reference,
        amount_fen:amount(form.amount), observed_at:new Date(form.observed).toISOString(), review_state:'confirmed',
        mandatory_conditions:form.conditions?.split('\n').filter(Boolean) || [],
        included_services:form.services?.split('\n').filter(Boolean) || [],
      })
    }
    return {
      scan_version:2, visible_stimulus:{display_title:form.copy}, scope,
      qualifications:Object.fromEntries(['member','coupon','trade_in'].filter(k=>form[k]).map(k=>[k,form[k]==='yes'])),
      source_ref:form.pageRef || 'manual-page', observed_at:new Date().toISOString(),
      source_kind:'manual_transcription', revision:revision.current, candidate_copy:form.b || '', evidence,
    }
  }
  async function check(file?: File) {
    const seq = ++revision.current
    setError('')
    setAnswer(null)
    setBusy(true)
    try {
      if (file && file.size>4*1024*1024) throw new Error('报告超过 4 MiB')
      const request = file ? JSON.parse(await file.text()).request : requestBody()
      if (request?.scan_version!==2) throw new Error('请选择侧栏导出的 v2 核对报告')
      const analysis = await api<Scan>('/api/compliance/scan',{method:'POST', headers:{'Content-Type':'application/json'},body:JSON.stringify(request)})
      if (revision.current === seq) {
        if (file) setForm({})
        setAnswer({request,analysis})
      }
    } catch(e) {
      if (revision.current === seq) setError(String(e))
    } finally {
      if (revision.current === seq) setBusy(false)
    }
  }
  function download() {
    const a=document.createElement('a')
    a.href=URL.createObjectURL(new Blob([JSON.stringify(answer,null,2)],{type:'application/json'}))
    a.download='scan-'+report?.analysis_id.slice(0,12)+'.json'
    a.click()
    setTimeout(()=>URL.revokeObjectURL(a.href),1000)
  }
  return <section className="section-block" style={{overflowWrap:'anywhere'}}>
    <h2>促销承诺核对 · {labels[report?.verification_state || 'unverified']}</h2>
    <p>宣传价 {yuan(report?.advertised_price_fen ?? null)}　独立核价 {yuan(report?.verified_price_fen ?? null)}　应付减宣传 {yuan(report?.gap_fen ?? null)}</p>
    <label>重算侧栏报告（JSON）<input type="file" accept=".json" disabled={busy} onChange={e=>{const file=e.target.files?.[0];if(file)void check(file);e.target.value=''}}/></label>
    <div className="form-grid">
      <div className="variant-card">
        {area('copy','页面公开原文')}
        {input('pageRef','原图或采集编号（匿名）')}
        {area('b','B 稿承诺核对（选填）')}
        <details>
          <summary>适用范围 · 修改任一项后须重新补证</summary>
          {Object.entries(fields).map(([k,v])=>input(k,v,k==='quantity'?'number':'text'))}
          {Object.entries({member:'会员',coupon:'已领券',trade_in:'可交旧机'}).map(([k,v])=>
            <label key={k}>{v}<select value={form[k]||''} onChange={e=>edit(k,e.target.value)}>
              <option value="">未知</option><option value="yes">是</option><option value="no">否</option>
            </select></label>)}
        </details>
      </div>
      <div className="variant-card">
        <label>独立依据（可留空初筛）<select value={form.kind || ''} onChange={e=>edit('kind',e.target.value)}>
          <option value="">未提供</option><option value="verified_checkout">同条件收银台</option><option value="verified_receipt">实付凭证</option><option value="merchant_rule">商家规则</option><option value="local_ocr">宣传图 OCR（仅供参考）</option>
        </select></label>
        {input('reference','原始依据引用（匿名）')}
        {input('observed','取证时间（本地）','datetime-local')}
        {input('amount','凭证总价（元）')}
        {area('conditions','必要条件与另收费项，每行一条')}
        {area('services','已核实权益，每行一条')}
      </div>
    </div>
    <button type="button" className="primary" disabled={busy} onClick={()=>void check()}>{busy?'正在核对':'核对承诺'}</button>
    {error && <p role="alert">{error}</p>}
    {report && <div role="status">
      <p>分析 {report.analysis_id} · 修订 {report.revision} · CNY</p>
      {report.price_facts.map(f=><p key={f.fact_id}>{f.text} · {f.role} · {yuan(f.amount_fen)}</p>)}
      {report.condition_checks.map(c=><p key={c.text}>{c.text} · {c.status}</p>)}
      {report.findings.map((f,i)=><p key={i}>{f.tags.join(' / ')} · {f.suggested_fix}</p>)}
      {report.calculated_price_fen!=null && <p>规则试算 {yuan(report.calculated_price_fen)}</p>}
      <p>原页核查 {report.blockers.map(reason).join(' / ') || '未发现，仍需人工复核'}</p>
      {report.revision_check?.status==='ready'&&report.usable_copy
        ? <p>依据支持的修订稿　{report.usable_copy}</p>
        : <p>修订稿暂不可用　{report.revision_check?.reasons.map(reason).join(' / ')||'请在新版服务重新核对'}</p>}
      <button type="button" className="subtle-button" onClick={download}>导出核对报告</button>
    </div>}
  </section>
}
