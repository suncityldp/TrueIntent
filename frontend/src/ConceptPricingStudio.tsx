import { useEffect, useState } from 'react'
import {
  api,
  fmt,
  type ConceptOption,
  type ConceptPricingPreset,
  type ConceptPricingResult,
  type Persona,
  type ProviderConfig,
} from './types'

type Props = {
  presets: ConceptPricingPreset[]
  personas: Persona[]
  provider: ProviderConfig
  onOpenModelDrawer: () => void
}

const defaultConcepts: ConceptOption[] = [
  { id: 'C1', name: '概念 A', tagline: '', description: '', target_price: 2499, core_benefits: [] },
  { id: 'C2', name: '概念 B', tagline: '', description: '', target_price: 2299, core_benefits: [] },
]

export default function ConceptPricingStudio({ presets, personas, provider, onOpenModelDrawer }: Props) {
  const [activePresetId, setActivePresetId] = useState<string>(presets[0]?.id ?? 'custom')
  const [mode, setMode] = useState<'price_ladder' | 'van_westendorp' | 'concept_compare'>(presets[0]?.mode ?? 'price_ladder')
  const [conceptTitle, setConceptTitle] = useState(presets[0]?.concept_title ?? '')
  const [conceptDesc, setConceptDesc] = useState(presets[0]?.concept_description ?? '')
  const [coreBenefitsText, setCoreBenefitsText] = useState((presets[0]?.core_benefits ?? []).join('；'))
  const [pricePointsText, setPricePointsText] = useState((presets[0]?.price_points ?? [2199, 2599, 2999, 3499]).join(', '))
  const [concepts, setConcepts] = useState<ConceptOption[]>(presets[0]?.concepts?.length ? presets[0].concepts : defaultConcepts)
  const [busy, setBusy] = useState(false)
  const [error, setError] = useState('')
  const [result, setResult] = useState<ConceptPricingResult | null>(null)

  useEffect(() => {
    if (presets.length > 0 && activePresetId === 'custom' && !conceptTitle) {
      applyPreset(presets[0])
    }
  }, [presets.length])

  function applyPreset(p: ConceptPricingPreset) {
    setActivePresetId(p.id)
    setMode(p.mode)
    if (p.concept_title) setConceptTitle(p.concept_title)
    if (p.concept_description) setConceptDesc(p.concept_description)
    if (p.core_benefits.length) setCoreBenefitsText(p.core_benefits.join('；'))
    if (p.price_points.length) setPricePointsText(p.price_points.join(', '))
    if (p.concepts.length) setConcepts(p.concepts.map(c => ({ ...c, core_benefits: [...c.core_benefits] })))
    setResult(null)
    setError('')
  }

  function updateConcept(idx: number, patch: Partial<ConceptOption>) {
    setActivePresetId('custom')
    setConcepts(prev => prev.map((c, i) => (i === idx ? { ...c, ...patch } : c)))
  }

  async function runEvaluate() {
    if (!provider.chat_model.trim()) {
      onOpenModelDrawer()
      setError('运行新品概念与定价试探前请先配置聊天模型。')
      return
    }
    const parsedPrices = pricePointsText
      .split(/[，,\s]+/)
      .map(s => Number(s.trim()))
      .filter(n => Number.isFinite(n) && n > 0)

    setBusy(true)
    setError('')
    try {
      const res = await api<ConceptPricingResult>('/api/concept-pricing/evaluate', {
        method: 'POST',
        headers: { 'Content-Type': 'application/json' },
        body: JSON.stringify({
          mode,
          concept_title: conceptTitle,
          concept_description: conceptDesc,
          core_benefits: coreBenefitsText.split(/[；;，,\n]+/).map(s => s.trim()).filter(Boolean),
          price_points: parsedPrices,
          concepts: mode === 'concept_compare' ? concepts : [],
          personas,
          provider,
        }),
      })
      setResult(res)
    } catch (cause) {
      setError(String(cause))
    } finally {
      setBusy(false)
    }
  }

  const parsedPriceCount = pricePointsText
    .split(/[，,\s]+/)
    .map(s => Number(s.trim()))
    .filter(n => Number.isFinite(n) && n > 0).length
  const plannedCalls =
    mode === 'van_westendorp'
      ? personas.length
      : mode === 'price_ladder'
        ? personas.length * Math.max(1, parsedPriceCount)
        : personas.length * concepts.length

  return (
    <div className="form-stack">
      {presets.length > 0 && (
        <div className="preset-bar">
          <span className="muted-inline">新品样例：</span>
          <div className="segmented compact">
            {presets.map(p => (
              <button
                key={p.id}
                type="button"
                className={activePresetId === p.id ? 'active' : ''}
                onClick={() => applyPreset(p)}
              >
                {p.title}
              </button>
            ))}
          </div>
        </div>
      )}

      <section className="section-block">
        <div className="section-head">
          <div>
            <h2>新品测款与定价试探</h2>
            <p className="muted-inline">上线前低成本排查涨价断崖、心理可接受价格区间，以及多个新品概念方向谁更打动顾客。</p>
          </div>
          <div className="segmented compact">
            <button type="button" className={mode === 'price_ladder' ? 'active' : ''} onClick={() => setMode('price_ladder')}>
              阶梯定价测断崖
            </button>
            <button type="button" className={mode === 'van_westendorp' ? 'active' : ''} onClick={() => setMode('van_westendorp')}>
              四问测心理价带
            </button>
            <button type="button" className={mode === 'concept_compare' ? 'active' : ''} onClick={() => setMode('concept_compare')}>
              多概念卖点 PK（{concepts.length}/6）
            </button>
          </div>
        </div>

        {mode !== 'concept_compare' ? (
          <div className="form-grid">
            <label>
              新品概念名称
              <input value={conceptTitle} onChange={e => setConceptTitle(e.target.value)} />
            </label>
            {mode === 'price_ladder' && (
              <label>
                测试价格阶梯（2–6 个价位，逗号分隔）
                <input value={pricePointsText} onChange={e => setPricePointsText(e.target.value)} placeholder="2199, 2599, 2999, 3499" />
              </label>
            )}
            <label className="full-span">
              新品概念介绍
              <textarea rows={2} value={conceptDesc} onChange={e => setConceptDesc(e.target.value)} />
            </label>
            <label className="full-span">
              核心利益点（分号分隔）
              <input value={coreBenefitsText} onChange={e => setCoreBenefitsText(e.target.value)} />
            </label>
          </div>
        ) : (
          <div className="variant-list">
            <div className="action-row" style={{ marginBottom: 8 }}>
              <button
                className="subtle-button"
                type="button"
                disabled={concepts.length >= 6}
                onClick={() =>
                  setConcepts(prev => [
                    ...prev,
                    { id: `C${prev.length + 1}`, name: `方向 ${prev.length + 1}`, tagline: '', description: '', target_price: 2499, core_benefits: [] },
                  ])
                }
              >
                + 添加新品概念
              </button>
            </div>
            {concepts.map((c, idx) => (
              <div className="variant-card" key={c.id}>
                <div className="variant-head">
                  <strong>概念 {c.id}</strong>
                  <button
                    className="text-button"
                    type="button"
                    disabled={concepts.length <= 2}
                    onClick={() => setConcepts(prev => prev.filter((_, j) => j !== idx))}
                  >
                    删除
                  </button>
                </div>
                <div className="form-grid">
                  <label>
                    概念名称
                    <input value={c.name} onChange={e => updateConcept(idx, { name: e.target.value })} />
                  </label>
                  <label>
                    目标售价（元）
                    <input type="number" min={0} value={c.target_price} onChange={e => updateConcept(idx, { target_price: Number(e.target.value) || 0 })} />
                  </label>
                  <label>
                    一句话定位
                    <input value={c.tagline} onChange={e => updateConcept(idx, { tagline: e.target.value })} />
                  </label>
                  <label>
                    核心卖点（分号分隔）
                    <input
                      value={c.core_benefits.join('；')}
                      onChange={e =>
                        updateConcept(idx, {
                          core_benefits: e.target.value.split(/[；;，,\n]+/).map(s => s.trim()).filter(Boolean),
                        })
                      }
                    />
                  </label>
                  <label className="full-span">
                    概念描述
                    <textarea rows={2} value={c.description} onChange={e => updateConcept(idx, { description: e.target.value })} />
                  </label>
                </div>
              </div>
            ))}
          </div>
        )}

        <div className="run-bar" style={{ marginTop: 14 }}>
          <div>
            <strong>{personas.length} 位消费者 × {mode === 'van_westendorp' ? '1 次四问定价' : `${Math.round(plannedCalls / Math.max(1, personas.length))} 档`} = {plannedCalls} 次调用</strong>
            <span className="muted-inline">结果属于人群面板 WTP 意向初筛，不可直接替代真实大盘价格弹性测试。</span>
          </div>
          <button className="primary" type="button" disabled={busy} onClick={() => void runEvaluate()}>
            {busy ? '试探计算中…' : provider.chat_model ? '运行新品测款 / 定价试探' : '配置模型并运行'}
          </button>
        </div>

        {error && <div className="error" role="alert" style={{ marginTop: 10 }}>{error}</div>}
      </section>

      {result && (
        <section className="section-block results-section">
          <div className="section-head">
            <div>
              <h2>试探结果 · {result.concept_title || '多新品概念 PK'}</h2>
              <p className="muted-inline">参考有效样本量约 <span className="num">{fmt(result.effective_sample_size, 1)}</span> 位独立顾客（ESS）</p>
            </div>
          </div>

          {result.mode === 'van_westendorp' && result.van_westendorp && (() => {
            const vw = result.van_westendorp
            const pmc = vw.pmc
            const pme = vw.pme
            const hasBand = pmc != null && pme != null
            const lo = hasBand ? Math.min(pmc, pme) : 0
            const hi = hasBand ? Math.max(pmc, pme) : 0
            const minA = Math.max(0, lo * 0.75)
            const maxA = Math.max(1, hi * 1.25)
            const span = Math.max(1, maxA - minA)
            const leftPct = hasBand ? ((lo - minA) / span) * 100 : 20
            const widthPct = hasBand ? Math.max(8, ((hi - lo) / span) * 100) : 60
            return (
              <>
                <div className="result-grid">
                  <div className="result-card leading">
                    <div className="result-card-top"><span>心理可接受价格带 [PMC, PME]</span></div>
                    <h3 className="num">
                      {vw.acceptable_price_range
                        ? `¥${vw.acceptable_price_range[0]} ～ ¥${vw.acceptable_price_range[1]}`
                        : '未交汇'}
                    </h3>
                    <p className="muted-inline">低于最低心理线容易被怀疑质量差；高于上限大多数顾客觉得偏贵。</p>
                  </div>
                  <div className="result-card">
                    <div className="result-card-top"><span>最优心理价 OPP / 中位无差异价 IDP</span></div>
                    <h3 className="num">OPP ¥{fmt(vw.optimal_price_point_opp, 0)} · IDP ¥{fmt(vw.indifference_price_point_idp, 0)}</h3>
                    <p className="muted-inline">纯概念吸引力均分（不看价格）：<span className="num">{fmt(result.mean_concept_appeal_0_100, 1)} / 100</span></p>
                  </div>
                </div>
                <div className="price-band-wrap" style={{ marginTop: 12 }}>
                  <strong>心理价格带区间示意图（越靠近亮绿带，顾客质量信任与划算感越平衡）</strong>
                  <div className="price-band-bar" aria-hidden="true">
                    <div className="price-band-segment" style={{ marginLeft: `${leftPct.toFixed(1)}%`, width: `${widthPct.toFixed(1)}%` }} />
                  </div>
                  <div className="price-band-markers">
                    <div className="price-marker">
                      <span>最低心理底线 (PMC)</span>
                      <strong>¥{fmt(vw.pmc, 0)}</strong>
                      <span>低于此价易疑偷工减料</span>
                    </div>
                    <div className="price-marker">
                      <span>最优平衡价 (OPP)</span>
                      <strong>¥{fmt(vw.optimal_price_point_opp, 0)}</strong>
                      <span>嫌贵与嫌便宜阻力最小</span>
                    </div>
                    <div className="price-marker">
                      <span>心理中位价 (IDP)</span>
                      <strong>¥{fmt(vw.indifference_price_point_idp, 0)}</strong>
                      <span>一半觉得贵、一半觉得值</span>
                    </div>
                    <div className="price-marker">
                      <span>最高容忍上限 (PME)</span>
                      <strong>¥{fmt(vw.pme, 0)}</strong>
                      <span>超出后多数人放弃购买</span>
                    </div>
                  </div>
                </div>
                {vw.diagnostic_note && <div className="notice" style={{ marginTop: 12 }}>{vw.diagnostic_note}</div>}
              </>
            )
          })()}

          {result.mode === 'price_ladder' && result.price_points && (
            <>
              {result.steepest_price_cliff && (
                <div className="notice warn">
                  <strong>最陡涨价断崖</strong>：从 ¥{result.steepest_price_cliff.from_price} 涨到 ¥{result.steepest_price_cliff.to_price}，高意向占比骤降{' '}
                  <span className="num">{Math.round(result.steepest_price_cliff.drop_top_two_box * 100)}%</span>（0–100 分下降 {result.steepest_price_cliff.drop_score_0_100} 分）
                  {result.steepest_price_cliff.over_budget_segments_at_upper.length
                    ? ` · 触发超预算人群：${result.steepest_price_cliff.over_budget_segments_at_upper.join('、')}`
                    : ''}
                </div>
              )}
              <div className="table-wrap">
                <table>
                  <thead>
                    <tr><th>价位 (¥)</th><th>0–100 意愿分</th><th>1–5 意向</th><th>4–5 级高意向</th><th>超预算否决率</th><th>模拟收益参考指数（非真实 GMV）</th><th>主要顾虑</th></tr>
                  </thead>
                  <tbody>
                    {result.price_points.map(pt => (
                      <tr key={pt.price}>
                        <td className="num">¥{pt.price}</td>
                        <td>
                          <div className="bar-row">
                            <div><i style={{ width: `${Math.max(4, pt.mean_score_0_100)}%` }} /></div>
                            <b className="num">{pt.mean_score_0_100}</b>
                          </div>
                        </td>
                        <td className="num">{pt.expected_intent_score}</td>
                        <td className="num">{Math.round(pt.top_two_box_probability * 100)}%</td>
                        <td className="num">{Math.round(pt.over_budget_veto_rate * 100)}%</td>
                        <td className="num">{pt.exploratory_revenue_index}</td>
                        <td>{pt.top_barriers.map(([b, c]) => `${b}(${c})`).join('；') || '—'}</td>
                      </tr>
                    ))}
                  </tbody>
                </table>
              </div>
            </>
          )}

          {result.mode === 'concept_compare' && result.concepts && (
            <>
              {result.leader_gap && (
                <div className="notice">
                  排名第一（{result.leader_gap.leader_id}）领先第二（{result.leader_gap.runner_up_id}）{' '}
                  <span className="num">{result.leader_gap.mean_diff_0_100}</span> 分（0–100 刻度 · 配对误差 ±<span className="num">{fmt(result.leader_gap.paired_se_0_100, 2)}</span> · ESS <span className="num">{fmt(result.effective_sample_size, 1)}</span>）。
                </div>
              )}
              <div className="result-grid">
                {result.concepts.map((c, idx) => (
                  <div className={`result-card${idx === 0 ? ' leading' : ''}`} key={c.id}>
                    <div className="result-card-top">
                      <span>#{idx + 1} · {c.id}</span>
                      <span className="muted-inline">目标价 ¥{c.target_price}</span>
                    </div>
                    <h3>{c.name}</h3>
                    <div className="score-row">
                      <div className="big-number num">{c.mean_score_0_100} <small>/ 100</small></div>
                      <div className="score-meta">
                        <span>性价比</span>
                        <strong className="num">{c.value_for_money_0_100}</strong>
                      </div>
                      <div className="score-meta">
                        <span>差异化</span>
                        <strong className="num">{c.uniqueness_0_100}</strong>
                      </div>
                    </div>
                    <div className="barriers-box">
                      <strong>打动点</strong>
                      <p>{c.top_motives.map(([m, cnt]) => `${m}（${cnt}）`).join(' · ') || '—'}</p>
                      <strong>阻力点</strong>
                      <p>{c.top_barriers.map(([b, cnt]) => `${b}（${cnt}）`).join(' · ') || '—'}</p>
                    </div>
                  </div>
                ))}
              </div>
            </>
          )}

          <p className="muted-inline" style={{ marginTop: 10 }}>{result.note}</p>
        </section>
      )}
    </div>
  )
}
