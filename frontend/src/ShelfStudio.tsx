import { useEffect, useState } from 'react'
import {
  api,
  fmt,
  type Persona,
  type ProviderConfig,
  type ShelfComparisonResult,
  type ShelfItem,
  type ShelfPreset,
} from './types'

type Props = {
  presets: ShelfPreset[]
  personas: Persona[]
  provider: ProviderConfig
  onOpenModelDrawer: () => void
}

export default function ShelfStudio({ presets, personas, provider, onOpenModelDrawer }: Props) {
  const [activePresetId, setActivePresetId] = useState<string>(presets[0]?.id ?? 'custom')
  const [categoryContext, setCategoryContext] = useState<string>(presets[0]?.category_context ?? '电商搜索货架')
  const [items, setItems] = useState<ShelfItem[]>(
    presets[0]?.items ?? [
      { id: 'self', is_self: true, brand: '自家旗舰', title: '', price: 2999, highlights: [], promo_text: '', service_text: '' },
      { id: 'comp1', is_self: false, brand: '竞品甲', title: '', price: 2799, highlights: [], promo_text: '', service_text: '' },
    ],
  )
  const [randomizeOrder, setRandomizeOrder] = useState(true)
  const [cautiousPrior, setCautiousPrior] = useState(true)
  const [busy, setBusy] = useState(false)
  const [error, setError] = useState('')
  const [result, setResult] = useState<ShelfComparisonResult | null>(null)

  useEffect(() => {
    if (presets.length > 0 && activePresetId === 'custom' && items.every(it => !it.title)) {
      applyPreset(presets[0])
    }
  }, [presets.length])

  function applyPreset(p: ShelfPreset) {
    setActivePresetId(p.id)
    setCategoryContext(p.category_context)
    setItems(p.items.map(it => ({ ...it, highlights: [...it.highlights] })))
    setResult(null)
    setError('')
  }

  function updateItem(idx: number, patch: Partial<ShelfItem>) {
    setActivePresetId('custom')
    setItems(prev => prev.map((it, i) => (i === idx ? { ...it, ...patch } : it)))
  }

  function markSelf(idx: number) {
    setActivePresetId('custom')
    setItems(prev => prev.map((it, i) => ({ ...it, is_self: i === idx })))
  }

  function addItem() {
    if (items.length >= 6) return
    setActivePresetId('custom')
    setItems(prev => [
      ...prev,
      {
        id: `comp_${prev.length + 1}`,
        is_self: false,
        brand: `竞品${prev.length}`,
        title: '新竞品商品标题',
        price: 2999,
        highlights: ['核心参数'],
        promo_text: '',
        service_text: '',
      },
    ])
  }

  async function runShelf() {
    if (!provider.chat_model.trim()) {
      onOpenModelDrawer()
      setError('运行竞品货架比价前请先配置聊天模型。')
      return
    }
    if (items.some(it => !it.title.trim())) {
      setError('请为货架上的每个商品填写名称标题。')
      return
    }
    setBusy(true)
    setError('')
    try {
      const res = await api<ShelfComparisonResult>('/api/shelf/compare', {
        method: 'POST',
        headers: { 'Content-Type': 'application/json' },
        body: JSON.stringify({
          category_context: categoryContext,
          items,
          personas,
          provider,
          randomize_shelf_order: randomizeOrder,
          cautious_prior: cautiousPrior,
        }),
      })
      setResult(res)
    } catch (cause) {
      setError(String(cause))
    } finally {
      setBusy(false)
    }
  }

  return (
    <div className="form-stack">
      {presets.length > 0 && (
        <div className="preset-bar">
          <span className="muted-inline">货架样例：</span>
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
            <h2>竞品货架比价（{items.length}/6 款同屏挑一）</h2>
            <p className="muted-inline">自动隐藏自家标记并跨画像轮换货架先后位置，允许消费者选「暂不购买」，输出选择份额与竞品抢客归因。</p>
          </div>
          <div className="action-row">
            <button className="subtle-button" type="button" disabled={items.length >= 6} onClick={addItem}>
              + 添加货架商品
            </button>
          </div>
        </div>

        <div className="form-grid" style={{ marginBottom: 12 }}>
          <label>
            浏览货架场景
            <input value={categoryContext} onChange={e => setCategoryContext(e.target.value)} />
          </label>
          <div style={{ display: 'flex', gap: 16, alignItems: 'center', paddingTop: 18 }}>
            <label style={{ display: 'inline-flex', alignItems: 'center', gap: 6 }}>
              <input type="checkbox" checked={randomizeOrder} onChange={e => setRandomizeOrder(e.target.checked)} style={{ width: 'auto' }} />
              轮换货架位防位置偏置
            </label>
            <label style={{ display: 'inline-flex', alignItems: 'center', gap: 6 }}>
              <input type="checkbox" checked={cautiousPrior} onChange={e => setCautiousPrior(e.target.checked)} style={{ width: 'auto' }} />
              审慎消费先验
            </label>
          </div>
        </div>

        <div className="variant-list">
          {items.map((item, idx) => (
            <div className={item.is_self ? 'variant-card self-card' : 'variant-card'} key={item.id}>
              <div className="variant-head">
                <div style={{ display: 'flex', alignItems: 'center', gap: 10 }}>
                  <strong>{item.is_self ? '自家商品' : `竞品 ${idx + 1}`}</strong>
                  <label style={{ display: 'inline-flex', alignItems: 'center', gap: 4, fontSize: 12 }}>
                    <input type="radio" name="shelfSelfItem" checked={item.is_self} onChange={() => markSelf(idx)} style={{ width: 'auto' }} />
                    设为自家分析主体
                  </label>
                </div>
                <button
                  className="text-button"
                  type="button"
                  disabled={items.length <= 2}
                  onClick={() => setItems(prev => prev.filter((_, j) => j !== idx))}
                >
                  移除
                </button>
              </div>
              <div className="form-grid">
                <label>
                  品牌 / 定位标签
                  <input value={item.brand} onChange={e => updateItem(idx, { brand: e.target.value })} />
                </label>
                <label>
                  商品标题
                  <input value={item.title} onChange={e => updateItem(idx, { title: e.target.value })} />
                </label>
                <label>
                  展示到手价（元）
                  <input type="number" min={0} value={item.price} onChange={e => updateItem(idx, { price: Number(e.target.value) || 0 })} />
                </label>
                <label>
                  核心卖点（逗号或分号分隔）
                  <input
                    value={item.highlights.join('；')}
                    onChange={e =>
                      updateItem(idx, {
                        highlights: e.target.value.split(/[；;，,\n]+/).map(s => s.trim()).filter(Boolean),
                      })
                    }
                  />
                </label>
                <label>
                  优惠 / 补贴说明
                  <input value={item.promo_text} onChange={e => updateItem(idx, { promo_text: e.target.value })} />
                </label>
                <label>
                  履约 / 质保与售后
                  <input value={item.service_text} onChange={e => updateItem(idx, { service_text: e.target.value })} />
                </label>
              </div>
            </div>
          ))}
        </div>

        <div className="run-bar" style={{ marginTop: 14 }}>
          <div>
            <strong>{personas.length} 位消费者同屏比价（共 {personas.length} 次独立货架选择）</strong>
            <span className="muted-inline">使用下方「目标消费者面板」（当前 {personas.length} 人） · 探索性货架初筛</span>
          </div>
          <button className="primary" type="button" disabled={busy} onClick={() => void runShelf()}>
            {busy ? '模拟比价中…' : provider.chat_model ? '运行竞品货架比价' : '配置模型并运行'}
          </button>
        </div>

        {error && <div className="error" role="alert" style={{ marginTop: 10 }}>{error}</div>}
      </section>

      {result && (
        <section className="section-block results-section">
          <div className="section-head">
            <div>
              <h2>货架比价结果 · {result.category_context}</h2>
              <p className="muted-inline">
                完成 {result.executed_personas}/{result.total_personas} 人 · 参考有效样本量 ESS {fmt(result.effective_sample_size, 1)} · 「暂不购买」观望率 <strong className="num">{Math.round(result.no_buy_share * 100)}%</strong>
              </p>
            </div>
          </div>

          {result.items.length > 0 && (
            <div className="notice" style={{ marginBottom: 12 }}>
              <strong>一句话货架结论</strong>：货架领先商品为「{result.items[0].title}」（选择份额 <span className="num">{Math.round(result.items[0].choice_share * 100)}%</span>）
              {result.self_diagnostics
                ? `；自家商品份额 ${Math.round(result.self_diagnostics.self_choice_share * 100)}%${
                    result.self_diagnostics.lost_to_competitors[0]
                      ? `，主要流失给「${result.self_diagnostics.lost_to_competitors[0].competitor_title}」（抢走 ${Math.round(result.self_diagnostics.lost_to_competitors[0].stolen_share * 100)}%）`
                      : ''
                  }`
                : ''}
              ；另有 <span className="num">{Math.round(result.no_buy_share * 100)}%</span> 顾客选择观望暂不下单。
            </div>
          )}

          <div className={result.position_bias_audit.position_bias_alert ? 'notice warn' : 'notice'}>
            <strong>顺位轮换公平性检查</strong>：
            {result.position_bias_audit.position_bias_alert
              ? '注意：模型疑似偏爱排在第一位的商品，建议换模型或加大样本复测'
              : '未发现排在首位占便宜的偏差'}
            （首位「货架1」占比{' '}
            <span className="num">
              {result.position_bias_audit.slot_1_share_among_decided == null
                ? '—'
                : `${(result.position_bias_audit.slot_1_share_among_decided * 100).toFixed(1)}%`}
            </span>
            ，均匀预期 {(result.position_bias_audit.expected_uniform_share * 100).toFixed(1)}%，检验 p=
            <span className="num">{result.position_bias_audit.binomial_two_sided_p}</span>）
          </div>

          <div className="result-grid">
            {result.items.map(it => (
              <div className={`result-card${it.is_self ? ' leading' : ''}`} key={it.id}>
                <div className="result-card-top">
                  <span>{it.is_self ? '自家商品' : it.brand || '竞品'}</span>
                  <span className="muted-inline">¥{it.price} · {it.win_count} 人首选</span>
                </div>
                <h3>{it.title}</h3>
                <div className="score-row">
                  <div className="big-number num">{Math.round(it.choice_share * 100)}% <small>选择份额</small></div>
                  <div className="score-meta">
                    <span>0–100 均分</span>
                    <strong className="num">{fmt(it.mean_score_0_100, 1)}</strong>
                  </div>
                  <div className="score-meta">
                    <span>次选备胎率</span>
                    <strong className="num">{Math.round(it.runner_up_share * 100)}%</strong>
                  </div>
                </div>
                <div className="bars">
                  <div className="bar-row">
                    <span>首选份额</span>
                    <div><i style={{ width: `${Math.max(2, it.choice_share * 100)}%` }} /></div>
                    <b className="num">{(it.choice_share * 100).toFixed(1)}%</b>
                  </div>
                </div>
                <div className="barriers-box">
                  <strong>落选主要原因</strong>
                  <p>
                    {it.top_rejection_reasons.length
                      ? it.top_rejection_reasons.map(([reason, cnt]) => `${reason}（${cnt}）`).join(' · ')
                      : '未见集中落选原因'}
                  </p>
                </div>
              </div>
            ))}
          </div>

          {result.self_diagnostics && (
            <div className="panel" style={{ marginTop: 14 }}>
              <h3>自家商品流失归因（自家份额 {Math.round(result.self_diagnostics.self_choice_share * 100)}%）</h3>
              {result.self_diagnostics.lost_to_competitors.length === 0 ? (
                <p className="muted-inline">未流失给其他竞品（其余为「暂不购买」）。</p>
              ) : (
                <div className="table-wrap">
                  <table>
                    <thead>
                      <tr><th>抢走客群的竞品</th><th>抢占份额</th><th>竞品赢出原因</th><th>自家落选被吐槽点</th><th>流失人群</th></tr>
                    </thead>
                    <tbody>
                      {result.self_diagnostics.lost_to_competitors.map(comp => (
                        <tr key={comp.competitor_id}>
                          <td>{comp.competitor_title}</td>
                          <td className="num">{(comp.stolen_share * 100).toFixed(1)}%</td>
                          <td>{comp.competitor_win_reasons.map(([r, c]) => `${r}(${c})`).join('；') || '—'}</td>
                          <td>{comp.reasons_against_self.map(([r, c]) => `${r}(${c})`).join('；') || '—'}</td>
                          <td>{comp.segments.join('、')}</td>
                        </tr>
                      ))}
                    </tbody>
                  </table>
                </div>
              )}
            </div>
          )}

          <p className="muted-inline" style={{ marginTop: 10 }}>{result.note}</p>
        </section>
      )}
    </div>
  )
}
