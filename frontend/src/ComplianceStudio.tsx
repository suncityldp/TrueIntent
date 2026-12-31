import { useEffect, useState } from 'react'
import ComplianceCheck from './ComplianceCheck'
import {
  api,
  fmt,
  type CompliancePreset,
  type ComplianceScanResult,
  type GroundTruthLedger,
  type Persona,
  type ProviderConfig,
  type VisibleStimulus,
} from './types'

type Props = {
  presets: CompliancePreset[]
  personas: Persona[]
  provider: ProviderConfig
  onOpenModelDrawer: () => void
}

const riskLevelLabel: Record<'low' | 'medium' | 'high', string> = {
  low: '低风险（可放心）',
  medium: '中风险（建议补充披露）',
  high: '高风险（易误导 / 高退单或投诉隐患）',
}

const severityLabel: Record<'low' | 'medium' | 'high', string> = {
  high: '高风险',
  medium: '中风险',
  low: '低风险',
}

export default function ComplianceStudio(props: Props) {
  const [legacy, setLegacy] = useState(false)
  return <div className="form-stack">
    <button className="subtle-button" type="button" onClick={() => setLegacy(!legacy)}>
      {legacy ? '返回 v2 独立核价' : '打开旧版 v1 模拟样例及 AI 试读'}
    </button>
    {legacy ? <><strong>旧版模拟样例 · 仅供重放，不能作为独立核价</strong><LegacyScan {...props} /></> : <ComplianceCheck />}
  </div>
}

function LegacyScan({ presets, personas, provider, onOpenModelDrawer }: Props) {
  const [activePresetId, setActivePresetId] = useState<string>(presets[0]?.id ?? 'custom')
  const [visible, setVisible] = useState<VisibleStimulus>(
    presets[0]?.visible_stimulus ?? {
      display_title: '',
      display_price_banner: '',
      display_bullets: [],
      marketing_copy: '',
    },
  )
  const [ledger, setLedger] = useState<GroundTruthLedger>(
    presets[0]?.ground_truth_ledger ?? {
      true_list_price: 3299,
      true_net_price: 2999,
      subsidy_cap_amount: 500,
      mandatory_conditions: [],
      included_services: [],
    },
  )
  const [busy, setBusy] = useState(false)
  const [error, setError] = useState('')
  const [result, setResult] = useState<ComplianceScanResult | null>(null)
  const [copiedChecklist, setCopiedChecklist] = useState(false)

  function copyChecklist(lines: string[]) {
    const text = lines.join('\n')
    if (navigator.clipboard?.writeText) {
      void navigator.clipboard.writeText(text).then(() => {
        setCopiedChecklist(true)
        window.setTimeout(() => setCopiedChecklist(false), 2000)
      })
    }
  }

  useEffect(() => {
    if (presets.length > 0 && activePresetId === 'custom' && !visible.display_title) {
      applyPreset(presets[0])
    }
  }, [presets.length])

  function applyPreset(p: CompliancePreset) {
    setActivePresetId(p.id)
    setVisible({ ...p.visible_stimulus, display_bullets: [...p.visible_stimulus.display_bullets] })
    setLedger({
      ...p.ground_truth_ledger,
      mandatory_conditions: [...p.ground_truth_ledger.mandatory_conditions],
      included_services: [...p.ground_truth_ledger.included_services],
    })
    setResult(null)
    setError('')
  }

  async function runScan(withLlm: boolean) {
    if (!visible.display_title.trim()) {
      setError('请填写可见页面商品标题。')
      return
    }
    if (withLlm && !provider.chat_model.trim()) {
      onOpenModelDrawer()
      setError('深度 AI 感知体检需要先配置聊天模型；若只需零调用规则体检，请点左侧蓝色/白色“零调用规则体检”按钮。')
      return
    }
    setBusy(true)
    setError('')
    try {
      const res = await api<ComplianceScanResult>('/api/compliance/scan', {
        method: 'POST',
        headers: { 'Content-Type': 'application/json' },
        body: JSON.stringify({
          visible_stimulus: visible,
          ground_truth_ledger: ledger,
          run_llm_audit: withLlm,
          personas: withLlm ? personas : [],
          provider: withLlm ? provider : null,
          cautious_prior: true,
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
          <span className="muted-inline">体检样例：</span>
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
            <h2>促销防误导与合规风险体检</h2>
            <p className="muted-inline">比对「消费者页面实际看到的内容」与「后台真实结算/门槛账本」，支持 0 调用毫秒级规则检查或叠加 AI 真实理解测试。</p>
          </div>
        </div>

        <div className="form-grid">
          <div className="variant-card">
            <strong>一、页面给顾客看的内容（标题、价格横幅、核心卖点、促销文案）</strong>
            <label>
              页面商品标题
              <input value={visible.display_title} onChange={e => setVisible({ ...visible, display_title: e.target.value })} />
            </label>
            <label>
              价格与促销横幅 / 券标
              <input value={visible.display_price_banner} onChange={e => setVisible({ ...visible, display_price_banner: e.target.value })} />
            </label>
            <label>
              首屏核心卖点（每行一条）
              <textarea
                rows={3}
                value={visible.display_bullets.join('\n')}
                onChange={e => setVisible({ ...visible, display_bullets: e.target.value.split('\n').map(s => s.trim()).filter(Boolean) })}
              />
            </label>
            <label>
              主促销文案
              <textarea rows={3} value={visible.marketing_copy} onChange={e => setVisible({ ...visible, marketing_copy: e.target.value })} />
            </label>
          </div>

          <div className="variant-card">
            <strong>二、后台真实底价与门槛规则（真实到手价、补贴上限、强制条件、另收费项）</strong>
            <div className="form-grid">
              <label>
                原标价 / 划线价（元）
                <input
                  type="number"
                  min={0}
                  value={ledger.true_list_price}
                  onChange={e => setLedger({ ...ledger, true_list_price: Number(e.target.value) || 0 })}
                />
              </label>
              <label>
                真实无条件/常规到手价（元）
                <input
                  type="number"
                  min={0}
                  value={ledger.true_net_price}
                  onChange={e => setLedger({ ...ledger, true_net_price: Number(e.target.value) || 0 })}
                />
              </label>
            </div>
            <label>
              补贴/立减封顶金额（元，无则留空）
              <input
                type="number"
                min={0}
                value={ledger.subsidy_cap_amount ?? ''}
                onChange={e =>
                  setLedger({
                    ...ledger,
                    subsidy_cap_amount: e.target.value.trim() === '' ? null : Number(e.target.value),
                  })
                }
              />
            </label>
            <label>
              后台强制前提条件 / 另计费项（每行一条）
              <textarea
                rows={3}
                value={ledger.mandatory_conditions.join('\n')}
                onChange={e =>
                  setLedger({ ...ledger, mandatory_conditions: e.target.value.split('\n').map(s => s.trim()).filter(Boolean) })
                }
              />
            </label>
            <label>
              已核实包含服务（每行一条）
              <textarea
                rows={2}
                value={ledger.included_services.join('\n')}
                onChange={e =>
                  setLedger({ ...ledger, included_services: e.target.value.split('\n').map(s => s.trim()).filter(Boolean) })
                }
              />
            </label>
          </div>
        </div>

        <div className="run-bar" style={{ marginTop: 14 }}>
          <div>
            <strong>无需训练数据，免大模型即可立刻体检</strong>
            <span className="muted-inline">规则体检 0 Token 瞬间出结果；叠加 AI 顾客试读会模拟 {personas.length} 位隔离画像查漏读与误算率。</span>
          </div>
          <div className="action-row">
            <button className="primary" type="button" disabled={busy} onClick={() => void runScan(false)}>
              {busy ? '扫描中…' : '立即规则体检（免大模型 · 0 成本秒出结果）'}
            </button>
            <button className="subtle-button" type="button" disabled={busy} onClick={() => void runScan(true)}>
              {busy ? '审计中…' : `叠加 AI 顾客试读复核（${personas.length} 人）`}
            </button>
          </div>
        </div>

        {error && <div className="error" role="alert" style={{ marginTop: 10 }}>{error}</div>}
      </section>

      {result && (
        <section className="section-block results-section">
          <div className="section-head">
            <div>
              <h2>
                风险评分：<span className="num">{result.overall_risk_score} / 100</span> · {riskLevelLabel[result.overall_risk_level]}
              </h2>
              <p className="muted-inline">
                门槛条件披露覆盖率 <strong className="num">{Math.round(result.rule_scan.condition_coverage_rate * 100)}%</strong> ·
                检测到页面价格 {result.rule_scan.advertised_prices_detected.length ? result.rule_scan.advertised_prices_detected.join(' / ') : '未显式标注'} 元（真实到手价 ¥{result.rule_scan.true_net_price}）
              </p>
            </div>
          </div>

          {result.rule_scan.findings.length === 0 ? (
            <div className="notice">未触发确定性误导或隐藏条件规则，当前文案披露与后台账本基本一致。</div>
          ) : (
            <div className="variant-list">
              {result.rule_scan.findings.map((f, idx) => (
                <div className={f.severity === 'high' ? 'notice danger' : f.severity === 'medium' ? 'notice warn' : 'notice'} key={`${f.code}-${idx}`}>
                  <strong>【{severityLabel[f.severity]}】{f.title}</strong>
                  <p style={{ margin: '4px 0' }}>{f.evidence}</p>
                  <p className="muted-inline">修改建议：{f.suggested_fix}</p>
                </div>
              ))}
            </div>
          )}

          {result.perception_audit && (
            <div className="notice warn" style={{ marginTop: 12 }}>
              <strong>AI 顾客隔离试读复核</strong>：
              到手价未知/算不出率 <span className="num">{result.perception_audit.price_unknown_rate == null ? '—' : `${Math.round(result.perception_audit.price_unknown_rate * 100)}%`}</span> ·
              误以为更便宜占比（乐观偏差）<span className="num">{result.perception_audit.price_optimism_bias == null ? '—' : `${Math.round(result.perception_audit.price_optimism_bias * 100)}%`}</span> ·
              限制条件漏读率 <span className="num">{result.perception_audit.condition_miss_rate == null ? '—' : `${Math.round(result.perception_audit.condition_miss_rate * 100)}%`}</span> ·
              顾客心中以为均价 ¥{fmt(result.perception_audit.mean_perceived_price, 0)}
              {result.perception_audit.high_refund_risk_warning ? ' · 触发高退单/客诉风险预警' : ''}
            </div>
          )}

          <div className="barriers-box" style={{ marginTop: 12 }}>
            <div className="row-between">
              <strong>合规披露核对清单（严格基于后台真实规则，可发给美工与运营逐条核对）</strong>
              <button
                type="button"
                className="subtle-button"
                onClick={() => copyChecklist(result.rule_scan.compliant_disclosure_checklist)}
              >
                {copiedChecklist ? '已复制清单' : '复制核对清单'}
              </button>
            </div>
            <ul style={{ margin: '8px 0 0 18px' }}>
              {result.rule_scan.compliant_disclosure_checklist.map((line, i) => (
                <li key={i}>{line}</li>
              ))}
            </ul>
          </div>

          <p className="muted-inline" style={{ marginTop: 10 }}>{result.note}</p>
        </section>
      )}
    </div>
  )
}
