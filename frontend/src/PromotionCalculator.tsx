import { useState } from 'react'

type RuleKind = 'instant_reduction' | 'threshold_reduction' | 'percentage' | 'coupon' | 'subsidy' | 'bundle' | 'trade_in'
type Eligibility = 'eligible' | 'ineligible' | 'unknown'
type Rule = { id: string; kind: RuleKind; source_text: string; eligibility: Eligibility; mode: 'amount' | 'rate'; amount: string; rate: string; cap: string; minimum_subtotal: string; minimum_quantity: string; exclusive_group: string }
type Quote = { status: string; base_merchandise: string; final_price: string | null; total_discount?: string; service_fees?: string; pending_rule_ids?: string[]; applied_rules?: { id: string; kind: string; status: string; discount: string; merchandise_after: string }[]; calculation_note: string }
const ruleStatus: Record<string, string> = { applied: '已使用', ineligible: '资格不符', below_quantity_threshold: '未满件数', below_amount_threshold: '未满金额' }

const kinds: { value: RuleKind; label: string }[] = [
  { value: 'instant_reduction', label: '立减' }, { value: 'threshold_reduction', label: '满减' },
  { value: 'percentage', label: '比例折扣' }, { value: 'coupon', label: '优惠券' },
  { value: 'subsidy', label: '补贴' }, { value: 'bundle', label: '套购' }, { value: 'trade_in', label: '以旧换新' },
]

export default function PromotionCalculator({
  onApplyQuote,
}: {
  onApplyQuote?: (finalPrice: number, summary: string) => void
} = {}) {
  const [unitPrice, setUnitPrice] = useState('')
  const [quantity, setQuantity] = useState('1')
  const [shippingFee, setShippingFee] = useState('0')
  const [installationFee, setInstallationFee] = useState('0')
  const [otherFee, setOtherFee] = useState('0')
  const [rules, setRules] = useState<Rule[]>([])
  const [quote, setQuote] = useState<Quote | null>(null)
  const [error, setError] = useState('')
  const [busy, setBusy] = useState(false)

  function changeRule(index: number, patch: Partial<Rule>) { setRules(rules.map((rule, i) => i === index ? { ...rule, ...patch } : rule)); setQuote(null) }
  function addRule() { const nextId = Math.max(0, ...rules.map(rule => Number(/^rule-(\d+)$/.exec(rule.id)?.[1] ?? 0))) + 1; setRules([...rules, { id: `rule-${nextId}`, kind: 'instant_reduction', source_text: '', eligibility: 'unknown', mode: 'amount', amount: '', rate: '', cap: '', minimum_subtotal: '', minimum_quantity: '', exclusive_group: '' }]); setQuote(null) }

  async function calculate() {
    setBusy(true); setError(''); setQuote(null)
    const payload = {
      unit_price: unitPrice, quantity: Number(quantity), shipping_fee: shippingFee, installation_fee: installationFee, other_service_fee: otherFee,
      rules: rules.map(rule => ({
        id: rule.id, kind: rule.kind, source_text: rule.source_text, eligibility: rule.eligibility,
        ...(rule.mode === 'amount' ? { amount: rule.amount } : { rate: rule.rate === '' ? '' : String(Number(rule.rate) / 100) }),
        ...(rule.cap ? { cap: rule.cap } : {}),
        ...(rule.minimum_subtotal ? { minimum_subtotal: rule.minimum_subtotal } : {}),
        ...(rule.minimum_quantity ? { minimum_quantity: Number(rule.minimum_quantity) } : {}),
        exclusive_group: rule.exclusive_group,
      })),
    }
    try {
      const response = await fetch('/api/promotions/quote', { method: 'POST', headers: { 'Content-Type': 'application/json' }, body: JSON.stringify(payload) })
      const result = await response.json()
      if (!response.ok) throw new Error(JSON.stringify(result.detail))
      setQuote(result)
    } catch (cause) { setError(String(cause)) } finally { setBusy(false) }
  }

  return <section className="card"><div className="section-title"><span className="step">01</span><div><h2>结构化优惠试算</h2><p>依据已确认的规则、资格和执行顺序计算；不会从营销文案猜测最终价格。</p></div></div>
    <div className="notice">规则按下方顺序作用于当前商品小计，服务费最后加入。资格不明时只列待确认规则，不给出确定到手价。</div>
    <div className="grid two"><label>未优惠单价 · 元<input type="number" min="0" step="0.01" value={unitPrice} onChange={e => { setUnitPrice(e.target.value); setQuote(null) }} /></label><label>件数<input type="number" min="1" step="1" value={quantity} onChange={e => { setQuantity(e.target.value); setQuote(null) }} /></label><label>配送费 · 元<input type="number" min="0" step="0.01" value={shippingFee} onChange={e => { setShippingFee(e.target.value); setQuote(null) }} /></label><label>安装费 · 元<input type="number" min="0" step="0.01" value={installationFee} onChange={e => { setInstallationFee(e.target.value); setQuote(null) }} /></label><label>其他服务费（含拆旧等）· 元<input type="number" min="0" step="0.01" value={otherFee} onChange={e => { setOtherFee(e.target.value); setQuote(null) }} /></label></div>
    <h3 className="subheading">优惠规则</h3>{rules.map((rule, index) => <div className="variant" key={index}><div className="variant-head"><span>第 {index + 1} 条规则</span><button className="text-button" onClick={() => { setRules(rules.filter((_, i) => i !== index)); setQuote(null) }}>移除</button></div><div className="grid two"><label>规则 ID<input value={rule.id} onChange={e => changeRule(index, { id: e.target.value })} /></label><label>类型<select value={rule.kind} onChange={e => { const kind = e.target.value as RuleKind; changeRule(index, { kind, mode: kind === 'percentage' ? 'rate' : 'amount' }) }}>{kinds.map(item => <option key={item.value} value={item.value}>{item.label}</option>)}</select></label><label className="wide">原始规则文字<input value={rule.source_text} onChange={e => changeRule(index, { source_text: e.target.value })} placeholder="粘贴可核对的优惠规则" /></label><label>资格<select value={rule.eligibility} onChange={e => changeRule(index, { eligibility: e.target.value as Eligibility })}><option value="unknown">未确认</option><option value="eligible">符合</option><option value="ineligible">不符合</option></select></label><label>减额方式<select value={rule.mode} onChange={e => changeRule(index, { mode: e.target.value as Rule['mode'] })}><option value="amount">固定金额</option><option value="rate">百分比</option></select></label><label>{rule.mode === 'amount' ? '减额 · 元' : '折扣比例 · %'}<input type="number" min="0" step="0.01" value={rule.mode === 'amount' ? rule.amount : rule.rate} onChange={e => changeRule(index, rule.mode === 'amount' ? { amount: e.target.value } : { rate: e.target.value })} /></label><label>减额上限 · 元<input type="number" min="0" step="0.01" value={rule.cap} onChange={e => changeRule(index, { cap: e.target.value })} placeholder="选填" /></label><label>最低商品小计 · 元<input type="number" min="0" step="0.01" value={rule.minimum_subtotal} onChange={e => changeRule(index, { minimum_subtotal: e.target.value })} placeholder={rule.kind === 'threshold_reduction' ? '满减必填' : '选填'} /></label><label>最少件数<input type="number" min="2" step="1" value={rule.minimum_quantity} onChange={e => changeRule(index, { minimum_quantity: e.target.value })} placeholder={rule.kind === 'bundle' ? '套购必填' : '选填'} /></label><label>互斥组<input value={rule.exclusive_group} onChange={e => changeRule(index, { exclusive_group: e.target.value })} placeholder="同组只能用一条" /></label></div></div>)}<button className="subtle-button" onClick={addRule}>＋ 添加优惠规则</button>
    <div className="run-bar"><div><strong>计算到手价</strong><span>金额保留到分；输入和结果都只用于本次试算。</span></div><button className="primary" disabled={busy || !unitPrice} onClick={calculate}>{busy ? '计算中…' : '计算 →'}</button></div>
    {error && <p className="error">{error}</p>}
    {quote && <div className="results"><h3>试算结果</h3><p>商品原价：{quote.base_merchandise} 元 · 状态：{quote.status === 'quoted' ? '已计算' : '资格待确认'}</p>{quote.final_price !== null ? <><p><strong>到手价：{quote.final_price} 元</strong>（优惠 {quote.total_discount} 元，服务费 {quote.service_fees} 元）</p>{onApplyQuote && <button className="primary" onClick={() => onApplyQuote(Number(quote.final_price), rules.map(r => r.source_text).filter(Boolean).join('；'))}>一键填入当前实验商品到手价</button>}<p>用于方案实验时，请同步核对商品条件和每套方案文案中的价格与权益。</p><div className="table-wrap"><table><thead><tr><th>规则</th><th>执行状态</th><th>减额</th><th>商品小计</th></tr></thead><tbody>{quote.applied_rules?.map(rule => <tr key={rule.id}><td>{rule.id}</td><td>{ruleStatus[rule.status] ?? rule.status}</td><td>{rule.discount}</td><td>{rule.merchandise_after}</td></tr>)}</tbody></table></div></> : <p>待确认规则：{quote.pending_rule_ids?.join('、')}</p>}<p className="muted">{quote.calculation_note}</p></div>}
  </section>
}
