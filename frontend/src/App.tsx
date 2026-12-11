import { useEffect, useState } from 'react'
import AudiencePanel from './AudiencePanel'
import BenchmarkHub from './BenchmarkHub'
import ComplianceStudio from './ComplianceStudio'
import ConceptPricingStudio from './ConceptPricingStudio'
import DataModelsHub from './DataModelsHub'
import JourneyStudio from './JourneyStudio'
import MobileCapturePage from './MobileCapturePage'
import ModelDrawer from './ModelDrawer'
import QuickToolsModal from './QuickToolsModal'
import ResultsView from './ResultsView'
import ShelfStudio from './ShelfStudio'
import {
  api,
  runStatusLabel,
  type AnchorPack,
  type AnchorVersion,
  type AudienceCalibration,
  type AudienceSampling,
  type AudienceTemplate,
  type BusinessContext,
  type BusinessImport,
  type CalibrationResult,
  type CompliancePreset,
  type ConceptPricingPreset,
  type ExperimentPreset,
  type ExperimentResult,
  type GenerationResult,
  type JourneyPreset,
  type Outcome,
  type PastExperiment,
  type Persona,
  type Product,
  type ProviderConfig,
  type RunState,
  type RunSummary,
  type SamplingResult,
  type ShelfPreset,
  type Variant,
} from './types'

const STORAGE_KEY_PROVIDER = 'trueintent-provider-v2'
const LEGACY_STORAGE_KEY_PROVIDER = 'marketbench-provider-v2'

const defaultProduct: Product = {
  title: '家用新一级能效变频空调',
  brand: '',
  description: '1.5 匹一级能效，适用于卧室。以下资料为示例，请按真实商品修改。',
  final_price: 2999,
  benefits: '免费送装及旧机拆卸；补贴资格以商品页面实际规则为准',
}

const defaultVariants: Variant[] = [
  { id: 'A', name: '突出到手价', copy: '补贴后到手价 2999 元，具体国补资格以商品页面实际规则为准。' },
  { id: 'B', name: '突出送装服务', copy: '购买享免费送装及旧机拆卸服务，最终到手价 2999 元，补贴资格以页面规则为准。' },
]

const defaultPersonas: Persona[] = [
  { id: 'p1', segment: '刚需换新', need: '旧空调故障，近期必须更换', budget: 3500, concern: '安装和拆旧是否省心', weight: 1, provenance: '预设模板（探索性）' },
  { id: 'p2', segment: '价格敏感', need: '夏季前准备添置空调', budget: 2500, concern: '最终到手价和补贴资格', weight: 1, provenance: '预设模板（探索性）' },
  { id: 'p3', segment: '品质升级', need: '希望换一台更省电的空调', budget: 5000, concern: '能效与售后保障', weight: 1, provenance: '预设模板（探索性）' },
]

const defaultProvider: ProviderConfig = {
  base_url: 'http://127.0.0.1:1234/v1',
  chat_model: '',
  embedding_model: '',
  api_key: '',
  embedding_base_url: '',
  embedding_api_key: '',
  embedding_prefix: '',
  temperature: 0.7,
  max_concurrency: 1,
  request_timeout_seconds: 120,
  call_budget: null,
  use_cache: true,
  scoring_mode: 'auto',
  enable_vision: false,
  committee_chat_models: [],
  committee_endpoints: [],
}

function loadSavedProvider(): ProviderConfig {
  try {
    const raw = localStorage.getItem(STORAGE_KEY_PROVIDER) || localStorage.getItem(LEGACY_STORAGE_KEY_PROVIDER)
    if (!raw) return defaultProvider
    const parsed = JSON.parse(raw) as Partial<ProviderConfig>
    const endpoints = (parsed.committee_endpoints ?? []).map(ep => ({ ...ep, api_key: '' }))
    return { ...defaultProvider, ...parsed, api_key: '', embedding_api_key: '', committee_endpoints: endpoints }
  } catch {
    return defaultProvider
  }
}

function nextVariantId(variants: Variant[]) {
  const used = new Set(variants.map(item => item.id))
  const letters = ['A', 'B', 'C', 'D', 'E', 'F', 'G', 'H']
  for (const ch of letters) {
    if (!used.has(ch)) return ch
  }
  let n = 1
  while (used.has(`V${n}`)) n++
  return `V${n}`
}

export default function App() {
  if (typeof window !== 'undefined' && window.location.pathname === '/mobile-capture') {
    return <MobileCapturePage />
  }
  return <WorkbenchApp />
}

function WorkbenchApp() {
  const [workspace, setWorkspace] = useState<'studio' | 'history' | 'data' | 'research'>('studio')
  const [studioScenario, setStudioScenario] = useState<'ab' | 'shelf' | 'compliance' | 'concept' | 'journey'>('ab')
  const [modelDrawerOpen, setModelDrawerOpen] = useState(false)
  const [activeTool, setActiveTool] = useState<'image' | 'pricing' | null>(null)

  const [presets, setPresets] = useState<ExperimentPreset[]>([])
  const [shelfPresets, setShelfPresets] = useState<ShelfPreset[]>([])
  const [compliancePresets, setCompliancePresets] = useState<CompliancePreset[]>([])
  const [conceptPricingPresets, setConceptPricingPresets] = useState<ConceptPricingPreset[]>([])
  const [journeyPresets, setJourneyPresets] = useState<JourneyPreset[]>([])
  const [audienceTemplates, setAudienceTemplates] = useState<AudienceTemplate[]>([])
  const [anchorPacks, setAnchorPacks] = useState<AnchorPack[]>([])
  const [activePresetId, setActivePresetId] = useState<string>('ac-subsidy-vs-service')

  const [product, setProduct] = useState<Product>(defaultProduct)
  const [showProductDetails, setShowProductDetails] = useState(false)
  const [businessContext, setBusinessContext] = useState<BusinessContext>({
    campaign_id: '', experiment_id: '', sku_id: '', material_version: '', audience_id: '',
  })

  const [variants, setVariants] = useState<Variant[]>(defaultVariants)
  const [drafts, setDrafts] = useState<{ productSnapshot: string; result: GenerationResult } | null>(null)
  const [personas, setPersonas] = useState<Persona[]>(defaultPersonas)
  const [audienceCalibration, setAudienceCalibration] = useState<AudienceCalibration | null>(null)
  const [audienceSampling, setAudienceSampling] = useState<AudienceSampling | null>(null)

  const [provider, setProvider] = useState<ProviderConfig>(loadSavedProvider)
  const [seed, setSeed] = useState(42)
  const [anchorVersion, setAnchorVersion] = useState<AnchorVersion>('zh-v0.1')
  const [ssrTemperature, setSsrTemperature] = useState(1.0)
  const [evaluationProtocol, setEvaluationProtocol] = useState<'counterbalanced_pairwise' | 'monadic'>('counterbalanced_pairwise')

  const [activeRun, setActiveRun] = useState<RunState | null>(null)
  const [result, setResult] = useState<ExperimentResult | null>(null)
  const [outcome, setOutcome] = useState<Outcome>({
    variant_id: 'A', data_source: '', measurement_start: '', measurement_end: '',
    attribution_window: '7 天', exposure_count: 0, click_count: 0,
    unique_visitors: 0, paid_users: 0, assigned_users: null, assignment_unit: null,
  })

  const [past, setPast] = useState<PastExperiment[]>([])
  const [runHistory, setRunHistory] = useState<RunSummary[]>([])
  const [businessImports, setBusinessImports] = useState<BusinessImport[]>([])

  const [busy, setBusy] = useState(false)
  const [error, setError] = useState('')

  // Persist non-secret provider config locally so users don't re-type URLs & model IDs
  function updateProvider(next: ProviderConfig) {
    setProvider(next)
    try {
      const { api_key: _a, embedding_api_key: _b, committee_endpoints, ...safe } = next
      const safeEndpoints = (committee_endpoints ?? []).map(ep => ({ ...ep, api_key: '' }))
      localStorage.setItem(STORAGE_KEY_PROVIDER, JSON.stringify({ ...safe, committee_endpoints: safeEndpoints }))
    } catch {
      // ignore storage quota errors
    }
  }

  function showRun(run: RunState) {
    setActiveRun(run)
    setResult(null)
    setProduct(run.input.product)
    setVariants(run.input.variants)
    setPersonas(run.input.personas)
    setSeed(run.input.seed)
    setAnchorVersion(run.input.anchor_version ?? 'zh-v0.1')
    setSsrTemperature(run.input.ssr_temperature ?? 1.0)
    setEvaluationProtocol(run.input.evaluation_protocol ?? 'monadic')
    setAudienceCalibration(run.input.audience_calibration)
    setAudienceSampling(run.input.audience_sampling ?? null)
    setProvider(current => ({ ...current, ...run.input.provider, api_key: current.api_key, embedding_api_key: current.embedding_api_key }))
  }

  useEffect(() => {
    api<{
      experiments: ExperimentPreset[]
      audiences: AudienceTemplate[]
      anchor_packs?: AnchorPack[]
      shelf_presets?: ShelfPreset[]
      compliance_presets?: CompliancePreset[]
      concept_pricing_presets?: ConceptPricingPreset[]
      journey_presets?: JourneyPreset[]
    }>('/api/presets')
      .then(data => {
        setPresets(data.experiments)
        setAudienceTemplates(data.audiences)
        if (data.anchor_packs) setAnchorPacks(data.anchor_packs)
        if (data.shelf_presets) setShelfPresets(data.shelf_presets)
        if (data.compliance_presets) setCompliancePresets(data.compliance_presets)
        if (data.concept_pricing_presets) setConceptPricingPresets(data.concept_pricing_presets)
        if (data.journey_presets) setJourneyPresets(data.journey_presets)
      })
      .catch(() => {})
    api<PastExperiment[]>('/api/experiments').then(setPast).catch(() => {})
    api<BusinessImport[]>('/api/business-data/imports').then(setBusinessImports).catch(() => {})

    const savedRun = localStorage.getItem('trueintent-active-run')
    if (savedRun) {
      fetch(`/api/runs/${savedRun}`)
        .then(async response => {
          if (response.status === 404) {
            localStorage.removeItem('trueintent-active-run')
            return null
          }
          if (!response.ok) throw new Error(`恢复运行任务失败：HTTP ${response.status}`)
          return response.json() as Promise<RunState>
        })
        .then(async run => {
          if (!run) return
          if (run.status === 'completed') {
            const finished = await api<ExperimentResult>(`/api/runs/${run.id}/results`)
            setResult(finished)
            setPast(await api<PastExperiment[]>('/api/experiments'))
            localStorage.removeItem('trueintent-active-run')
          } else {
            showRun(run)
          }
        })
        .catch(cause => setError(String(cause)))
    }
  }, [])

  useEffect(() => {
    if (!activeRun || !['queued', 'running'].includes(activeRun.status)) return
    const timer = window.setInterval(async () => {
      try {
        const current = await api<RunState>(`/api/runs/${activeRun.id}`)
        setActiveRun(current)
        if (current.status === 'completed') {
          const finished = await api<ExperimentResult>(`/api/runs/${current.id}/results`)
          setResult(finished)
          setOutcome(prev => ({ ...prev, variant_id: finished.input.variants[0].id }))
          setPast(await api<PastExperiment[]>('/api/experiments'))
          localStorage.removeItem('trueintent-active-run')
          setActiveRun(null)
          document.getElementById('results')?.scrollIntoView({ behavior: 'smooth' })
        }
      } catch (cause) {
        setError(String(cause))
      }
    }, 1000)
    return () => window.clearInterval(timer)
  }, [activeRun?.id, activeRun?.status])

  useEffect(() => {
    if (workspace === 'history') {
      api<RunSummary[]>('/api/runs').then(setRunHistory).catch(cause => setError(String(cause)))
      api<PastExperiment[]>('/api/experiments').then(setPast).catch(() => {})
    }
  }, [workspace])

  function applyPreset(preset: ExperimentPreset) {
    setActivePresetId(preset.id)
    setProduct({ ...preset.product })
    setVariants(preset.variants.map(v => ({ ...v, offer: v.offer ? { ...v.offer } : null })))
    setDrafts(null)
  }

  function updateVariant(index: number, patch: Partial<Variant>) {
    setActivePresetId('custom')
    setVariants(variants.map((item, i) => (i === index ? { ...item, ...patch } : item)))
  }

  function editPanel(next: Persona[]) {
    setPersonas(
      audienceCalibration || audienceSampling
        ? next.map(p => ({ ...p, provenance: '用户调整（探索性）' }))
        : next,
    )
    setAudienceCalibration(null)
    setAudienceSampling(null)
  }

  async function generateDrafts(focusBarriers: string[] = []) {
    if (!provider.chat_model) {
      setModelDrawerOpen(true)
      setError('请先在模型设置中填写或自动检测聊天模型。')
      return
    }
    setBusy(true)
    setError('')
    setDrafts(null)
    try {
      const count = Math.min(2, 8 - variants.length)
      if (count < 1) throw new Error('当前方案已达上限 8 套，请先移除部分方案再生成草稿。')
      const generated = await api<GenerationResult>('/api/variants/generate', {
        method: 'POST',
        headers: { 'Content-Type': 'application/json' },
        body: JSON.stringify({
          product,
          existing_variants: variants,
          count,
          focus_barriers: focusBarriers,
          base_url: provider.base_url,
          chat_model: provider.chat_model,
          api_key: provider.api_key,
          temperature: provider.temperature,
        }),
      })
      setDrafts({ productSnapshot: JSON.stringify(product), result: generated })
    } catch (cause) {
      setError(String(cause))
    } finally {
      setBusy(false)
    }
  }

  function useDraft(index: number) {
    if (!drafts || variants.length >= 8) return
    setVariants([...variants, { id: nextVariantId(variants), ...drafts.result.variants[index], provenance: 'AI 草稿（已选用）' }])
    setDrafts({
      ...drafts,
      result: {
        ...drafts.result,
        variants: drafts.result.variants.filter((_, i) => i !== index),
        fact_checks: drafts.result.fact_checks?.filter((_, i) => i !== index),
      },
    })
  }

  async function uploadVariantPoster(index: number, file: File) {
    setBusy(true)
    setError('')
    try {
      const form = new FormData()
      form.append('file', file)
      const response = await fetch('/api/materials/upload', { method: 'POST', body: form })
      if (!response.ok) {
        const body = await response.json().catch(() => ({ detail: `HTTP ${response.status}` }))
        throw new Error(body.detail)
      }
      const saved = (await response.json()) as { id: string }
      updateVariant(index, { image_material_id: saved.id })
      if (!provider.enable_vision) {
        updateProvider({ ...provider, enable_vision: true })
      }
    } catch (cause) {
      setError(String(cause))
    } finally {
      setBusy(false)
    }
  }

  async function execute() {
    if (!provider.chat_model) {
      setModelDrawerOpen(true)
      setError('运行前请先配置聊天模型（向量模型可留空，留空将自动启用免向量 Direct Likert 模式）。')
      return
    }
    if (provider.scoring_mode === 'ssr' && !provider.embedding_model) {
      setModelDrawerOpen(true)
      setError('当前已强制指定中文 SSR 模式，请填写语义向量模型，或改回「自动 / Direct Likert」模式。')
      return
    }
    setBusy(true)
    setError('')
    try {
      const hasBizCtx = Object.values(businessContext).some(v => v.trim() !== '')
      const started = await api<RunState>('/api/runs', {
        method: 'POST',
        headers: { 'Content-Type': 'application/json' },
        body: JSON.stringify({
          product,
          variants,
          personas,
          provider,
          seed,
          anchor_version: anchorVersion,
          ssr_temperature: ssrTemperature,
          evaluation_protocol: effectiveProtocol,
          audience_calibration: audienceCalibration,
          audience_sampling: audienceSampling,
          business_context: hasBizCtx ? businessContext : null,
        }),
      })
      localStorage.setItem('trueintent-active-run', started.id)
      setActiveRun(started)
      setResult(null)
    } catch (cause) {
      setError(String(cause))
    } finally {
      setBusy(false)
    }
  }

  async function cancelRun() {
    if (!activeRun) return
    setBusy(true)
    setError('')
    try {
      setActiveRun(await api<RunState>(`/api/runs/${activeRun.id}/cancel`, { method: 'POST' }))
      localStorage.removeItem('trueintent-active-run')
    } catch (cause) {
      setError(String(cause))
    } finally {
      setBusy(false)
    }
  }

  async function resumeRun() {
    if (!activeRun) return
    setBusy(true)
    setError('')
    try {
      const resumed = await api<RunState>(`/api/runs/${activeRun.id}/resume`, {
        method: 'POST',
        headers: { 'Content-Type': 'application/json' },
        body: JSON.stringify({
          ...activeRun.input.provider,
          api_key: provider.api_key,
          embedding_api_key: provider.embedding_api_key,
        }),
      })
      localStorage.setItem('trueintent-active-run', resumed.id)
      setActiveRun(resumed)
    } catch (cause) {
      setError(String(cause))
    } finally {
      setBusy(false)
    }
  }

  async function openRun(id: string) {
    setBusy(true)
    setError('')
    try {
      const run = await api<RunState>(`/api/runs/${id}`)
      if (run.status === 'completed') {
        await loadExperiment(id)
        return
      }
      showRun(run)
      localStorage.setItem('trueintent-active-run', id)
      setWorkspace('studio')
    } catch (cause) {
      setError(String(cause))
    } finally {
      setBusy(false)
    }
  }

  async function loadExperiment(id: string, replay = false) {
    setBusy(true)
    setError('')
    try {
      const loaded = await api<ExperimentResult>(
        `/api/experiments/${id}${replay ? '/replay' : ''}`,
        replay ? { method: 'POST' } : undefined,
      )
      setResult(loaded)
      setOutcome(prev => ({ ...prev, variant_id: loaded.input.variants[0].id }))
      setWorkspace('studio')
    } catch (cause) {
      setError(String(cause))
    } finally {
      setBusy(false)
    }
  }

  async function retryFailed() {
    if (!result) return
    setBusy(true)
    setError('')
    try {
      const updated = await api<ExperimentResult>(`/api/experiments/${result.id}/retry-failed`, {
        method: 'POST',
        headers: { 'Content-Type': 'application/json' },
        body: JSON.stringify({
          ...result.input.provider,
          api_key: provider.api_key,
          embedding_api_key: provider.embedding_api_key,
        }),
      })
      setResult(updated)
      setPast(await api<PastExperiment[]>('/api/experiments'))
    } catch (cause) {
      setError(String(cause))
    } finally {
      setBusy(false)
    }
  }

  async function saveOutcome() {
    if (!result) return
    setBusy(true)
    setError('')
    try {
      const saved = await api<Outcome>(`/api/experiments/${result.id}/outcomes`, {
        method: 'POST',
        headers: { 'Content-Type': 'application/json' },
        body: JSON.stringify(outcome),
      })
      setResult({
        ...result,
        outcomes: [...result.outcomes.filter(item => item.variant_id !== saved.variant_id), saved].sort((a, b) =>
          a.variant_id.localeCompare(b.variant_id),
        ),
      })
    } catch (cause) {
      setError(String(cause))
    } finally {
      setBusy(false)
    }
  }

  async function lockPrediction() {
    if (!result) return
    setBusy(true)
    setError('')
    try {
      const locked = await api<ExperimentResult['prediction_lock']>(`/api/experiments/${result.id}/lock`, { method: 'POST' })
      setResult({ ...result, prediction_lock: locked })
    } catch (cause) {
      setError(String(cause))
    } finally {
      setBusy(false)
    }
  }

  async function downloadSsrFeatures(file: File) {
    if (!result) return
    setBusy(true)
    setError('')
    try {
      const form = new FormData()
      form.append('file', file)
      const response = await fetch(`/api/experiments/${result.id}/ssr-features`, { method: 'POST', body: form })
      if (!response.ok) {
        const body = await response.json()
        throw new Error(body.detail)
      }
      const url = URL.createObjectURL(await response.blob())
      const link = document.createElement('a')
      link.href = url
      link.download = `ssr-features-${result.id}.csv`
      link.click()
      window.setTimeout(() => URL.revokeObjectURL(url), 1000)
    } catch (cause) {
      setError(String(cause))
    } finally {
      setBusy(false)
    }
  }

  const modelConfigured = Boolean(
    provider.chat_model && (provider.scoring_mode !== 'ssr' || provider.embedding_model),
  )
  const effectiveProtocol = variants.length === 2 ? evaluationProtocol : 'monadic'
  const extraCommitteeCount =
    (provider.committee_chat_models ?? []).filter(m => m.trim() && m.trim() !== provider.chat_model.trim()).length +
    (provider.committee_endpoints ?? []).filter(ep => ep.base_url.trim() && ep.chat_model.trim()).length
  const plannedCalls =
    effectiveProtocol === 'counterbalanced_pairwise'
      ? (personas.length <= 12 ? personas.length * 2 : personas.length) * (1 + extraCommitteeCount)
      : personas.length * variants.length * (1 + extraCommitteeCount)

  return (
    <div className="app-shell">
      <header className="topbar">
        <div className="topbar-inner">
          <div className="brand-title">
            <span className="brand-mark" aria-hidden="true">T</span>
            <strong>TrueIntent · 真意</strong>
          </div>

          <nav className="top-nav" aria-label="主工作区">
            <button className={workspace === 'studio' ? 'active' : ''} onClick={() => setWorkspace('studio')}>
              营销体检台
            </button>
            <button className={workspace === 'history' ? 'active' : ''} onClick={() => setWorkspace('history')}>
              历史记录
            </button>
            <button className={workspace === 'data' ? 'active' : ''} onClick={() => setWorkspace('data')}>
              真实数据校准
            </button>
            <button className={workspace === 'research' ? 'active' : ''} onClick={() => setWorkspace('research')}>
              实证与原理
            </button>
          </nav>

          <button
            className={`model-trigger${modelConfigured ? ' ready' : ' needs-setup'}`}
            onClick={() => setModelDrawerOpen(true)}
          >
            {modelConfigured ? `模型：${provider.chat_model}` : '配置模型连接'}
          </button>
        </div>
      </header>

      <main className="workspace">
        <div className="page-head">
          <div>
            <h1>
              {workspace === 'studio'
                ? studioScenario === 'ab'
                  ? '两版文案或海报上线前，先让模拟顾客盲测挑刺'
                  : studioScenario === 'shelf'
                    ? '把自家商品放进竞品货架，看清会被谁抢走顾客'
                    : studioScenario === 'compliance'
                      ? '促销海报上线前防误导自查，免模型秒排客诉隐患'
                      : studioScenario === 'journey'
                        ? '手机扫码传 App 录屏或长图，找出多步下单到底死在哪一屏'
                        : '新品上线前测卖点、找涨价断崖与心理可接受价带'
                : workspace === 'history'
                  ? '历史实验与断点恢复'
                  : workspace === 'data'
                    ? '导入真实历史成交数据，校准 AI 模拟门槛与净转化'
                    : '公开数据集实证与模型防坑原理'}
            </h1>
            <p className="muted-inline">
              {workspace === 'studio'
                ? studioScenario === 'ab'
                  ? '自动打乱顺序防偏心，快速找出让顾客犹豫的顾虑点（探索性排雷，不等同真实成交率）。'
                  : studioScenario === 'shelf'
                    ? '2–6 款同屏比价并允许选「暂不购买」，定位自家掉队原因与竞品卖点差距。'
                    : studioScenario === 'compliance'
                      ? '核对页面宣传与后台真实门槛，零成本查出低标到手价、隐藏条件与绝对化用语。'
                      : studioScenario === 'journey'
                        ? '严格按步揭示页面，绝不剧透后续结算价；精准定位 SKU 跳价落差、领券卡壳与流失节点。'
                        : '用低成本问卷式模拟先筛掉明显不受欢迎的方向或过贵定价，再做真实投放。'
                : workspace === 'history'
                  ? '恢复中断的长任务，或零调用重放已保存的实验向量与结果。'
                  : workspace === 'data'
                    ? '按实验、商品或时间分组留出训练，冻结事前预测并用真实结果独立复算。'
                    : '以独立留出公开数据集与控制实验检验画像、SSR 测量和模型增量边界。'}
            </p>
          </div>
          {workspace === 'studio' && (
            <div className="action-row">
              <button className="subtle-button" onClick={() => setActiveTool('image')}>从商品图识别</button>
              <button className="subtle-button" onClick={() => setActiveTool('pricing')}>优惠到手价试算</button>
            </div>
          )}
        </div>

        {error && <div className="error" role="alert">{error}</div>}

        {workspace === 'studio' && (
          <div className="form-stack">
            <div className="scenario-tabs" role="tablist" aria-label="营销体检实战场景">
              <button type="button" role="tab" aria-selected={studioScenario === 'ab'} className={`scenario-tab${studioScenario === 'ab' ? ' active' : ''}`} onClick={() => setStudioScenario('ab')}>
                <strong>两两文案 / 海报筛稿</strong>
                <span>盲测 PK，挑出犹豫顾虑</span>
              </button>
              <button type="button" role="tab" aria-selected={studioScenario === 'shelf'} className={`scenario-tab${studioScenario === 'shelf' ? ' active' : ''}`} onClick={() => setStudioScenario('shelf')}>
                <strong>竞品货架比价</strong>
                <span>2–6 款同屏挑一，查流失归因</span>
              </button>
              <button type="button" role="tab" aria-selected={studioScenario === 'compliance'} className={`scenario-tab${studioScenario === 'compliance' ? ' active' : ''}`} onClick={() => setStudioScenario('compliance')}>
                <strong>促销防误导体检</strong>
                <span>免模型秒查 5 大客诉坑</span>
              </button>
              <button type="button" role="tab" aria-selected={studioScenario === 'concept'} className={`scenario-tab${studioScenario === 'concept' ? ' active' : ''}`} onClick={() => setStudioScenario('concept')}>
                <strong>新品测款与定价</strong>
                <span>测价格断崖、心理价带与概念</span>
              </button>
              <button type="button" role="tab" aria-selected={studioScenario === 'journey'} className={`scenario-tab${studioScenario === 'journey' ? ' active' : ''}`} onClick={() => setStudioScenario('journey')}>
                <strong>App 购买链路排雷</strong>
                <span>扫码录屏/长图，查多步流失</span>
              </button>
            </div>

            {!modelConfigured && studioScenario !== 'compliance' && (
              <div className="setup-hint">
                <span>尚未连接大模型：你可以先切到「促销防误导体检」免模型立即体验，或点击右侧快速配置本机/云端接口。</span>
                <div className="action-row">
                  <button type="button" className="subtle-button" onClick={() => setStudioScenario('compliance')}>
                    立即体验免模型体检
                  </button>
                  <button type="button" className="primary" onClick={() => setModelDrawerOpen(true)}>
                    配置模型连接
                  </button>
                </div>
              </div>
            )}

            {studioScenario === 'shelf' && (
              <>
                <ShelfStudio
                  presets={shelfPresets}
                  personas={personas}
                  provider={provider}
                  onOpenModelDrawer={() => setModelDrawerOpen(true)}
                />
                <AudiencePanel
                  personas={personas}
                  templates={audienceTemplates}
                  calibration={audienceCalibration}
                  sampling={audienceSampling}
                  seed={seed}
                  productPrice={product.final_price}
                  productTitle={product.title}
                  provider={provider}
                  busy={busy}
                  onUpdatePanel={editPanel}
                  onApplyCalibration={(res: CalibrationResult) => {
                    setPersonas(res.personas)
                    setAudienceCalibration(res.metadata)
                    setAudienceSampling(null)
                  }}
                  onApplySampling={(res: SamplingResult) => {
                    setPersonas(res.personas)
                    setAudienceSampling(res.metadata)
                    setAudienceCalibration(null)
                  }}
                  onError={setError}
                />
              </>
            )}

            {studioScenario === 'compliance' && (
              <>
                <ComplianceStudio
                  presets={compliancePresets}
                  personas={personas}
                  provider={provider}
                  onOpenModelDrawer={() => setModelDrawerOpen(true)}
                />
                <AudiencePanel
                  personas={personas}
                  templates={audienceTemplates}
                  calibration={audienceCalibration}
                  sampling={audienceSampling}
                  seed={seed}
                  productPrice={product.final_price}
                  productTitle={product.title}
                  provider={provider}
                  busy={busy}
                  onUpdatePanel={editPanel}
                  onApplyCalibration={(res: CalibrationResult) => {
                    setPersonas(res.personas)
                    setAudienceCalibration(res.metadata)
                    setAudienceSampling(null)
                  }}
                  onApplySampling={(res: SamplingResult) => {
                    setPersonas(res.personas)
                    setAudienceSampling(res.metadata)
                    setAudienceCalibration(null)
                  }}
                  onError={setError}
                />
              </>
            )}

            {studioScenario === 'concept' && (
              <>
                <ConceptPricingStudio
                  presets={conceptPricingPresets}
                  personas={personas}
                  provider={provider}
                  onOpenModelDrawer={() => setModelDrawerOpen(true)}
                />
                <AudiencePanel
                  personas={personas}
                  templates={audienceTemplates}
                  calibration={audienceCalibration}
                  sampling={audienceSampling}
                  seed={seed}
                  productPrice={product.final_price}
                  productTitle={product.title}
                  provider={provider}
                  busy={busy}
                  onUpdatePanel={editPanel}
                  onApplyCalibration={(res: CalibrationResult) => {
                    setPersonas(res.personas)
                    setAudienceCalibration(res.metadata)
                    setAudienceSampling(null)
                  }}
                  onApplySampling={(res: SamplingResult) => {
                    setPersonas(res.personas)
                    setAudienceSampling(res.metadata)
                    setAudienceCalibration(null)
                  }}
                  onError={setError}
                />
              </>
            )}

            {studioScenario === 'journey' && (
              <>
                <JourneyStudio
                  presets={journeyPresets}
                  personas={personas}
                  provider={provider}
                  onOpenModelDrawer={() => setModelDrawerOpen(true)}
                />
                <AudiencePanel
                  personas={personas}
                  templates={audienceTemplates}
                  calibration={audienceCalibration}
                  sampling={audienceSampling}
                  seed={seed}
                  productPrice={product.final_price}
                  productTitle={product.title}
                  provider={provider}
                  busy={busy}
                  onUpdatePanel={editPanel}
                  onApplyCalibration={(res: CalibrationResult) => {
                    setPersonas(res.personas)
                    setAudienceCalibration(res.metadata)
                    setAudienceSampling(null)
                  }}
                  onApplySampling={(res: SamplingResult) => {
                    setPersonas(res.personas)
                    setAudienceSampling(res.metadata)
                    setAudienceCalibration(null)
                  }}
                  onError={setError}
                />
              </>
            )}

            {studioScenario === 'ab' && (
              <>
            <details className="section-block">
              <summary><strong>打开示例</strong> · 免配置查看家电方案对比</summary>
              <h2>同款空调跨预算降价</h2>
              <p className="muted-inline">已保存的模拟控制实验 · 3 个画像、3 轮 · 意向满分 5 分</p>
              <div className="table-wrap">
                <table>
                  <thead><tr><th>方案</th><th>到手价</th><th>平均意向</th></tr></thead>
                  <tbody>
                    <tr><td>A · 原价</td><td>¥2,999</td><td>3.346</td></tr>
                    <tr><td>B · 降价</td><td>¥2,399</td><td>3.667</td></tr>
                  </tbody>
                </table>
              </div>
              <p>样例中，预算 ¥2,500 的画像意向平均提高 0.862 分。降价后的动作在继续了解、加购和结算之间变化。</p>
              <p>下一轮可固定价格，单独比较两版安装费用说明，观察剩余顾虑。该样例用于验证模拟对价格变化的反应。</p>
              <button className="subtle-button" onClick={() => setWorkspace('research')}>查看基准与诊断</button>
            </details>
            {presets.length > 0 && (
              <div className="preset-bar">
                <span className="muted-inline">快捷场景：</span>
                <div className="segmented compact">
                  {presets.map(preset => (
                    <button
                      key={preset.id}
                      type="button"
                      className={activePresetId === preset.id ? 'active' : ''}
                      onClick={() => applyPreset(preset)}
                    >
                      {preset.title}
                    </button>
                  ))}
                </div>
              </div>
            )}

            <section className="section-block">
              <div className="section-head">
                <div>
                  <h2>商品信息</h2>
                  <p className="muted-inline">填写商品核心卖点、实际到手价与基础权益，默认对所有对比方案生效。</p>
                </div>
                <button className="text-button" onClick={() => setShowProductDetails(prev => !prev)}>
                  {showProductDetails ? '收起详细规格与业务主键' : '补充品牌 / 规格 / 业务主键'}
                </button>
              </div>

              <div className="grid three-weighted">
                <label>
                  商品名称
                  <input
                    value={product.title}
                    onChange={e => {
                      setActivePresetId('custom')
                      setProduct({ ...product, title: e.target.value })
                    }}
                  />
                </label>
                <label>
                  实际到手价（元）
                  <input
                    type="number"
                    min="0"
                    value={product.final_price}
                    onChange={e => {
                      setActivePresetId('custom')
                      setProduct({ ...product, final_price: Number(e.target.value) })
                    }}
                  />
                </label>
                <label>
                  真实权益与限制
                  <input
                    value={product.benefits}
                    onChange={e => {
                      setActivePresetId('custom')
                      setProduct({ ...product, benefits: e.target.value })
                    }}
                  />
                </label>
              </div>

              {showProductDetails && (
                <div className="advanced-box">
                  <div className="grid two">
                    <label>
                      品牌（选填）
                      <input value={product.brand} onChange={e => setProduct({ ...product, brand: e.target.value })} placeholder="例如：美的 / 格力" />
                    </label>
                    <label>
                      规格与使用场景描述
                      <input value={product.description} onChange={e => setProduct({ ...product, description: e.target.value })} />
                    </label>
                  </div>
                  <div className="grid four">
                    <label>
                      案例 ID（可选）
                      <input value={businessContext.campaign_id} onChange={e => setBusinessContext({ ...businessContext, campaign_id: e.target.value })} placeholder="关联业务导入" />
                    </label>
                    <label>
                      实验 ID（可选）
                      <input value={businessContext.experiment_id} onChange={e => setBusinessContext({ ...businessContext, experiment_id: e.target.value })} />
                    </label>
                    <label>
                      SKU ID（可选）
                      <input value={businessContext.sku_id} onChange={e => setBusinessContext({ ...businessContext, sku_id: e.target.value })} />
                    </label>
                    <label>
                      素材版本（可选）
                      <input value={businessContext.material_version} onChange={e => setBusinessContext({ ...businessContext, material_version: e.target.value })} />
                    </label>
                  </div>
                </div>
              )}
            </section>

            <section className="section-block">
              <div className="section-head">
                <div>
                  <h2>待对比营销方案（{variants.length}/8）</h2>
                  <p className="muted-inline">消费者仅看到对应方案的文案与真实价格权益，不会看到内部方案编号。</p>
                </div>
                <div className="action-row">
                  <button className="subtle-button" disabled={busy || variants.length >= 8} onClick={() => void generateDrafts()}>
                    {busy ? '生成中…' : 'AI 生成 2 条备选文案'}
                  </button>
                  <button
                    className="subtle-button"
                    disabled={variants.length >= 8}
                    onClick={() => setVariants([...variants, { id: nextVariantId(variants), name: '新方案', copy: '' }])}
                  >
                    + 添加方案
                  </button>
                </div>
              </div>

              <div className="variant-grid">
                {variants.map((variant, i) => (
                  <div className="variant-box" key={variant.id}>
                    <div className="variant-head">
                      <strong>方案 {variant.id}{variant.provenance === 'AI 草稿（已选用）' ? ' · AI 草稿' : ''}</strong>
                      <button
                        className="text-button"
                        disabled={variants.length <= 2}
                        onClick={() => setVariants(variants.filter((_, j) => j !== i))}
                      >
                        移除
                      </button>
                    </div>
                    <label>
                      方案名称
                      <input value={variant.name} onChange={e => updateVariant(i, { name: e.target.value })} />
                    </label>
                    <label>
                      消费者可见文案
                      <textarea rows={3} value={variant.copy} onChange={e => updateVariant(i, { copy: e.target.value })} />
                    </label>
                    <label className="offer-toggle">
                      <input
                        type="checkbox"
                        checked={variant.offer != null}
                        onChange={e =>
                          updateVariant(i, {
                            offer: e.target.checked ? { final_price: product.final_price, benefits: product.benefits } : null,
                          })
                        }
                      />
                      此方案单独设置价格或权益
                    </label>
                    {variant.offer && (
                      <div className="grid two">
                        <label>
                          方案到手价（元）
                          <input
                            type="number"
                            min="0"
                            value={variant.offer.final_price}
                            onChange={e => updateVariant(i, { offer: { ...variant.offer!, final_price: Number(e.target.value) } })}
                          />
                        </label>
                        <label>
                          方案权益
                          <input
                            value={variant.offer.benefits}
                            onChange={e => updateVariant(i, { offer: { ...variant.offer!, benefits: e.target.value } })}
                          />
                        </label>
                      </div>
                    )}
                    <div className="row-between" style={{ marginTop: 6 }}>
                      <label className="upload" style={{ fontSize: 12 }}>
                        {variant.image_material_id ? '已挂载方案海报（更换）' : '+ 附带方案海报图（VLM 视觉评测）'}
                        <input
                          type="file"
                          accept="image/png,image/jpeg,image/webp"
                          disabled={busy}
                          onChange={e => {
                            const f = e.target.files?.[0]
                            if (f) void uploadVariantPoster(i, f)
                          }}
                        />
                      </label>
                      {variant.image_material_id && (
                        <button
                          type="button"
                          className="text-button"
                          onClick={() => updateVariant(i, { image_material_id: null })}
                        >
                          移除图片
                        </button>
                      )}
                    </div>
                  </div>
                ))}
              </div>

              {drafts?.productSnapshot === JSON.stringify(product) && drafts.result.variants.length > 0 && (
                <div className="preview-box">
                  <strong>AI 生成的备选草稿（已自动执行价格与权益事实初检）</strong>
                  {drafts.result.variants.map((draft, idx) => {
                    const check = drafts.result.fact_checks?.[idx]
                    return (
                      <div className="draft-row" key={`${draft.name}-${idx}`}>
                        <div>
                          <strong>{draft.name}</strong>
                          <p>{draft.copy}</p>
                          {check?.status === 'needs_review' && (
                            <p className="warn-text">事实冲突提醒：{check.warnings.join('；')}</p>
                          )}
                        </div>
                        <button className="subtle-button" disabled={variants.length >= 8} onClick={() => useDraft(idx)}>
                          选用并编辑
                        </button>
                      </div>
                    )
                  })}
                </div>
              )}
            </section>

            <AudiencePanel
              personas={personas}
              templates={audienceTemplates}
              calibration={audienceCalibration}
              sampling={audienceSampling}
              seed={seed}
              productPrice={product.final_price}
              productTitle={product.title}
              provider={provider}
              busy={busy}
              onUpdatePanel={editPanel}
              onApplyCalibration={(res: CalibrationResult) => {
                setPersonas(res.personas)
                setAudienceCalibration(res.metadata)
                setAudienceSampling(null)
              }}
              onApplySampling={(res: SamplingResult) => {
                setPersonas(res.personas)
                setAudienceSampling(res.metadata)
                setAudienceCalibration(null)
              }}
              onError={setError}
            />

            <div className="run-bar">
              <div>
                <strong>
                  {activeRun
                    ? `实验任务：${runStatusLabel[activeRun.status]}（${activeRun.completed}/${activeRun.total}）`
                    : effectiveProtocol === 'counterbalanced_pairwise'
                      ? `${personas.length} 位消费者 · 双盲顺序对冲成对比较（共 ${plannedCalls} 次调用）`
                      : `${personas.length} 位消费者 × ${variants.length} 套方案 = ${plannedCalls} 次独立打分模拟`}
                </strong>
                <span>
                  {activeRun
                    ? activeRun.error || `任务 ID ${activeRun.id}`
                    : modelConfigured
                      ? `当前模型：${provider.chat_model} · ${provider.embedding_model ? '语义向量增强打分' : '免向量直打分（0–100 精细分）'}${provider.enable_vision ? ' · 读图开启' : ''}`
                      : '尚未配置模型连接，点击右侧按钮或顶栏「配置模型连接」快速检测本机服务'}
                </span>
                <label style={{ display: 'inline-flex', alignItems: 'center', gap: 8, marginTop: 8, fontSize: 13 }}>
                  <span>对比方式</span>
                  <select
                    value={effectiveProtocol}
                    disabled={busy || variants.length !== 2}
                    onChange={e => setEvaluationProtocol(e.target.value as 'counterbalanced_pairwise' | 'monadic')}
                  >
                    <option value="counterbalanced_pairwise" disabled={variants.length !== 2}>
                      两两盲测比拼（2 方案推荐，自动对调顺序防偏心）
                    </option>
                    <option value="monadic">
                      逐一独立打分（支持 2–8 方案同时比对）
                    </option>
                  </select>
                </label>
              </div>
              <div className="action-row">
                {activeRun && ['queued', 'running'].includes(activeRun.status) && (
                  <button className="subtle-button" disabled={busy || activeRun.cancel_requested} onClick={() => void cancelRun()}>
                    {activeRun.cancel_requested ? '取消中…' : '取消任务'}
                  </button>
                )}
                {activeRun && ['interrupted', 'failed'].includes(activeRun.status) && (
                  <button className="subtle-button" disabled={busy} onClick={() => void resumeRun()}>
                    从断点继续
                  </button>
                )}
                <button
                  className="primary"
                  disabled={busy || (!!activeRun && ['queued', 'running'].includes(activeRun.status))}
                  onClick={() => void execute()}
                >
                  {busy ? '处理中…' : modelConfigured ? '运行方案对比' : '配置模型并运行'}
                </button>
              </div>
            </div>

            {result && (
              <ResultsView
                result={result}
                provider={provider}
                busy={busy}
                outcome={outcome}
                onOutcomeChange={setOutcome}
                onSaveOutcome={() => void saveOutcome()}
                onLockPrediction={() => void lockPrediction()}
                onReplay={() => void loadExperiment(result.id, true)}
                onRetryFailed={() => void retryFailed()}
                onGenerateForBarriers={barriers => void generateDrafts(barriers)}
                onDownloadSsrFeatures={file => void downloadSsrFeatures(file)}
              />
            )}
              </>
            )}
          </div>
        )}

        {workspace === 'history' && (
          <div className="form-stack">
            {runHistory.length > 0 && (
              <section className="section-block">
                <h2>未完成任务（可断点续跑）</h2>
                {runHistory.map(item => (
                  <div className="history-row" key={item.id}>
                    <div>
                      <strong>{item.product} · {runStatusLabel[item.status]}</strong>
                      <small>{new Date(item.created_at).toLocaleString('zh-CN')} · 已保存 {item.completed}/{item.total} · {item.id}</small>
                    </div>
                    <button className="subtle-button" disabled={busy} onClick={() => void openRun(item.id)}>
                      打开并续跑
                    </button>
                  </div>
                ))}
              </section>
            )}

            <section className="section-block">
              <h2>已保存实验（最近 50 条）</h2>
              {past.length ? (
                past.map(item => (
                  <div className="history-row" key={item.id}>
                    <div>
                      <strong>{item.product}</strong>
                      <small>{new Date(item.created_at).toLocaleString('zh-CN')} · {item.id}</small>
                    </div>
                    <div className="action-row">
                      <button className="subtle-button" disabled={busy} onClick={() => void loadExperiment(item.id)}>
                        查看结果
                      </button>
                      <button className="text-button" disabled={busy} onClick={() => void loadExperiment(item.id, true)}>
                        重放 SSR
                      </button>
                    </div>
                  </div>
                ))
              ) : (
                <p className="muted-inline">还没有保存的实验记录。</p>
              )}
            </section>
          </div>
        )}

        {workspace === 'data' && (
          <DataModelsHub
            imports={businessImports}
            onRefreshImports={() =>
              api<BusinessImport[]>('/api/business-data/imports').then(setBusinessImports).catch(cause => setError(String(cause)))
            }
          />
        )}

        {workspace === 'research' && <BenchmarkHub />}
      </main>

      <ModelDrawer
        open={modelDrawerOpen}
        onClose={() => setModelDrawerOpen(false)}
        provider={provider}
        onChange={updateProvider}
        seed={seed}
        onSeedChange={setSeed}
        anchorVersion={anchorVersion}
        onAnchorVersionChange={setAnchorVersion}
        anchorPacks={anchorPacks}
        ssrTemperature={ssrTemperature}
        onSsrTemperatureChange={setSsrTemperature}
        plannedCalls={plannedCalls}
      />

      <QuickToolsModal
        tool={activeTool}
        onClose={() => setActiveTool(null)}
        provider={provider}
        onApplyProduct={patch => {
          setActivePresetId('custom')
          setProduct(prev => ({ ...prev, ...patch }))
        }}
      />
    </div>
  )
}
