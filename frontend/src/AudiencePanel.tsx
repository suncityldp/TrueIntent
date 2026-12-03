import { useState } from 'react'
import {
  api,
  fmt,
  type AudienceCalibration,
  type AudienceSampling,
  type AudienceTemplate,
  type CalibrationResult,
  type Persona,
  type PersonaGenerateResult,
  type PersonaValidation,
  type ProviderConfig,
  type SamplingResult,
} from './types'

type Props = {
  personas: Persona[]
  templates: AudienceTemplate[]
  calibration: AudienceCalibration | null
  sampling: AudienceSampling | null
  seed: number
  productPrice: number
  productTitle: string
  provider: ProviderConfig
  busy: boolean
  onUpdatePanel: (next: Persona[]) => void
  onApplyCalibration: (result: CalibrationResult) => void
  onApplySampling: (result: SamplingResult) => void
  onError: (message: string) => void
}

export default function AudiencePanel({
  personas,
  templates,
  calibration,
  sampling,
  seed,
  productPrice,
  productTitle,
  provider,
  busy,
  onUpdatePanel,
  onApplyCalibration,
  onApplySampling,
  onError,
}: Props) {
  const [expanded, setExpanded] = useState(false)
  const [subMode, setSubMode] = useState<'edit' | 'generate' | 'calibrate' | 'sample'>('edit')
  const [activeTemplateId, setActiveTemplateId] = useState<string>('quick-3')
  const [validation, setValidation] = useState<PersonaValidation | null>(null)
  const [genScenario, setGenScenario] = useState('')
  const [genCount, setGenCount] = useState(6)
  const [genUseLlm, setGenUseLlm] = useState(false)

  // Visual marginal calibration state (no hand-written JSON needed!)
  const segments = Array.from(new Set(personas.map(p => p.segment)))
  const [calSource, setCalSource] = useState('业务人群调研（用户输入）')
  const [calScope, setCalScope] = useState('目标渠道潜在购机人群')
  const [segmentShares, setSegmentShares] = useState<Record<string, number>>({})
  const [advancedJsonMode, setAdvancedJsonMode] = useState(false)
  const [calibrationJson, setCalibrationJson] = useState('')
  const [calPreview, setCalPreview] = useState<CalibrationResult | null>(null)

  const [sampleCount, setSampleCount] = useState(Math.min(6, Math.max(3, personas.length)))
  const [samplePreview, setSamplePreview] = useState<SamplingResult | null>(null)
  const [working, setWorking] = useState(false)

  const totalWeight = personas.reduce((acc, p) => acc + p.weight, 0)

  function pickTemplate(template: AudienceTemplate) {
    setActiveTemplateId(template.id)
    onUpdatePanel(template.personas.map(p => ({ ...p, attributes: p.attributes ? { ...p.attributes } : undefined })))
    setSegmentShares({})
    setCalPreview(null)
    setSamplePreview(null)
  }

  function updatePersona(index: number, patch: Partial<Persona>) {
    setActiveTemplateId('custom')
    onUpdatePanel(personas.map((item, i) => (i === index ? { ...item, ...patch } : item)))
  }

  function removePersona(index: number) {
    setActiveTemplateId('custom')
    onUpdatePanel(personas.filter((_, i) => i !== index))
  }

  function addPersona() {
    setActiveTemplateId('custom')
    const nextNum = Math.max(0, ...personas.map(p => Number(p.id.slice(1)) || 0)) + 1
    onUpdatePanel([
      ...personas,
      {
        id: `p${nextNum}`,
        segment: '新增人群',
        need: '计划换新或添置家电',
        budget: 3000,
        concern: '价格与安装服务是否透明',
        weight: 1,
        provenance: '用户设定（探索性）',
      },
    ])
  }

  function currentSharePercent(segment: string): number {
    if (segmentShares[segment] != null) return segmentShares[segment]
    const segWeight = personas.filter(p => p.segment === segment).reduce((s, p) => s + p.weight, 0)
    return totalWeight > 0 ? Math.round((segWeight / totalWeight) * 100) : Math.round(100 / Math.max(1, segments.length))
  }

  async function runCalibration() {
    setWorking(true)
    onError('')
    setCalPreview(null)
    try {
      if (advancedJsonMode) {
        const config = JSON.parse(calibrationJson) as {
          source: string
          population_scope: string
          margins: Record<string, Record<string, number>>
          attributes_by_persona?: Record<string, Record<string, string>>
        }
        const unknown = Object.keys(config.attributes_by_persona ?? {}).filter(
          id => !personas.some(p => p.id === id),
        )
        if (unknown.length) throw new Error(`属性中有面板外的消费者 ID：${unknown.join('、')}`)
        const enriched = personas.map(p => ({
          ...p,
          attributes: { ...p.attributes, ...config.attributes_by_persona?.[p.id] },
        }))
        setCalPreview(
          await api<CalibrationResult>('/api/audiences/calibrate', {
            method: 'POST',
            headers: { 'Content-Type': 'application/json' },
            body: JSON.stringify({
              personas: enriched,
              margins: config.margins,
              source: config.source,
              population_scope: config.population_scope,
            }),
          }),
        )
      } else {
        const rawSum = segments.reduce((sum, seg) => sum + Math.max(0.01, currentSharePercent(seg)), 0)
        const segmentMargins: Record<string, number> = {}
        let running = 0
        segments.forEach((seg, idx) => {
          if (idx === segments.length - 1) {
            segmentMargins[seg] = Math.max(1e-6, Number((1 - running).toFixed(6)))
          } else {
            const val = Number((Math.max(0.01, currentSharePercent(seg)) / rawSum).toFixed(6))
            segmentMargins[seg] = val
            running += val
          }
        })
        setCalPreview(
          await api<CalibrationResult>('/api/audiences/calibrate', {
            method: 'POST',
            headers: { 'Content-Type': 'application/json' },
            body: JSON.stringify({
              personas,
              margins: { segment: segmentMargins },
              source: calSource.trim() || '用户输入人群比例',
              population_scope: calScope.trim() || '目标实验人群',
            }),
          }),
        )
      }
    } catch (cause) {
      onError(String(cause))
    } finally {
      setWorking(false)
    }
  }

  async function runSampling() {
    setWorking(true)
    onError('')
    setSamplePreview(null)
    try {
      setSamplePreview(
        await api<SamplingResult>('/api/audiences/sample', {
          method: 'POST',
          headers: { 'Content-Type': 'application/json' },
          body: JSON.stringify({
            personas,
            count: sampleCount,
            seed,
            audience_calibration: calibration,
          }),
        }),
      )
    } catch (cause) {
      onError(String(cause))
    } finally {
      setWorking(false)
    }
  }

  async function runValidation() {
    setWorking(true)
    onError('')
    try {
      const report = await api<PersonaValidation>('/api/personas/validate', {
        method: 'POST',
        headers: { 'Content-Type': 'application/json' },
        body: JSON.stringify({ personas, product_price: productPrice }),
      })
      setValidation(report)
    } catch (cause) {
      onError(String(cause))
    } finally {
      setWorking(false)
    }
  }

  async function runGeneratePersonas() {
    const scenario = (genScenario.trim() || productTitle.trim())
    if (!scenario) {
      onError('请先填写行业或商品场景描述（例如：199元无谷猫粮、299元AI效率SaaS）。')
      return
    }
    setWorking(true)
    onError('')
    try {
      const res = await api<PersonaGenerateResult>('/api/personas/generate', {
        method: 'POST',
        headers: { 'Content-Type': 'application/json' },
        body: JSON.stringify({
          scenario,
          count: genCount,
          product_price: productPrice > 0 ? productPrice : null,
          use_llm: genUseLlm && Boolean(provider.chat_model.trim()),
          provider: genUseLlm && provider.chat_model.trim() ? provider : null,
        }),
      })
      setActiveTemplateId('generated')
      onUpdatePanel(res.personas)
      setValidation(res.validation)
    } catch (cause) {
      onError(String(cause))
    } finally {
      setWorking(false)
    }
  }

  return (
    <section className="section-block">
      <div className="section-head">
        <div>
          <h2>目标消费者面板</h2>
          <p className="muted-inline">
            当前 {personas.length} 位消费者（{segments.join('、')}）
            {calibration ? ` · 已按「${calibration.source}」重加权` : ''}
            {sampling ? ` · 种子 ${sampling.seed} 抽样` : ''}
          </p>
        </div>
        <div className="action-row">
          <button className="subtle-button" disabled={busy || working} onClick={() => void runValidation()}>
            {working ? '检查中…' : '画像逻辑体检'}
          </button>
          <button
            className="subtle-button"
            onClick={() => {
              setExpanded(true)
              setSubMode('generate')
            }}
          >
            一键生成行业画像
          </button>
          <button className="subtle-button" onClick={() => setExpanded(prev => !prev)}>
            {expanded ? '收起自定义' : '自定义人群与权重'}
          </button>
        </div>
      </div>

      {validation && (
        <div className={`notice${validation.status === 'healthy' ? '' : ' warn'}`}>
          <strong>
            画像体检得分 {validation.health_score}/100（
            {validation.status === 'healthy' ? '健康' : validation.status === 'needs_attention' ? '建议微调' : '存在逻辑矛盾/重复'}
            ）
          </strong>
          <span className="muted-inline" style={{ marginLeft: 8 }}>
            分群 {validation.metrics.unique_segments} 类 · 预算 ¥{validation.metrics.budget_min}–¥{validation.metrics.budget_max} ·
            Kish 有效样本 {validation.metrics.kish_effective_sample_size}
          </span>
          {validation.issues.length > 0 && (
            <ul style={{ margin: '6px 0 0 18px', padding: 0 }}>
              {validation.issues.map((issue, idx) => (
                <li key={`${issue.code}-${idx}`}>
                  {issue.message} <span className="muted-inline">建议：{issue.suggestion}</span>
                </li>
              ))}
            </ul>
          )}
        </div>
      )}

      {templates.length > 0 && (
        <div className="segmented" role="tablist" aria-label="人群预设模板">
          {templates.map(tpl => (
            <button
              key={tpl.id}
              type="button"
              role="tab"
              aria-selected={activeTemplateId === tpl.id}
              className={activeTemplateId === tpl.id ? 'active' : ''}
              onClick={() => pickTemplate(tpl)}
            >
              {tpl.name}
            </button>
          ))}
        </div>
      )}

      {!expanded ? (
        personas.length <= 6 ? (
          <div className="persona-summary-grid">
            {personas.map(p => (
              <div className="persona-summary-item" key={p.id}>
                <div className="persona-summary-top">
                  <strong>{p.segment}</strong>
                  <span className="num">预算 ¥{p.budget.toLocaleString()}</span>
                </div>
                <p>{p.need}</p>
                <span className="muted-inline">
                  权重 {totalWeight > 0 ? `${Math.round((p.weight / totalWeight) * 100)}%` : '—'} · 顾虑：{p.concern || '无'}
                </span>
              </div>
            ))}
          </div>
        ) : (
          <div className="persona-summary-grid">
            {segments.map(seg => {
              const group = personas.filter(p => p.segment === seg)
              const segWeight = group.reduce((sum, p) => sum + p.weight, 0)
              const budgets = group.map(p => p.budget)
              const minB = Math.min(...budgets)
              const maxB = Math.max(...budgets)
              const sharePct = totalWeight > 0 ? Math.round((segWeight / totalWeight) * 100) : 0
              return (
                <div className="persona-summary-item" key={seg}>
                  <div className="persona-summary-top">
                    <strong>{seg} · {group.length} 人</strong>
                    <span className="num">占比 {sharePct}%</span>
                  </div>
                  <p>预算区间 ¥{minB.toLocaleString()} – ¥{maxB.toLocaleString()}</p>
                  <span className="muted-inline">
                    代表诉求：{group[0]?.need ?? '—'}
                  </span>
                </div>
              )
            })}
          </div>
        )
      ) : (
        <div className="expanded-panel">
          <div className="subtabs">
            <button className={subMode === 'edit' ? 'active' : ''} onClick={() => setSubMode('edit')}>
              编辑画像（{personas.length}）
            </button>
            <button className={subMode === 'generate' ? 'active' : ''} onClick={() => setSubMode('generate')}>
              一键生成行业画像
            </button>
            <button className={subMode === 'calibrate' ? 'active' : ''} onClick={() => setSubMode('calibrate')}>
              人群比例校准（IPF）
            </button>
            <button className={subMode === 'sample' ? 'active' : ''} onClick={() => setSubMode('sample')}>
              加权随机抽样
            </button>
          </div>

          {subMode === 'generate' && (
            <div className="form-stack">
              <p className="muted-inline">
                输入任意行业/商品场景（支持宠物猫粮、美妆、SaaS 软件、小红书/公众号内容、招聘简历或通用电商），自动生成互不雷同且通过逻辑体检的分层画像面板。
              </p>
              <div className="grid two">
                <label>
                  目标商品或业务场景
                  <input
                    value={genScenario}
                    onChange={e => setGenScenario(e.target.value)}
                    placeholder={`留空默认使用当前商品：${productTitle}`}
                  />
                </label>
                <label>
                  生成人数（3–48）
                  <input
                    type="number"
                    min="3"
                    max="48"
                    value={genCount}
                    onChange={e => setGenCount(Math.max(3, Math.min(48, Number(e.target.value) || 6)))}
                  />
                </label>
              </div>
              <label style={{ display: 'flex', alignItems: 'center', gap: 8, cursor: 'pointer' }}>
                <input
                  type="checkbox"
                  checked={genUseLlm}
                  onChange={e => setGenUseLlm(e.target.checked)}
                />
                <span>
                  使用当前聊天模型深度定制（不勾选则秒级使用离线行业分层模板，零 API 消耗）
                </span>
              </label>
              <div>
                <button className="primary" disabled={busy || working} onClick={() => void runGeneratePersonas()}>
                  {working ? '生成并体检中…' : '立即生成分层画像'}
                </button>
              </div>
            </div>
          )}

          {subMode === 'edit' && (
            <>
              <div
                className="persona-edit-list"
                style={personas.length > 8 ? { maxHeight: '420px', overflowY: 'auto', paddingRight: '4px' } : undefined}
              >
                {personas.map((persona, i) => (
                  <div className="persona-edit-row" key={persona.id}>
                    <div className="persona-edit-head">
                      <strong>{persona.id}</strong>
                      <input
                        aria-label="人群名称"
                        value={persona.segment}
                        onChange={e => updatePersona(i, { segment: e.target.value })}
                      />
                      <button
                        className="text-button"
                        disabled={personas.length <= 1}
                        onClick={() => removePersona(i)}
                      >
                        移除
                      </button>
                    </div>
                    <div className="grid four">
                      <label>
                        购买需求
                        <input value={persona.need} onChange={e => updatePersona(i, { need: e.target.value })} />
                      </label>
                      <label>
                        主要顾虑
                        <input value={persona.concern} onChange={e => updatePersona(i, { concern: e.target.value })} />
                      </label>
                      <label>
                        预算（元）
                        <input
                          type="number"
                          min="0"
                          value={persona.budget}
                          onChange={e => updatePersona(i, { budget: Number(e.target.value) })}
                        />
                      </label>
                      <label>
                        权重
                        <input
                          type="number"
                          min="0"
                          step="any"
                          value={persona.weight}
                          onChange={e => updatePersona(i, { weight: Number(e.target.value) })}
                        />
                      </label>
                    </div>
                  </div>
                ))}
              </div>
              <button className="subtle-button" disabled={personas.length >= 100} onClick={addPersona}>
                + 添加消费者（上限 100）
              </button>
            </>
          )}

          {subMode === 'calibrate' && (
            <div className="form-stack">
              <div className="row-between">
                <p className="muted-inline">直接调整各人群目标占比，系统自动按 IPF 迭代重算权重并归一化。</p>
                <button className="text-button" onClick={() => setAdvancedJsonMode(prev => !prev)}>
                  {advancedJsonMode ? '切回可视化滑块' : '切换多维 JSON 边际'}
                </button>
              </div>
              {!advancedJsonMode ? (
                <>
                  <div className="grid two">
                    <label>
                      比例来源说明
                      <input value={calSource} onChange={e => setCalSource(e.target.value)} />
                    </label>
                    <label>
                      适用人群范围
                      <input value={calScope} onChange={e => setCalScope(e.target.value)} />
                    </label>
                  </div>
                  <div className="slider-list">
                    {segments.map(seg => (
                      <div className="slider-row" key={seg}>
                        <span>{seg}</span>
                        <input
                          type="range"
                          min="1"
                          max="100"
                          value={currentSharePercent(seg)}
                          onChange={e => {
                            setSegmentShares(prev => ({ ...prev, [seg]: Number(e.target.value) }))
                            setCalPreview(null)
                          }}
                        />
                        <strong className="num">{currentSharePercent(seg)}%</strong>
                      </div>
                    ))}
                  </div>
                </>
              ) : (
                <label>
                  多维边际配置 JSON
                  <textarea
                    rows={7}
                    value={calibrationJson}
                    onChange={e => {
                      setCalibrationJson(e.target.value)
                      setCalPreview(null)
                    }}
                    placeholder='{"source":"调研版本","population_scope":"目标渠道","margins":{"segment":{"刚需换新":0.4,"价格敏感":0.4,"品质升级":0.2}}}'
                  />
                </label>
              )}
              <div>
                <button className="subtle-button" disabled={busy || working} onClick={() => void runCalibration()}>
                  {working ? '计算中…' : '预览校准权重'}
                </button>
              </div>
              {calPreview && (
                <div className="preview-box">
                  <p>
                    最大边际误差 <strong className="num">{fmt(calPreview.metadata.max_abs_margin_error, 6)}</strong> ·
                    有效样本量 <strong className="num">{fmt(calPreview.metadata.effective_sample_size, 2)}/{calPreview.personas.length}</strong>
                  </p>
                  <button
                    className="primary"
                    onClick={() => {
                      onApplyCalibration(calPreview)
                      setCalPreview(null)
                      setExpanded(false)
                    }}
                  >
                    应用校准权重到实验
                  </button>
                </div>
              )}
            </div>
          )}

          {subMode === 'sample' && (
            <div className="form-stack">
              <div className="grid two">
                <label>
                  抽样人数（1–100）
                  <input
                    type="number"
                    min="1"
                    max="100"
                    value={sampleCount}
                    onChange={e => {
                      setSampleCount(Number(e.target.value))
                      setSamplePreview(null)
                    }}
                  />
                </label>
                <div className="info-cell">
                  <span>当前随机种子</span>
                  <strong className="num">{seed}</strong>
                </div>
              </div>
              <div>
                <button
                  className="subtle-button"
                  disabled={busy || working || sampleCount < 1 || sampleCount > 100}
                  onClick={() => void runSampling()}
                >
                  {working ? '抽样中…' : '预览抽样面板'}
                </button>
              </div>
              {samplePreview && (
                <div className="preview-box">
                  <p>已按权重有放回抽出 {samplePreview.personas.length} 人（来源面板哈希 {samplePreview.metadata.source_panel_sha256.slice(0, 12)}）。</p>
                  <button
                    className="primary"
                    onClick={() => {
                      onApplySampling(samplePreview)
                      setSamplePreview(null)
                      setExpanded(false)
                    }}
                  >
                    应用抽样面板到实验
                  </button>
                </div>
              )}
            </div>
          )}
        </div>
      )}
    </section>
  )
}
