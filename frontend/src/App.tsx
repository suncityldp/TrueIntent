import { useEffect, useState } from 'react'
import PromotionCalculator from './PromotionCalculator'
import ResearchResults from './ResearchResults'
import OutcomeHistory from './OutcomeHistory'
import OutcomeAnalysis from './OutcomeAnalysis'
import BusinessEvaluation from './BusinessEvaluation'
import BusinessModels from './BusinessModels'
import BusinessForecasts from './BusinessForecasts'

type Product = { title: string; brand: string; description: string; final_price: number; benefits: string }
type Variant = { id: string; name: string; copy: string; provenance?: '用户输入' | 'AI 草稿（已选用）'; offer?: { final_price: number; benefits: string } | null }
type GeneratedDraft = { name: string; copy: string }
type GenerationResult = { variants: GeneratedDraft[]; status: 'model_generated_unverified'; model_id: string; prompt_version: string; usage?: { prompt_tokens?: number; completion_tokens?: number } }
type ProviderConfig = { base_url: string; chat_model: string; embedding_model: string; api_key: string; embedding_base_url: string; embedding_api_key: string; embedding_prefix: string; temperature: number; max_concurrency: number; request_timeout_seconds: number; call_budget: number | null }
type Persona = { id: string; segment: string; need: string; budget: number; concern: string; weight: number; provenance: string; attributes?: Record<string, string> }
type AudienceCalibration = { source: string; population_scope: string; margins: Record<string, Record<string, number>>; algorithm_version: string; iterations: number; max_abs_margin_error: number; effective_sample_size: number; verification_status: string }
type CalibrationResult = { personas: Persona[]; metadata: AudienceCalibration; achieved_margins: Record<string, Record<string, number>> }
type AudienceSampling = { algorithm_version: 'weighted-bootstrap-v1'; seed: number; source_personas: Persona[]; source_calibration: AudienceCalibration | null; source_panel_sha256: string; selected_indices: number[] }
type SamplingResult = { personas: Persona[]; metadata: AudienceSampling }
type Outcome = { variant_id: string; data_source: string; measurement_start: string; measurement_end: string; attribution_window: string; exposure_count: number; click_count: number; unique_visitors: number; paid_users: number; assigned_users: number | null; assignment_unit: string | null; verification_status?: string; outcome_version_id?: string }
type PredictionLock = { locked_at: string; snapshot_sha256: string; matches_current_snapshot: boolean }
type Result = {
  id: string; created_at: string; summary: { status: string; paired_persona_count: number; total_persona_count: number; pairing_diagnostics?: { total_weight: number; paired_weight_fraction: number; by_segment: { segment: string; total_count: number; paired_count: number; total_weight: number; paired_weight: number; paired_weight_fraction: number }[] }; variants: { id: string; name: string; intent_distribution: number[] | null; expected_intent_score: number | null; top_two_box_probability: number | null; barriers: [string, number][]; valid_count: number }[] };
  records: { persona_id: string; variant_id: string; status: string; response?: { natural_response: string; selected_action: string; purchase_barriers: string[]; recognized_benefits: string[] }; ssr?: { expected_intent_score: number }; error?: string; attempts?: { status: string; error?: string }[] }[];
  resource_usage?: { chat_calls_attempted: number; chat_calls_succeeded: number; chat_usage_reported_calls: number; chat_prompt_tokens_reported: number; chat_completion_tokens_reported: number; chat_latency_seconds: number; embedding_calls: number; embedding_input_count: number; embedding_latency_seconds: number };
  cost?: { amount: number | null; currency: string | null; status: string }; replay_execution?: { new_chat_calls: number; new_embedding_calls: number; verified_cache_keys: number; historical_unkeyed_records: number };
  input: { product: { title: string; final_price: number; benefits: string }; variants: Variant[]; provider: ProviderConfig }; replayed_from?: string; retry_count?: number; last_retry_at?: string; outcomes: Outcome[]; prediction_lock?: PredictionLock | null
}
type Past = { id: string; created_at: string; product: string }
type RunState = { id: string; status: 'queued' | 'running' | 'interrupted' | 'failed' | 'cancelled' | 'completed'; total: number; completed: number; error: string | null; input: { product: Product; variants: Variant[]; personas: Persona[]; provider: ProviderConfig; seed: number; audience_calibration: AudienceCalibration | null; audience_sampling?: AudienceSampling | null }; cancel_requested: boolean }
type RunSummary = Pick<RunState, 'id' | 'status' | 'completed' | 'total' | 'error'> & { created_at: string; product: string }
type BaselineScores = { log_loss: number; brier_score: number; roc_auc: number; ece_10_bins?: number }
type Baseline = { evaluation_status: string; rows?: number; test_rows?: number; historical_frequency?: BaselineScores; logistic_regression?: BaselineScores; logistic_platt_cv5?: BaselineScores; catboost?: BaselineScores; catboost_vs_logistic_log_loss_gain?: { estimate: number; paired_bootstrap_95pct_interval: number[] }; scope?: string }
type CreativeBaseline = { evaluation_status: string; dataset_quality?: { source_rows: number; source_tests: number; paired_tests_same_image: number; excluded_tests_unsafe_or_unknown_date: number }; split?: { train_pairs: number; test_pairs: number; overlapping_test_ids: number; overlapping_exact_headlines: number }; baselines?: Record<string, { observed_pair_accuracy: number | null; macro_observed_regret_percentage_points: number }>; test_pairs_with_uncertain_observed_winner?: number; scope?: string }
type UpliftBaseline = { evaluation_status: string; rows?: number; split?: { test_rows: number }; best_fixed_arm_selected_on_train?: string; test_arm_observed_rates?: Record<string, { users: number; paid_users: number; conversion_rate: number }>; policy_values?: Record<string, { doubly_robust_conversion_rate: number }>; personalized_minus_best_fixed_95pct_bootstrap_interval_percentage_points?: number[]; scope?: string }
type IntentBaseline = { evaluation_status: string; rows?: number; clicked_count?: number; purchased_or_cart_count?: number; split?: { test_rows: number; test_clicked: number }; baselines?: Record<string, { log_loss: number; brier_score: number; roc_auc: number; average_precision: number }>; clicked_by_intent_level?: { level: number; respondents: number; clicked: number; click_rate: number | null }[]; intent_vs_frequency_log_loss_improvement_95pct_item_bootstrap_interval?: number[]; scope?: string }
type PersonaBaseline = { evaluation_status: string; participants?: number; eligible_choice_columns?: number; test_answer_cells?: number; split?: { test_participants: number }; baselines?: Record<string, { participant_macro_accuracy: number; question_macro_accuracy: number; answer_micro_accuracy: number }>; own_answer_minus_mode_95pct_participant_bootstrap_interval?: number[]; scope?: string }
type BehaviorBaseline = { evaluation_status: string; rows?: number; split?: { train_sessions: number; test_sessions: number; user_overlap: number }; test_actions?: number; historical_frequency?: { log_loss: number; top1_accuracy: number }; first_order_transition?: { log_loss: number; top1_accuracy: number }; transition_minus_frequency_log_loss_gain?: number; gain_95pct_session_bootstrap_interval?: number[]; scope?: string }
type Rees46Baseline = { evaluation_status: string; rows?: number; quality?: { observed_start_utc: string; observed_end_utc: string; missing_session_rows_excluded: number }; split?: { train_rows: number; test_rows: number; train_purchase_events: number; test_purchase_events: number }; historical_frequency?: { log_loss: number; brier_score: number; roc_auc: number }; product_context_logistic?: { log_loss: number; brier_score: number; roc_auc: number }; log_loss_gain?: number; gain_95pct_user_bootstrap_interval?: number[]; appliance_test?: { rows: number; purchase_events: number }; scope?: string }
type Rees46NewSku = { evaluation_status: string; new_sku?: { rows: number; purchase_events: number; distinct_skus: number; log_loss_gain: number; gain_95pct_user_bootstrap_interval: number[]; historical_frequency: { log_loss: number; ece_10_bins: number }; product_context_logistic: { log_loss: number; ece_10_bins: number } } }
type HillstromRctEffect = { difference: number; normal_95pct_interval: number[] }
type HillstromRct = { evaluation_status: string; rows?: number; effects_vs_no_email?: Record<string, { visit: HillstromRctEffect; conversion: HillstromRctEffect; spend: HillstromRctEffect }>; scope?: string }
type CompleteJourneyBaseline = { evaluation_status: string; split?: { train_campaigns: string[]; test_campaigns: string[]; train_rows: number; test_rows: number; train_positive: number; test_positive: number; household_overlap: number }; historical_rate?: { log_loss: number; brier_score: number; roc_auc: number }; pre_campaign_logistic?: { log_loss: number; brier_score: number; roc_auc: number }; scope?: string }
type BenchmarkRunManifest = { id: string; benchmark_id: string; dataset_id: string; created_at: string; source_filename: string; source_sha256: string; split_version: string; preprocessing_version: string }
type BusinessInspection = { sha256: string; source_rows: number; valid_rows: number; problems: { line: number; error: string }[]; quality: { campaign_count: number; sku_count: number; material_version_count: number; segment_count: number; groups_with_multiple_variants: number; groups_with_one_variant: number; assigned_rows: number; row_count_totals: { exposure_count: number; click_count: number; unique_visitors: number; paid_users: number }; optional_outcome_coverage: Record<string, number>; currency_codes: string[]; complete_optional_outcome_totals: Record<string, number | string | null>; aggregation_note: string } }
type BusinessImport = { sha256: string; imported_at: string; filename: string; row_count: number; already_imported?: boolean }
const optionalOutcomeLabels: Record<string, string> = { unique_exposed_users: '曝光用户', add_to_cart_users: '加购用户', paid_order_count: '支付订单', gmv: 'GMV（源文件金额单位）', refund_amount: '退款额（源文件金额单位）', total_cost: '总成本（源文件金额单位）' }
type MaterialRecord = { id: string; created_at: string; filename: string; sha256: string; width: number; height: number; model_id: string; prompt_version: string; verification_status: string; omitted_empty_items: number; extraction: { items: { field_name: string; value: string; evidence_text: string; region: string; source_kind: string }[] } }
type MaterialSummary = Pick<MaterialRecord, 'id' | 'created_at' | 'filename' | 'sha256' | 'model_id'>

const initialPersonas: Persona[] = [
  { id: 'p1', segment: '刚需换新', need: '旧空调故障，近期必须更换', budget: 3500, concern: '安装和拆旧是否省心', weight: 1, provenance: '用户设定（探索性）' },
  { id: 'p2', segment: '价格敏感', need: '夏季前准备添置空调', budget: 2500, concern: '最终到手价和补贴资格', weight: 1, provenance: '用户设定（探索性）' },
  { id: 'p3', segment: '品质升级', need: '希望换一台更省电的空调', budget: 5000, concern: '能效与售后保障', weight: 1, provenance: '用户设定（探索性）' },
]
const initialVariants: Variant[] = [
  { id: 'A', name: '价格表达', copy: '补贴后到手价 2999 元，具体资格以页面规则为准。' },
  { id: 'B', name: '服务表达', copy: '购买享免费送装及旧机拆卸服务，最终到手价 2999 元，具体资格以页面规则为准。' },
]
function nextVariantId(variants: Variant[]) {
  const used = new Set(variants.map(item => item.id))
  let number = 1
  while (used.has(`V${number}`)) number++
  return `V${number}`
}

async function api<T>(path: string, options?: RequestInit): Promise<T> {
  const response = await fetch(path, options)
  const body = await response.json()
  if (!response.ok) throw new Error(typeof body.detail === 'string' ? body.detail : JSON.stringify(body.detail))
  return body as T
}
const fmt = (value: number | null | undefined, digits = 2) => value == null ? '—' : value.toFixed(digits)
const runStatusLabel: Record<RunState['status'], string> = { queued: '排队中', running: '运行中', interrupted: '已中断', failed: '失败', cancelled: '已取消', completed: '已完成' }

export default function App() {
  const [tab, setTab] = useState<'experiment' | 'history' | 'baseline' | 'business' | 'models' | 'forecasts' | 'materials' | 'pricing' | 'audience'>('experiment')
  const [product, setProduct] = useState({ title: '家用变频空调', brand: '', description: '1.5 匹一级能效，适用于卧室。以下资料为示例，请按真实商品修改。', final_price: 2999, benefits: '免费送装及旧机拆卸；补贴资格以商品页面实际规则为准' })
  const [variants, setVariants] = useState(initialVariants)
  const [draftCount, setDraftCount] = useState(2)
  const [drafts, setDrafts] = useState<{ productSnapshot: string; result: GenerationResult } | null>(null)
  const [personas, setPersonas] = useState(initialPersonas)
  const [audienceCalibration, setAudienceCalibration] = useState<AudienceCalibration | null>(null)
  const [audienceSampling, setAudienceSampling] = useState<AudienceSampling | null>(null)
  const [calibrationJson, setCalibrationJson] = useState('')
  const [calibrationResult, setCalibrationResult] = useState<CalibrationResult | null>(null)
  const [sampleCount, setSampleCount] = useState(3)
  const [samplingResult, setSamplingResult] = useState<SamplingResult | null>(null)
  const [provider, setProvider] = useState<ProviderConfig>({ base_url: 'http://127.0.0.1:1234/v1', chat_model: '', embedding_model: '', api_key: '', embedding_base_url: '', embedding_api_key: '', embedding_prefix: '', temperature: 0.7, max_concurrency: 1, request_timeout_seconds: 120, call_budget: null })
  const [seed, setSeed] = useState(42)
  const [result, setResult] = useState<Result | null>(null)
  const [activeRun, setActiveRun] = useState<RunState | null>(null)
  const [runHistory, setRunHistory] = useState<RunSummary[]>([])
  const [outcome, setOutcome] = useState<Outcome>({ variant_id: 'A', data_source: '', measurement_start: '', measurement_end: '', attribution_window: '7 天', exposure_count: 0, click_count: 0, unique_visitors: 0, paid_users: 0, assigned_users: null, assignment_unit: null })
  const [past, setPast] = useState<Past[]>([])
  const [baseline, setBaseline] = useState<Baseline | null>(null)
  const [creativeBaseline, setCreativeBaseline] = useState<CreativeBaseline | null>(null)
  const [upliftBaseline, setUpliftBaseline] = useState<UpliftBaseline | null>(null)
  const [intentBaseline, setIntentBaseline] = useState<IntentBaseline | null>(null)
  const [personaBaseline, setPersonaBaseline] = useState<PersonaBaseline | null>(null)
  const [behaviorBaseline, setBehaviorBaseline] = useState<BehaviorBaseline | null>(null)
  const [rees46Baseline, setRees46Baseline] = useState<Rees46Baseline | null>(null)
  const [rees46NewSku, setRees46NewSku] = useState<Rees46NewSku | null>(null)
  const [hillstromRct, setHillstromRct] = useState<HillstromRct | null>(null)
  const [completeJourneyBaseline, setCompleteJourneyBaseline] = useState<CompleteJourneyBaseline | null>(null)
  const [benchmarkRuns, setBenchmarkRuns] = useState<BenchmarkRunManifest[]>([])
  const [businessFile, setBusinessFile] = useState<File | null>(null)
  const [simulationInputFile, setSimulationInputFile] = useState<File | null>(null)
  const [inspection, setInspection] = useState<BusinessInspection | null>(null)
  const [businessImports, setBusinessImports] = useState<BusinessImport[]>([])
  const [vision, setVision] = useState({ base_url: 'http://127.0.0.1:1234/v1', model: '', api_key: '' })
  const [materialImage, setMaterialImage] = useState<File | null>(null)
  const [material, setMaterial] = useState<MaterialRecord | null>(null)
  const [materials, setMaterials] = useState<MaterialSummary[]>([])
  const [busy, setBusy] = useState(false)
  const [error, setError] = useState('')

  function showRun(run: RunState) {
    setActiveRun(run)
    setResult(null)
    setProduct(run.input.product)
    setVariants(run.input.variants)
    setPersonas(run.input.personas)
    setSeed(run.input.seed)
    setAudienceCalibration(run.input.audience_calibration)
    setAudienceSampling(run.input.audience_sampling ?? null)
    setSamplingResult(null)
    setProvider(current => ({ ...current, ...run.input.provider, api_key: '', embedding_api_key: '' }))
  }

  useEffect(() => {
    api<Past[]>('/api/experiments').then(setPast).catch(() => {})
    api<Baseline>('/api/benchmarks/uci').then(setBaseline).catch(() => {})
    api<CreativeBaseline>('/api/benchmarks/upworthy').then(setCreativeBaseline).catch(() => {})
    api<UpliftBaseline>('/api/benchmarks/hillstrom').then(setUpliftBaseline).catch(() => {})
    api<IntentBaseline>('/api/benchmarks/taobao-intent').then(setIntentBaseline).catch(() => {})
    api<PersonaBaseline>('/api/benchmarks/twin-persona').then(setPersonaBaseline).catch(() => {})
    api<BehaviorBaseline>('/api/benchmarks/opera-behavior').then(setBehaviorBaseline).catch(() => {})
    api<Rees46Baseline>('/api/benchmarks/rees46-electronics').then(setRees46Baseline).catch(() => {})
    api<Rees46NewSku>('/api/research/rees46-new-sku').then(setRees46NewSku).catch(() => {})
    api<HillstromRct>('/api/research/hillstrom-email-rct').then(setHillstromRct).catch(() => {})
    api<CompleteJourneyBaseline>('/api/research/completejourney-coupon-baseline').then(setCompleteJourneyBaseline).catch(() => {})
    api<BenchmarkRunManifest[]>('/api/benchmark-runs').then(setBenchmarkRuns).catch(() => {})
    api<BusinessImport[]>('/api/business-data/imports').then(setBusinessImports).catch(() => {})
    api<MaterialSummary[]>('/api/materials/images').then(setMaterials).catch(() => {})
    const savedRun = localStorage.getItem('marketbench-active-run')
    if (savedRun) fetch(`/api/runs/${savedRun}`).then(async response => {
      if (response.status === 404) {
        localStorage.removeItem('marketbench-active-run')
        return null
      }
      if (!response.ok) throw new Error(`恢复运行任务失败：HTTP ${response.status}`)
      return response.json() as Promise<RunState>
    }).then(async run => {
      if (!run) return
      if (run.status === 'completed') {
        const finished = await api<Result>(`/api/runs/${run.id}/results`)
        setResult(finished)
        setPast(await api<Past[]>('/api/experiments'))
        localStorage.removeItem('marketbench-active-run')
      } else {
        showRun(run)
      }
    }).catch(cause => setError(String(cause)))
  }, [])

  useEffect(() => {
    if (!activeRun || !['queued', 'running'].includes(activeRun.status)) return
    const timer = window.setInterval(async () => {
      try {
        const current = await api<RunState>(`/api/runs/${activeRun.id}`)
        setActiveRun(current)
        if (current.status === 'completed') {
          const finished = await api<Result>(`/api/runs/${current.id}/results`)
          setResult(finished)
          setOutcome(previous => ({ ...previous, variant_id: finished.input.variants[0].id }))
          setPast(await api<Past[]>('/api/experiments'))
          localStorage.removeItem('marketbench-active-run')
          setActiveRun(null)
          document.getElementById('results')?.scrollIntoView({ behavior: 'smooth' })
        }
      } catch (cause) { setError(String(cause)) }
    }, 1000)
    return () => window.clearInterval(timer)
  }, [activeRun?.id, activeRun?.status])

  useEffect(() => {
    if (tab === 'history') api<RunSummary[]>('/api/runs').then(setRunHistory).catch(cause => setError(String(cause)))
  }, [tab])

  function updateVariant(index: number, patch: Partial<Variant>) { setVariants(variants.map((item, i) => i === index ? { ...item, ...patch } : item)) }
  async function generateDrafts() {
    setBusy(true); setError(''); setDrafts(null)
    try {
      const count = Math.min(draftCount, 8 - variants.length)
      const generated = await api<GenerationResult>('/api/variants/generate', { method: 'POST', headers: { 'Content-Type': 'application/json' }, body: JSON.stringify({ product, existing_variants: variants, count, base_url: provider.base_url, chat_model: provider.chat_model, api_key: provider.api_key, temperature: provider.temperature }) })
      setDrafts({ productSnapshot: JSON.stringify(product), result: generated })
    } catch (cause) { setError(String(cause)) } finally { setBusy(false) }
  }
  function useDraft(index: number) {
    if (!drafts || variants.length >= 8) return
    setVariants([...variants, { id: nextVariantId(variants), ...drafts.result.variants[index], provenance: 'AI 草稿（已选用）' }])
    setDrafts({ ...drafts, result: { ...drafts.result, variants: drafts.result.variants.filter((_, i) => i !== index) } })
  }
  function editPanel(next: Persona[]) { setPersonas(audienceCalibration || audienceSampling ? next.map(persona => ({ ...persona, provenance: '用户调整（探索性）' })) : next); setAudienceCalibration(null); setAudienceSampling(null); setCalibrationResult(null); setSamplingResult(null) }
  function updatePersona(index: number, patch: Partial<Persona>) { editPanel(personas.map((item, i) => i === index ? { ...item, ...patch } : item)) }

  async function calibrateAudience() {
    setBusy(true); setError(''); setCalibrationResult(null)
    try {
      const config = JSON.parse(calibrationJson) as { source: string; population_scope: string; margins: Record<string, Record<string, number>>; attributes_by_persona?: Record<string, Record<string, string>> }
      const unknown = Object.keys(config.attributes_by_persona ?? {}).filter(id => !personas.some(persona => persona.id === id))
      if (unknown.length) throw new Error(`属性中有面板外的消费者 ID：${unknown.join('、')}`)
      const enriched = personas.map(persona => ({ ...persona, attributes: { ...persona.attributes, ...config.attributes_by_persona?.[persona.id] } }))
      setCalibrationResult(await api<CalibrationResult>('/api/audiences/calibrate', { method: 'POST', headers: { 'Content-Type': 'application/json' }, body: JSON.stringify({ personas: enriched, margins: config.margins, source: config.source, population_scope: config.population_scope }) }))
    } catch (cause) { setError(String(cause)) } finally { setBusy(false) }
  }

  function applyCalibration() {
    if (!calibrationResult) return
    setPersonas(calibrationResult.personas)
    setAudienceCalibration(calibrationResult.metadata)
    setAudienceSampling(null)
    setSamplingResult(null)
    setTab('experiment')
  }

  async function sampleAudience() {
    setBusy(true); setError(''); setSamplingResult(null)
    try {
      setSamplingResult(await api<SamplingResult>('/api/audiences/sample', { method: 'POST', headers: { 'Content-Type': 'application/json' }, body: JSON.stringify({ personas, count: sampleCount, seed, audience_calibration: audienceCalibration }) }))
    } catch (cause) { setError(String(cause)) } finally { setBusy(false) }
  }

  function applySampling() {
    if (!samplingResult) return
    setPersonas(samplingResult.personas)
    setAudienceSampling(samplingResult.metadata)
    setAudienceCalibration(null)
    setSamplingResult(null)
    setTab('experiment')
  }

  async function execute() {
    setBusy(true); setError('')
    try {
      const started = await api<RunState>('/api/runs', { method: 'POST', headers: { 'Content-Type': 'application/json' }, body: JSON.stringify({ product, variants, personas, provider, seed, anchor_version: 'zh-v0.1', audience_calibration: audienceCalibration, audience_sampling: audienceSampling }) })
      localStorage.setItem('marketbench-active-run', started.id)
      setActiveRun(started)
      setResult(null)
    } catch (cause) { setError(String(cause)) } finally { setBusy(false) }
  }

  async function cancelRun() {
    if (!activeRun) return
    setBusy(true); setError('')
    try { setActiveRun(await api<RunState>(`/api/runs/${activeRun.id}/cancel`, { method: 'POST' })); localStorage.removeItem('marketbench-active-run') }
    catch (cause) { setError(String(cause)) } finally { setBusy(false) }
  }

  async function resumeRun() {
    if (!activeRun) return
    setBusy(true); setError('')
    try {
      const resumed = await api<RunState>(`/api/runs/${activeRun.id}/resume`, { method: 'POST', headers: { 'Content-Type': 'application/json' }, body: JSON.stringify({ ...activeRun.input.provider, api_key: provider.api_key, embedding_api_key: provider.embedding_api_key }) })
      localStorage.setItem('marketbench-active-run', resumed.id)
      setActiveRun(resumed)
    } catch (cause) { setError(String(cause)) } finally { setBusy(false) }
  }

  async function openRun(id: string) {
    setBusy(true); setError('')
    try {
      const run = await api<RunState>(`/api/runs/${id}`)
      if (run.status === 'completed') { await load(id); return }
      showRun(run)
      localStorage.setItem('marketbench-active-run', id)
      setTab('experiment')
    } catch (cause) { setError(String(cause)) } finally { setBusy(false) }
  }

  async function load(id: string, replay = false) {
    setBusy(true); setError('')
    try { const loaded = await api<Result>(`/api/experiments/${id}${replay ? '/replay' : ''}`, replay ? { method: 'POST' } : undefined); setResult(loaded); setProvider({ ...provider, ...loaded.input.provider, api_key: '', embedding_api_key: '' }); setOutcome({ ...outcome, variant_id: loaded.input.variants[0].id }); setTab('experiment') }
    catch (cause) { setError(String(cause)) } finally { setBusy(false) }
  }

  async function retryFailed() {
    if (!result) return
    setBusy(true); setError('')
    try {
      const updated = await api<Result>(`/api/experiments/${result.id}/retry-failed`, { method: 'POST', headers: { 'Content-Type': 'application/json' }, body: JSON.stringify({ ...result.input.provider, api_key: provider.api_key, embedding_api_key: provider.embedding_api_key }) })
      setResult(updated)
      setPast(await api<Past[]>('/api/experiments'))
    } catch (cause) { setError(String(cause)) } finally { setBusy(false) }
  }

  async function downloadSsrFeatures() {
    if (!result || !simulationInputFile) return
    setBusy(true); setError('')
    try {
      const form = new FormData(); form.append('file', simulationInputFile)
      const response = await fetch(`/api/experiments/${result.id}/ssr-features`, { method: 'POST', body: form })
      if (!response.ok) { const body = await response.json(); throw new Error(body.detail) }
      const url = URL.createObjectURL(await response.blob())
      const link = document.createElement('a')
      link.href = url; link.download = `ssr-features-${result.id}.csv`; link.click()
      window.setTimeout(() => URL.revokeObjectURL(url), 1000)
    } catch (cause) { setError(String(cause)) } finally { setBusy(false) }
  }

  async function upload(file: File) {
    setBusy(true); setError('')
    try { const form = new FormData(); form.append('file', file); setBaseline(await api<Baseline>('/api/benchmarks/uci', { method: 'POST', body: form })); setBenchmarkRuns(await api<BenchmarkRunManifest[]>('/api/benchmark-runs')) }
    catch (cause) { setError(String(cause)) } finally { setBusy(false) }
  }

  async function uploadCreative(file: File) {
    setBusy(true); setError('')
    try { const form = new FormData(); form.append('file', file); setCreativeBaseline(await api<CreativeBaseline>('/api/benchmarks/upworthy', { method: 'POST', body: form })); setBenchmarkRuns(await api<BenchmarkRunManifest[]>('/api/benchmark-runs')) }
    catch (cause) { setError(String(cause)) } finally { setBusy(false) }
  }

  async function uploadUplift(file: File) {
    setBusy(true); setError('')
    try { const form = new FormData(); form.append('file', file); setUpliftBaseline(await api<UpliftBaseline>('/api/benchmarks/hillstrom', { method: 'POST', body: form })); setBenchmarkRuns(await api<BenchmarkRunManifest[]>('/api/benchmark-runs')) }
    catch (cause) { setError(String(cause)) } finally { setBusy(false) }
  }

  async function uploadIntent(file: File) {
    setBusy(true); setError('')
    try { const form = new FormData(); form.append('file', file); setIntentBaseline(await api<IntentBaseline>('/api/benchmarks/taobao-intent', { method: 'POST', body: form })); setBenchmarkRuns(await api<BenchmarkRunManifest[]>('/api/benchmark-runs')) }
    catch (cause) { setError(String(cause)) } finally { setBusy(false) }
  }

  async function uploadPersona(file: File) {
    setBusy(true); setError('')
    try { const form = new FormData(); form.append('file', file); setPersonaBaseline(await api<PersonaBaseline>('/api/benchmarks/twin-persona', { method: 'POST', body: form })); setBenchmarkRuns(await api<BenchmarkRunManifest[]>('/api/benchmark-runs')) }
    catch (cause) { setError(String(cause)) } finally { setBusy(false) }
  }

  async function uploadRees46(file: File) {
    setBusy(true); setError('')
    try { const form = new FormData(); form.append('file', file); setRees46Baseline(await api<Rees46Baseline>('/api/benchmarks/rees46-electronics', { method: 'POST', body: form })); setBenchmarkRuns(await api<BenchmarkRunManifest[]>('/api/benchmark-runs')) }
    catch (cause) { setError(String(cause)) } finally { setBusy(false) }
  }

  async function saveOutcome() {
    if (!result) return
    setBusy(true); setError('')
    try {
      const saved = await api<Outcome>(`/api/experiments/${result.id}/outcomes`, { method: 'POST', headers: { 'Content-Type': 'application/json' }, body: JSON.stringify(outcome) })
      setResult({ ...result, outcomes: [...result.outcomes.filter(item => item.variant_id !== saved.variant_id), saved].sort((a, b) => a.variant_id.localeCompare(b.variant_id)) })
    } catch (cause) { setError(String(cause)) } finally { setBusy(false) }
  }

  async function lockPrediction() {
    if (!result) return
    setBusy(true); setError('')
    try {
      const locked = await api<PredictionLock>(`/api/experiments/${result.id}/lock`, { method: 'POST' })
      setResult({ ...result, prediction_lock: locked })
    } catch (cause) { setError(String(cause)) } finally { setBusy(false) }
  }

  async function inspectBusiness(file: File) {
    setBusinessFile(file); setInspection(null); setBusy(true); setError('')
    try { const form = new FormData(); form.append('file', file); setInspection(await api<BusinessInspection>('/api/business-data/inspect', { method: 'POST', body: form })) }
    catch (cause) { setError(String(cause)) } finally { setBusy(false) }
  }

  async function saveBusiness() {
    if (!businessFile || !inspection || inspection.problems.length) return
    setBusy(true); setError('')
    try {
      const form = new FormData(); form.append('file', businessFile)
      await api<BusinessImport>('/api/business-data/imports', { method: 'POST', body: form })
      setBusinessImports(await api<BusinessImport[]>('/api/business-data/imports'))
      setBusinessFile(null); setInspection(null)
    } catch (cause) { setError(String(cause)) } finally { setBusy(false) }
  }

  async function extractMaterial() {
    if (!materialImage || !vision.model) return
    setBusy(true); setError('')
    try {
      const form = new FormData()
      form.append('file', materialImage)
      form.append('base_url', vision.base_url)
      form.append('model', vision.model)
      form.append('api_key', vision.api_key)
      const saved = await api<MaterialRecord>('/api/materials/images', { method: 'POST', body: form })
      setMaterial(saved)
      setMaterials(items => [{ id: saved.id, created_at: saved.created_at, filename: saved.filename, sha256: saved.sha256, model_id: saved.model_id }, ...items].slice(0, 50))
    } catch (cause) { setError(String(cause)) } finally { setBusy(false) }
  }

  async function loadMaterial(id: string) {
    setBusy(true); setError('')
    try { setMaterial(await api<MaterialRecord>(`/api/materials/images/${id}`)) }
    catch (cause) { setError(String(cause)) } finally { setBusy(false) }
  }

  const screened = result?.summary.variants.filter(item => item.expected_intent_score !== null).sort((a, b) => (b.expected_intent_score ?? 0) - (a.expected_intent_score ?? 0)) ?? []
  return <div className="shell">
    <aside className="sidebar">
      <div className="brand"><span className="brand-mark">M</span><div><strong>MarketBench</strong><small>营销方案实验台 · V0.1</small></div></div>
      <nav>
        <button className={tab === 'experiment' ? 'active' : ''} onClick={() => setTab('experiment')}>◈ <span>方案实验</span></button>
        <button className={tab === 'history' ? 'active' : ''} onClick={() => setTab('history')}>▤ <span>历史实验</span></button>
        <button className={tab === 'baseline' ? 'active' : ''} onClick={() => setTab('baseline')}>▥ <span>公开数据基线</span></button>
        <button className={tab === 'business' ? 'active' : ''} onClick={() => setTab('business')}>▧ <span>业务数据导入</span></button>
        <button className={tab === 'models' ? 'active' : ''} onClick={() => setTab('models')}>◫ <span>业务模型中心</span></button>
        <button className={tab === 'forecasts' ? 'active' : ''} onClick={() => setTab('forecasts')}>◩ <span>预测与回流</span></button>
        <button className={tab === 'materials' ? 'active' : ''} onClick={() => setTab('materials')}>▣ <span>商品图片解析</span></button>
        <button className={tab === 'pricing' ? 'active' : ''} onClick={() => setTab('pricing')}>¥ <span>优惠试算</span></button>
        <button className={tab === 'audience' ? 'active' : ''} onClick={() => setTab('audience')}>◉ <span>人群权重与抽样</span></button>
      </nav>
      <div className="sidebar-foot"><span className="dot" /> 探索性购买意向<br /><small>真实转化能力须经独立验证</small></div>
    </aside>
    <main className="content">
      <header><div><div className="eyebrow">MARKET INTELLIGENCE / 工作台</div><h1>{tab === 'experiment' ? '比较营销表达，观察消费反应' : tab === 'history' ? '历史实验' : tab === 'business' ? '业务数据导入' : tab === 'models' ? '训练和核对业务模型' : tab === 'forecasts' ? '冻结预测并回流结果' : tab === 'materials' ? '解析商品图片' : tab === 'pricing' ? '试算优惠到手价' : tab === 'audience' ? '校准消费者面板权重' : '公开数据基线'}</h1><p>{tab === 'experiment' ? '同一商品 · 同一消费者面板 · 各方案独立模拟' : tab === 'history' ? '读取已保存的输入、模型原始响应和计算结果。' : tab === 'business' ? '检查营销素材、可用时间和真实结果的配对记录。' : tab === 'models' ? '按实验、商品或时间留出，保存模型及分离预测和标签。' : tab === 'forecasts' ? '用已保存模型预测新方案，锁定文件并用后续结果独立复算。' : tab === 'materials' ? '保留原图和模型逐项证据，供人工核对。' : tab === 'pricing' ? '只依据已确认的资格和结构化规则计算。' : tab === 'audience' ? '用有来源的目标边际比例重加权当前面板。' : '用公开数据检验独立预测任务。'}</p></div><span className="status-pill">EXPLORATORY</span></header>
      {error && <div className="error">{error}</div>}
      {tab === 'baseline' && <section className="card">
        <h3>上传评测历史</h3>
        <p className="muted">每次上传保留原始文件、评测报告、数据划分与预处理版本。启用前的固定报告保留在原位置，可通过旧版报告接口读取；新上传不覆盖。</p>
        {benchmarkRuns.length ? benchmarkRuns.map(item => <div className="history-row" key={item.id}>
          <div><strong>{item.dataset_id} · {item.source_filename}</strong><small>{new Date(item.created_at).toLocaleString('zh-CN')} · {item.id}<br />来源 SHA-256 {item.source_sha256} · {item.split_version} · {item.preprocessing_version}</small></div>
          <div className="business-exports"><a href={`/api/benchmark-runs/${item.id}/files/source-original`} download>原文件</a><a href={`/api/benchmark-runs/${item.id}/files/evaluation.json`} download>报告</a><a href={`/api/benchmark-runs/${item.id}/files/manifest.json`} download>清单</a><a href={`/api/benchmark-runs/${item.id}/files/manifest.sha256`} download>哈希</a></div>
        </div>) : <p className="empty">还没有通过新版入口保存的上传评测。</p>}
      </section>}
      {tab === 'pricing' && <PromotionCalculator />}
      {tab === 'audience' && <section className="card"><div className="section-title"><span className="step">01</span><div><h2>目标人群边际校准</h2><p>输入来源、适用人群和每个分类字段的目标比例。算法在当前面板的属性组合上调整权重。</p></div></div><div className="notice">目标类别必须与当前面板完全一致；缺少属性或无法同时匹配的边际会被拒绝。来源与权重将随实验保存，输入的分布仍须核验。</div><label>边际配置 JSON<textarea rows={11} value={calibrationJson} onChange={e => { setCalibrationJson(e.target.value); setCalibrationResult(null) }} placeholder={'{"source":"调查名称与版本","population_scope":"目标人群及渠道","margins":{"segment":{"刚需换新":0.4,"价格敏感":0.4,"品质升级":0.2}},"attributes_by_persona":{}}'} /></label><div className="run-bar"><div><strong>校准当前 {personas.length} 位消费者</strong><span>多维边际使用迭代比例拟合；只在应用后改变方案实验权重。</span></div><button className="primary" disabled={busy || !calibrationJson.trim()} onClick={calibrateAudience}>{busy ? '计算中…' : '计算权重 →'}</button></div>{calibrationResult && <div className="results"><h3>校准预览</h3><p>来源：{calibrationResult.metadata.source} · 范围：{calibrationResult.metadata.population_scope}</p><p>最大边际误差 {fmt(calibrationResult.metadata.max_abs_margin_error, 8)} · 有效样本量 {fmt(calibrationResult.metadata.effective_sample_size, 2)}/{calibrationResult.personas.length} · 迭代 {calibrationResult.metadata.iterations} 次</p><div className="table-wrap"><table><thead><tr><th>消费者</th><th>人群</th><th>新权重</th><th>分类属性</th></tr></thead><tbody>{calibrationResult.personas.map(persona => <tr key={persona.id}><td>{persona.id}</td><td>{persona.segment}</td><td>{fmt(persona.weight, 4)}</td><td>{JSON.stringify(persona.attributes ?? {})}</td></tr>)}</tbody></table></div><button className="primary" onClick={applyCalibration}>应用到方案实验</button></div>}</section>}
      {tab === 'audience' && <section className="card">
        <div className="section-title"><span className="step">02</span><div><h2>消费者面板抽样</h2><p>按当前面板权重有放回抽样；相同来源、人数和种子得到相同面板。</p></div></div>
        <div className="grid two"><label>抽样人数（1～40）<input type="number" min="1" max="40" value={sampleCount} onChange={e => { setSampleCount(Number(e.target.value)); setSamplingResult(null) }} /></label><p className="muted">当前抽样种子 {seed}，可在方案实验的模型连接区修改。</p></div>
        <button className="subtle-button" disabled={busy || sampleCount < 1 || sampleCount > 40} onClick={sampleAudience}>{busy ? '抽样中…' : '预览抽样结果'}</button>
        {samplingResult && <div className="results"><p>来源面板 SHA-256：{samplingResult.metadata.source_panel_sha256}</p><div className="table-wrap"><table><thead><tr><th>抽样位置</th><th>来源消费者</th><th>人群</th><th>权重</th></tr></thead><tbody>{samplingResult.personas.map((persona, index) => <tr key={persona.id}><td>{persona.id}</td><td>{samplingResult.metadata.source_personas[samplingResult.metadata.selected_indices[index]].id}</td><td>{persona.segment}</td><td>{fmt(persona.weight, 4)}</td></tr>)}</tbody></table></div><button className="primary" onClick={applySampling}>应用到方案实验</button></div>}
      </section>}
      {tab === 'materials' && materials.length > 0 && <section className="card"><div className="section-title"><span className="step">↗</span><div><h2>最近解析</h2><p>读取本机保存的原图与模型结果。</p></div></div>{materials.map(item => <div className="history-row" key={item.id}><div><strong>{item.filename}</strong><small>{new Date(item.created_at).toLocaleString('zh-CN')} · {item.model_id} · {item.sha256}</small></div><button className="subtle-button" disabled={busy} onClick={() => loadMaterial(item.id)}>查看</button></div>)}</section>}
      {tab === 'experiment' && <>
        <section className="card"><div className="section-title"><span className="step">01</span><div><h2>商品与默认实际条件</h2><p>商品规格由所有方案共用；到手价和权益可在单个方案中另行设置。</p></div></div>
          <div className="grid two"><label>商品名称<input value={product.title} onChange={e => setProduct({ ...product, title: e.target.value })} /></label><label>品牌<input value={product.brand} onChange={e => setProduct({ ...product, brand: e.target.value })} placeholder="选填" /></label><label className="wide">商品描述<textarea value={product.description} onChange={e => setProduct({ ...product, description: e.target.value })} rows={2} /></label><label>实际到手价 · 元<input type="number" min="0" value={product.final_price} onChange={e => setProduct({ ...product, final_price: Number(e.target.value) })} /></label><label>真实权益与限制<input value={product.benefits} onChange={e => setProduct({ ...product, benefits: e.target.value })} /></label></div>
        </section>
        <section className="card"><div className="section-title"><span className="step">02</span><div><h2>营销方案</h2><p>至少两套；文案中的价格和权益应与该方案的实际条件一致。</p></div></div>
          <div className="variant-grid">{variants.map((variant, i) => <div className="variant" key={variant.id}><div className="variant-head"><span>方案 {variant.id}{variant.provenance === 'AI 草稿（已选用）' ? ' · AI 草稿' : ''}</span><button className="text-button" disabled={variants.length <= 2} onClick={() => setVariants(variants.filter((_, j) => j !== i))}>移除</button></div><label>方案名称<input value={variant.name} onChange={e => updateVariant(i, { name: e.target.value })} /></label><label>消费者看到的表达<textarea rows={4} value={variant.copy} onChange={e => updateVariant(i, { copy: e.target.value })} /></label><label className="offer-toggle"><input type="checkbox" checked={variant.offer != null} onChange={e => updateVariant(i, { offer: e.target.checked ? { final_price: product.final_price, benefits: product.benefits } : null })} />此方案使用不同的实际价格或权益</label>{variant.offer && <div className="grid two"><label>此方案实际到手价 · 元<input type="number" min="0" value={variant.offer.final_price} onChange={e => updateVariant(i, { offer: { ...variant.offer!, final_price: Number(e.target.value) } })} /></label><label>此方案真实权益与限制<input value={variant.offer.benefits} onChange={e => updateVariant(i, { offer: { ...variant.offer!, benefits: e.target.value } })} /></label></div>}</div>)}</div>
          <button className="subtle-button" disabled={variants.length >= 8} onClick={() => setVariants([...variants, { id: nextVariantId(variants), name: '新方案', copy: '' }])}>＋ 添加方案</button>
          <div className="notice"><strong>生成营销文案草稿</strong><p>使用上方商品事实和下方聊天模型生成不同表达角度。生成结果需核对价格、优惠资格及服务承诺；选用后可编辑，再与原方案一起运行探索性模拟。</p><div className="grid two"><label>草稿数量<input type="number" min="1" max={8 - variants.length} value={draftCount} onChange={e => setDraftCount(Number(e.target.value))} /></label><div className="run-bar"><button className="subtle-button" disabled={busy || !provider.chat_model || variants.length >= 8 || draftCount < 1} onClick={generateDrafts}>{busy ? '生成中…' : '生成草稿'}</button></div></div>{drafts?.productSnapshot === JSON.stringify(product) && drafts.result.variants.map((draft, index) => <div className="history-row" key={`${draft.name}-${index}`}><div><strong>{draft.name}</strong><small>{draft.copy}</small></div><button className="subtle-button" disabled={variants.length >= 8} onClick={() => useDraft(index)}>选用并编辑</button></div>)}{drafts?.productSnapshot === JSON.stringify(product) && <p className="muted">模型：{drafts.result.model_id} · 提示版本：{drafts.result.prompt_version} · 状态：模型草稿，待核对。{drafts.result.usage?.completion_tokens != null && `输出 Token ${drafts.result.usage.completion_tokens}。`}</p>}</div>
        </section>
        <section className="card"><div className="section-title"><span className="step">03</span><div><h2>消费者面板</h2><p>权重用于总体汇总；默认画像是示例假设。</p></div></div>
          <div className="persona-list">{personas.map((persona, i) => <div className="persona" key={persona.id}><div className="persona-top"><strong>{persona.id}</strong><input aria-label="人群" value={persona.segment} onChange={e => updatePersona(i, { segment: e.target.value })} /><button className="text-button" disabled={personas.length <= 1} onClick={() => editPanel(personas.filter((_, j) => j !== i))}>移除</button></div><div className="grid persona-fields"><label>购买需求<input value={persona.need} onChange={e => updatePersona(i, { need: e.target.value })} /></label><label>主要顾虑<input value={persona.concern} onChange={e => updatePersona(i, { concern: e.target.value })} /></label><label>预算 · 元<input type="number" min="0" value={persona.budget} onChange={e => updatePersona(i, { budget: Number(e.target.value) })} /></label><label>权重<input type="number" min="0" step="any" value={persona.weight} onChange={e => updatePersona(i, { weight: Number(e.target.value) })} /></label></div>{persona.attributes && Object.keys(persona.attributes).length > 0 && <p className="muted">分类属性：{JSON.stringify(persona.attributes)}</p>}</div>)}</div>
          {audienceCalibration && <p className="muted">权重来源：{audienceCalibration.source} · 适用范围：{audienceCalibration.population_scope} · 有效样本量 {fmt(audienceCalibration.effective_sample_size, 2)}</p>}
          {audienceSampling && <p className="muted">加权有放回抽样：种子 {audienceSampling.seed} · 来源 {audienceSampling.source_personas.length} 人 · 抽出 {audienceSampling.selected_indices.length} 人；原始面板及抽样序号随实验保存。</p>}
          <button className="subtle-button" disabled={personas.length >= 40} onClick={() => editPanel([...personas, { id: `p${Math.max(0, ...personas.map(p => Number(p.id.slice(1)) || 0)) + 1}`, segment: '自定义人群', need: '', budget: 3000, concern: '', weight: 1, provenance: '用户设定（探索性）' }])}>＋ 添加消费者</button>
        </section>
        <section className="card"><div className="section-title"><span className="step">04</span><div><h2>模型连接</h2><p>分别指定聊天与向量模型。密钥仅用于本次请求。</p></div></div>
          <div className="grid two"><label className="wide">聊天接口地址<input value={provider.base_url} onChange={e => setProvider({ ...provider, base_url: e.target.value })} placeholder="http://127.0.0.1:1234/v1" /></label><label>消费者聊天模型<input value={provider.chat_model} onChange={e => setProvider({ ...provider, chat_model: e.target.value })} placeholder="模型 ID" /></label><label>聊天 API Key<input type="password" value={provider.api_key} onChange={e => setProvider({ ...provider, api_key: e.target.value })} placeholder="本地服务可留空" /></label><label>Embedding 接口地址<input value={provider.embedding_base_url} onChange={e => setProvider({ ...provider, embedding_base_url: e.target.value })} placeholder="留空则使用聊天接口地址" /></label><label>Embedding 模型<input value={provider.embedding_model} onChange={e => setProvider({ ...provider, embedding_model: e.target.value })} placeholder="模型 ID" /></label><label>Embedding API Key<input type="password" value={provider.embedding_api_key} onChange={e => setProvider({ ...provider, embedding_api_key: e.target.value })} placeholder="同地址留空则复用聊天密钥" /></label><label>向量任务前缀<input value={provider.embedding_prefix} onChange={e => setProvider({ ...provider, embedding_prefix: e.target.value })} placeholder="例如 classification: （含末尾空格）" /></label><label>随机种子<input type="number" value={seed} onChange={e => { setSeed(Number(e.target.value)); setSamplingResult(null) }} /></label></div>
          <div className="grid three"><label>并发聊天调用<input type="number" min="1" max="8" value={provider.max_concurrency} onChange={e => setProvider({ ...provider, max_concurrency: Number(e.target.value) })} /></label><label>请求超时 · 秒<input type="number" min="1" max="600" value={provider.request_timeout_seconds} onChange={e => setProvider({ ...provider, request_timeout_seconds: Number(e.target.value) })} /></label><label>聊天调用预算 · 次<input type="number" min="1" value={provider.call_budget ?? ''} placeholder={`预计 ${personas.length * variants.length} 次`} onChange={e => setProvider({ ...provider, call_budget: e.target.value === '' ? null : Number(e.target.value) })} /></label></div>
          <p className="muted">本次预计 {personas.length * variants.length} 次聊天调用；有效回复另需一次向量批量调用。预算低于预计次数时不创建任务。</p>
        </section>
        <div className="run-bar"><div><strong>{activeRun ? `任务 ${activeRun.status === 'running' ? '运行中' : activeRun.status === 'interrupted' ? '已中断' : activeRun.status === 'failed' ? '失败' : activeRun.status === 'cancelled' ? '已取消' : '排队中'}` : '准备运行'}</strong><span>{activeRun ? `消费者调用 ${activeRun.completed}/${activeRun.total} 已保存 · 任务 ID ${activeRun.id}` : `${personas.length} 位消费者 × ${variants.length} 套方案 = ${personas.length * variants.length} 次聊天调用，另有一次批量向量计算`}</span></div><button className="primary" disabled={busy || !!activeRun && ['queued', 'running'].includes(activeRun.status) || !provider.chat_model || !provider.embedding_model} onClick={execute}>{busy ? '处理中…' : '运行方案实验 →'}</button></div>
        {activeRun && <div className="notice"><strong>运行状态：{activeRun.completed}/{activeRun.total} 条消费者响应已保存</strong>{activeRun.error && <p>{activeRun.error}</p>}{activeRun.status === 'running' && <p>模型调用进行中；取消会在当前请求结束并保存该响应后生效。</p>}{['queued', 'running'].includes(activeRun.status) && <button className="subtle-button" disabled={busy || activeRun.cancel_requested} onClick={cancelRun}>{activeRun.cancel_requested ? '取消中…' : '取消任务'}</button>}{['interrupted', 'failed'].includes(activeRun.status) && <button className="subtle-button" disabled={busy} onClick={resumeRun}>从已保存响应继续</button>}</div>}
        {result && <section className="results" id="results"><div className="results-heading"><div><span className="eyebrow">EXPERIMENT RESULT</span><h2>实验结果</h2><p>{result.input.product.title} · {new Date(result.created_at).toLocaleString('zh-CN')} · 完整配对 {result.summary.paired_persona_count}/{result.summary.total_persona_count} 人</p></div><button className="subtle-button" onClick={() => load(result.id, true)} disabled={busy}>重放 SSR 计算</button></div>
          {result.replayed_from && <div className="notice">已从保存的向量与原始反应重算 SSR 和汇总。本次新模型调用 0 次；核对 {result.replay_execution!.verified_cache_keys} 条响应键，历史未带键记录 {result.replay_execution!.historical_unkeyed_records} 条。</div>}
          <div className="notice">以下为探索性购买意向，不是点击率、支付转化率或增量成交预测。仅使用各方案均成功的消费者汇总。</div>
          {result.records.some(record => record.status === 'failed') && <div className="notice"><strong>失败子任务</strong><p>{result.records.filter(record => record.status === 'failed').length} 条消费者响应失败。可用原实验的模型配置只重跑这些记录；原失败尝试和成功记录保留。{result.prediction_lock || result.outcomes.length ? '实验已有锁定或真实结果，不能重跑。' : ''}</p><button className="subtle-button" disabled={busy || !!result.prediction_lock || result.outcomes.length > 0} onClick={retryFailed}>只重跑失败项</button></div>}
          {result.retry_count ? <p className="muted">失败项重跑 {result.retry_count} 次 · 最近一次 {result.last_retry_at ? new Date(result.last_retry_at).toLocaleString('zh-CN') : '—'}。</p> : null}
          {result.prediction_lock ? <p className="muted">预测快照已锁定：{new Date(result.prediction_lock.locked_at).toLocaleString('zh-CN')} · SHA-256 {result.prediction_lock.snapshot_sha256} · 当前快照{result.prediction_lock.matches_current_snapshot ? '匹配' : '不匹配'}。前瞻性仍须与外部投放时间及分组记录核对。</p> : <p className="muted"><button className="subtle-button" onClick={lockPrediction} disabled={busy || result.outcomes.length > 0}>锁定当前预测快照</button> 本地锁定记录可用于上线前留痕；已录入结果的实验不能补锁。</p>}
          {result.resource_usage && <p className="muted">模型用量：聊天 {result.resource_usage.chat_calls_succeeded}/{result.resource_usage.chat_calls_attempted} 次成功，累计耗时 {fmt(result.resource_usage.chat_latency_seconds, 1)} 秒；Embedding {result.resource_usage.embedding_calls} 次、{result.resource_usage.embedding_input_count} 条输入、耗时 {fmt(result.resource_usage.embedding_latency_seconds, 1)} 秒。{result.resource_usage.chat_usage_reported_calls > 0 && `聊天 Token（${result.resource_usage.chat_usage_reported_calls} 次报告）：输入 ${result.resource_usage.chat_prompt_tokens_reported.toLocaleString()}、输出 ${result.resource_usage.chat_completion_tokens_reported.toLocaleString()}。`}</p>}
          {result.cost && <p className="muted">模型计费金额：{result.cost.amount == null ? "接口未报告；实际请求量与 Token 用量见上方。" : `${result.cost.amount} ${result.cost.currency}`}</p>}
          {result.summary.paired_persona_count < result.summary.total_persona_count && result.summary.pairing_diagnostics && <div className="notice"><strong>配对覆盖检查</strong><p>完整配对权重占输入权重的 {fmt(result.summary.pairing_diagnostics.paired_weight_fraction * 100, 1)}%；缺失可能改变人群构成。</p><div className="table-wrap"><table><thead><tr><th>人群</th><th>完整配对人数</th><th>保留权重</th></tr></thead><tbody>{result.summary.pairing_diagnostics.by_segment.map(row => <tr key={row.segment}><td>{row.segment}</td><td>{row.paired_count}/{row.total_count}</td><td>{fmt(row.paired_weight_fraction * 100, 1)}%</td></tr>)}</tbody></table></div></div>}
          {screened.length > 0 && <div className="notice"><strong>方案初筛 · 探索性意向</strong><p>按本轮完整配对消费者的加权意向分数排列，供人工筛选。排序不代表真实点击或支付效果。</p><div className="table-wrap"><table><thead><tr><th>排序</th><th>方案</th><th>来源</th><th>意向分数</th><th>4–5 级占比</th></tr></thead><tbody>{screened.map((item, index) => <tr key={item.id}><td>{index + 1}</td><td>{item.name}</td><td>{result.input.variants.find(variant => variant.id === item.id)?.provenance ?? '用户输入'}</td><td>{fmt(item.expected_intent_score)}</td><td>{item.top_two_box_probability == null ? '—' : `${fmt(item.top_two_box_probability * 100, 1)}%`}</td></tr>)}</tbody></table></div></div>}
          <div className="result-grid">{result.summary.variants.map(v => <div className="result-card" key={v.id}><div className="variant-head"><span>方案 {v.id}</span><span>{v.valid_count} 条有效反应</span></div><h3>{v.name}</h3><p className="muted">实际到手价 {result.input.variants.find(item => item.id === v.id)?.offer?.final_price ?? result.input.product.final_price} 元 · 权益：{result.input.variants.find(item => item.id === v.id)?.offer?.benefits ?? result.input.product.benefits}</p><div className="big-number">{fmt(v.expected_intent_score)} <small>/ 5</small></div><div className="metric-label">加权平均购买意向</div><div className="bars">{v.intent_distribution?.map((value, i) => <div className="bar-row" key={i}><span>{i + 1} 级</span><div><i style={{ width: `${value * 100}%` }} /></div><b>{Math.round(value * 100)}%</b></div>) || '缺少完整配对样本'}</div><p className="top-two">4–5 级占比 {v.top_two_box_probability == null ? '—' : `${Math.round(v.top_two_box_probability * 100)}%`}</p><div className="barriers"><strong>常见购买障碍</strong><p>{v.barriers.length ? v.barriers.map(([text, count]) => `${text}（${count}）`).join(' · ') : '未记录'}</p></div></div>)}</div>
          <h3 className="subheading">逐人反应</h3><div className="response-list">{result.records.map((record, i) => <article key={i}><div><b>{record.persona_id}</b><span>方案 {record.variant_id}</span><span>{record.status === 'ok' ? record.response?.selected_action : '调用失败'}</span><strong>{record.ssr ? `${fmt(record.ssr.expected_intent_score)} / 5` : '—'}</strong></div><p>{record.response?.natural_response || record.error}</p>{record.response?.purchase_barriers.length ? <small>障碍：{record.response.purchase_barriers.join(' · ')}</small> : null}{record.attempts?.length ? <small>此前失败尝试 {record.attempts.length} 次：{record.attempts.map(attempt => attempt.error ?? attempt.status).join('；')}</small> : null}</article>)}</div>
          <div className="outcome-panel"><h3>关联真实结果</h3><p>按本次实验的素材快照和方案 ID 保存原始计数。录入后显示观测指标；用户提供的数据尚未独立核验。</p><div className="grid outcome-fields"><label>方案<select value={outcome.variant_id} onChange={e => setOutcome({ ...outcome, variant_id: e.target.value })}>{result.input.variants.map(v => <option key={v.id} value={v.id}>{v.id} · {v.name}</option>)}</select></label><label>数据来源<input value={outcome.data_source} onChange={e => setOutcome({ ...outcome, data_source: e.target.value })} placeholder="例如：活动后台导出" /></label><label>统计开始<input type="date" value={outcome.measurement_start} onChange={e => setOutcome({ ...outcome, measurement_start: e.target.value })} /></label><label>统计结束<input type="date" value={outcome.measurement_end} onChange={e => setOutcome({ ...outcome, measurement_end: e.target.value })} /></label><label>归因窗口<input value={outcome.attribution_window} onChange={e => setOutcome({ ...outcome, attribution_window: e.target.value })} /></label><label>曝光次数<input type="number" min="0" value={outcome.exposure_count} onChange={e => setOutcome({ ...outcome, exposure_count: Number(e.target.value) })} /></label><label>点击次数<input type="number" min="0" value={outcome.click_count} onChange={e => setOutcome({ ...outcome, click_count: Number(e.target.value) })} /></label><label>独立访客数<input type="number" min="0" value={outcome.unique_visitors} onChange={e => setOutcome({ ...outcome, unique_visitors: Number(e.target.value) })} /></label><label>支付用户数<input type="number" min="0" value={outcome.paid_users} onChange={e => setOutcome({ ...outcome, paid_users: Number(e.target.value) })} /></label></div><div className="grid two"><label>随机分配用户数 · 可选<input type="number" min="0" value={outcome.assigned_users ?? ''} onChange={e => setOutcome({ ...outcome, assigned_users: e.target.value === '' ? null : Number(e.target.value) })} /></label><label>分配单位 · 可选<input value={outcome.assignment_unit ?? ''} onChange={e => setOutcome({ ...outcome, assignment_unit: e.target.value || null })} placeholder="例如：用户" /></label></div><p className="muted">分配人数须与分配单位同时填写；分组与统计口径核验后再用于增量判断。</p><button className="subtle-button" onClick={saveOutcome} disabled={busy || !outcome.data_source || !outcome.measurement_start || !outcome.measurement_end}>保存真实结果</button>
            {result.outcomes.length > 0 && <div className="table-wrap"><table><thead><tr><th>方案</th><th>曝光</th><th>点击</th><th>CTR</th><th>独立访客</th><th>支付用户</th><th>支付 CVR</th><th>分配用户</th><th>支付/分配用户</th></tr></thead><tbody>{result.outcomes.map(row => <tr key={row.variant_id}><td>{row.variant_id}</td><td>{row.exposure_count}</td><td>{row.click_count}</td><td>{row.exposure_count ? `${fmt(row.click_count / row.exposure_count * 100)}%` : '—'}</td><td>{row.unique_visitors}</td><td>{row.paid_users}</td><td>{row.unique_visitors ? `${fmt(row.paid_users / row.unique_visitors * 100)}%` : '—'}</td><td>{row.assigned_users ?? '—'}</td><td>{row.assigned_users ? `${fmt(row.paid_users / row.assigned_users * 100)}%` : '—'}</td></tr>)}</tbody></table></div>}
            <OutcomeHistory key={result.id + ':' + outcome.variant_id} experimentId={result.id} variantId={outcome.variant_id} latestVersionId={result.outcomes.find(row => row.variant_id === outcome.variant_id)?.outcome_version_id} />
            {result.outcomes.length > 0 && <OutcomeAnalysis key={result.id} experimentId={result.id} versions={result.outcomes} />}
          </div>
          <div className="notice"><strong>导出本次模拟的事前 SSR 特征</strong><p>上传与本次模拟完全一致的新方案输入 CSV：同一商品，每方案一行，商品标题、描述、文案、到手价和权益须对应。权益按“优惠规则；服务权益”组合；统计开始日期须晚于特征生成日期。导出文件带实验 ID，可用于业务模型的特征导入或事前预测。SSR 表示模拟意向，成交效果仍需真实结果验证。</p><label className="upload">{simulationInputFile?.name ?? '选择新方案输入 CSV'}<input type="file" accept=".csv,text/csv" disabled={busy} onChange={event => setSimulationInputFile(event.target.files?.[0] ?? null)} /></label><button className="subtle-button" disabled={busy || !simulationInputFile} onClick={downloadSsrFeatures}>下载 SSR 特征 CSV</button></div>
          <div className="run-id">实验 ID：{result.id}</div>
        </section>}
      </>}
      {tab === 'materials' && <section className="card"><div className="section-title"><span className="step">01</span><div><h2>商品图片信息提取</h2><p>上传主图、海报或页面截图；模型列出可见事实及图片位置。</p></div></div><div className="notice">提取内容由视觉模型生成，尚未经人工核验；优惠资格和到手价仍须依据原始规则确认。</div><div className="grid two"><label className="wide">视觉模型接口地址<input value={vision.base_url} onChange={e => setVision({ ...vision, base_url: e.target.value })} placeholder="http://127.0.0.1:1234/v1" /></label><label>视觉模型 ID<input value={vision.model} onChange={e => setVision({ ...vision, model: e.target.value })} placeholder="支持图片的模型 ID" /></label><label>API Key<input type="password" value={vision.api_key} onChange={e => setVision({ ...vision, api_key: e.target.value })} placeholder="本地服务可留空" /></label></div><label className="upload">选择 PNG、JPEG 或 WebP 图片<input type="file" accept="image/png,image/jpeg,image/webp" disabled={busy} onChange={e => { setMaterialImage(e.target.files?.[0] ?? null); setMaterial(null) }} /></label><button className="primary" disabled={busy || !materialImage || !vision.model} onClick={extractMaterial}>{busy ? '解析中…' : '解析并保存原图'}</button>{material && <><p className="baseline-meta">{material.filename} · {material.width} × {material.height} · SHA-256 {material.sha256}</p><img style={{ maxWidth: '100%', maxHeight: 400, objectFit: 'contain' }} src={`/api/materials/images/${material.id}/raw`} alt="已保存的商品原图" /><div className="table-wrap"><table><thead><tr><th>字段</th><th>提取内容</th><th>图片证据</th><th>位置</th><th>类型</th></tr></thead><tbody>{material.extraction.items.map((item, index) => <tr key={`${item.field_name}-${index}`}><td>{item.field_name}</td><td>{item.value}</td><td>{item.evidence_text || '—'}</td><td>{item.region}</td><td>{item.source_kind === 'visible_text' ? '可见文字' : '视觉推断'}</td></tr>)}</tbody></table></div><p className="muted">解析 ID：{material.id} · 模型 {material.model_id} · 提示版本 {material.prompt_version} · 状态：模型生成，待人工核验。</p></>}</section>}
      {tab === 'history' && <><section className="card"><div className="section-title"><span className="step">↗</span><div><h2>未完成任务</h2><p>最近 50 条；中断或失败的任务可读取已保存进度，并用原模型配置继续。</p></div></div>{runHistory.length ? runHistory.map(item => <div className="history-row" key={item.id}><div><strong>{item.product} · {runStatusLabel[item.status]}</strong><small>{new Date(item.created_at).toLocaleString('zh-CN')} · {item.completed}/{item.total} 已保存 · {item.id}</small></div><button className="subtle-button" disabled={busy} onClick={() => openRun(item.id)}>查看任务</button></div>) : <p className="empty">没有未完成任务。</p>}</section><section className="card"><div className="section-title"><span className="step">↗</span><div><h2>已保存实验</h2><p>最近 50 次，结果与原始模型响应保存在本机 SQLite。</p></div></div>{past.length ? past.map(item => <div className="history-row" key={item.id}><div><strong>{item.product}</strong><small>{new Date(item.created_at).toLocaleString('zh-CN')} · {item.id}</small></div><button className="subtle-button" onClick={() => load(item.id)}>查看</button></div>) : <p className="empty">还没有实验记录。</p>}</section></>}
      {tab === 'baseline' && <><ResearchResults /><section className="card"><div className="section-title"><span className="step">01</span><div><h2>UCI 购物会话购买预测</h2><p>上传官方 CSV，比较训练集历史频率、Logistic Regression、Platt 校准与 CatBoost。</p></div></div><div className="notice">使用会话入口可用的字段；不使用 PageValues、页面浏览计数或时长。校准只在训练分区内交叉拟合，留出集仅评测。</div><label className="upload">选择 online_shoppers_intention.csv<input type="file" accept=".csv" disabled={busy} onChange={e => e.target.files?.[0] && upload(e.target.files[0])} /></label>{baseline?.rows && <><p className="baseline-meta">{baseline.rows.toLocaleString()} 行 · 留出集 {baseline.test_rows?.toLocaleString()} 行 · 探索性评测</p><div className="table-wrap"><table><thead><tr><th>方法</th><th>Log Loss ↓</th><th>Brier ↓</th><th>ROC AUC ↑</th><th>ECE ↓</th></tr></thead><tbody>{[['训练集历史频率', baseline.historical_frequency], ['Logistic Regression', baseline.logistic_regression], ['Logistic + Platt', baseline.logistic_platt_cv5], ['CatBoost', baseline.catboost]].filter(([, scores]) => scores).map(([name, scores]) => { const s = scores as BaselineScores; return <tr key={name as string}><td>{name as string}</td><td>{fmt(s.log_loss, 4)}</td><td>{fmt(s.brier_score, 4)}</td><td>{fmt(s.roc_auc, 4)}</td><td>{fmt(s.ece_10_bins, 4)}</td></tr> })}</tbody></table></div>{baseline.catboost_vs_logistic_log_loss_gain && <p className="muted">CatBoost 相对 Logistic 的 Log Loss 改善 {fmt(baseline.catboost_vs_logistic_log_loss_gain.estimate, 5)}；配对 95% 区间 [{baseline.catboost_vs_logistic_log_loss_gain.paired_bootstrap_95pct_interval.map(value => fmt(value, 5)).join(', ')}]。</p>}<p className="muted">{baseline.scope}</p></>}</section>
        <section className="card"><div className="section-title"><span className="step">02</span><div><h2>Upworthy 标题 A/B 排序</h2><p>同图标题配对；原始实验及重复标题隔离训练与测试。</p></div></div><div className="notice">使用官方探索集。排除创建日期缺失及官方提示可能存在随机分配问题的时段；比较的是观测点击率排序，不代表中国电商购买预测。</div><label className="upload">选择 Upworthy exploratory packages CSV<input type="file" accept=".csv" disabled={busy} onChange={e => e.target.files?.[0] && uploadCreative(e.target.files[0])} /></label>{creativeBaseline?.dataset_quality && creativeBaseline.split && creativeBaseline.baselines && <><p className="baseline-meta">原始实验 {creativeBaseline.dataset_quality.source_tests.toLocaleString()} 组 · 同图配对 {creativeBaseline.dataset_quality.paired_tests_same_image.toLocaleString()} 组 · 留出 {creativeBaseline.split.test_pairs} 组</p><div className="table-wrap"><table><thead><tr><th>方法</th><th>观测胜者准确率 ↑</th><th>平均观测决策损失 · 百分点 ↓</th></tr></thead><tbody>{[['随机选择期望', creativeBaseline.baselines.random_expected], ['较短标题', creativeBaseline.baselines.shorter_headline], ['成对 TF-IDF + Logistic', creativeBaseline.baselines.pairwise_tfidf_logistic]].map(([name, value]) => { const row = value as NonNullable<CreativeBaseline['baselines']>[string]; return <tr key={name as string}><td>{name as string}</td><td>{row.observed_pair_accuracy == null ? '—' : `${fmt(row.observed_pair_accuracy * 100, 1)}%`}</td><td>{fmt(row.macro_observed_regret_percentage_points, 4)}</td></tr> })}</tbody></table></div><p className="muted">{creativeBaseline.test_pairs_with_uncertain_observed_winner} 组留出实验的观测胜负未超过约 1.96 倍标准误；结果保持探索性。{creativeBaseline.scope}</p></>}</section>
        <section className="card"><div className="section-title"><span className="step">03</span><div><h2>Hillstrom 邮件实验增量</h2><p>随机分配的消费者；评估固定策略与个性化策略的支付表现。</p></div></div><div className="notice">只用发送邮件前的历史客户属性。使用独立留出集和双重稳健策略价值估计；业务最小有效改善阈值尚未设定。</div><label className="upload">选择 hillstorm_no_indices.csv.gz<input type="file" accept=".gz,.csv" disabled={busy} onChange={e => e.target.files?.[0] && uploadUplift(e.target.files[0])} /></label>{upliftBaseline?.rows && upliftBaseline.test_arm_observed_rates && upliftBaseline.policy_values && <><p className="baseline-meta">{upliftBaseline.rows.toLocaleString()} 位消费者 · 留出 {upliftBaseline.split?.test_rows.toLocaleString()} 位 · 训练集所选固定方案：{upliftBaseline.best_fixed_arm_selected_on_train}</p><div className="table-wrap"><table><thead><tr><th>留出组</th><th>人数</th><th>支付用户</th><th>观测支付率</th></tr></thead><tbody>{Object.entries(upliftBaseline.test_arm_observed_rates).map(([name, row]) => <tr key={name}><td>{name}</td><td>{row.users}</td><td>{row.paid_users}</td><td>{fmt(row.conversion_rate * 100, 3)}%</td></tr>)}</tbody></table></div><div className="table-wrap"><table><thead><tr><th>策略</th><th>双重稳健支付率估计</th></tr></thead><tbody>{[['不发邮件', upliftBaseline.policy_values.no_email], ['训练集最优固定方案', upliftBaseline.policy_values.best_fixed_email_or_control_from_train], ['个性化 T-Learner', upliftBaseline.policy_values.personalized_t_learner]].map(([name, value]) => <tr key={name as string}><td>{name as string}</td><td>{fmt((value as { doubly_robust_conversion_rate: number }).doubly_robust_conversion_rate * 100, 3)}%</td></tr>)}</tbody></table></div><p className="muted">个性化相对固定方案的 95% Bootstrap 区间：{upliftBaseline.personalized_minus_best_fixed_95pct_bootstrap_interval_percentage_points?.map(v => fmt(v, 3)).join(' ～ ')} 个百分点。{upliftBaseline.scope}</p></>}{hillstromRct?.rows && hillstromRct.effects_vs_no_email && <><p className="baseline-meta">全量原文件三组随机实验复核：{hillstromRct.rows.toLocaleString()} 人（对比未发送邮件组，独立组正态 95% 区间）</p><div className="table-wrap"><table><thead><tr><th>邮件组</th><th>访问率差值（百分点）</th><th>购买率差值（百分点）</th><th>人均消费差值（美元）</th></tr></thead><tbody>{Object.entries(hillstromRct.effects_vs_no_email).map(([arm, eff]) => <tr key={arm}><td>{arm}</td><td>+{fmt(eff.visit.difference * 100, 2)} [{fmt(eff.visit.normal_95pct_interval[0] * 100, 2)}, {fmt(eff.visit.normal_95pct_interval[1] * 100, 2)}]</td><td>+{fmt(eff.conversion.difference * 100, 3)} [{fmt(eff.conversion.normal_95pct_interval[0] * 100, 3)}, {fmt(eff.conversion.normal_95pct_interval[1] * 100, 3)}]</td><td>+{fmt(eff.spend.difference, 3)} [{fmt(eff.spend.normal_95pct_interval[0], 3)}, {fmt(eff.spend.normal_95pct_interval[1], 3)}]</td></tr>)}</tbody></table></div><p className="muted">{hillstromRct.scope}</p></>}</section>
        <section className="card"><div className="section-title"><span className="step">04</span><div><h2>淘宝调查：真人购买意向与点击</h2><p>按推荐商品隔离训练与留出用户，比较历史点击率、自报意向和九项问卷量表。</p></div></div><div className="notice">自报意向是调查答案，并非 SSR；原始 Purchased 合并购买与加购，正例稀少，只做描述性统计。数据限研究用途。</div><label className="upload">选择 umap2020_TSD_Wang.csv<input type="file" accept=".csv" disabled={busy} onChange={e => e.target.files?.[0] && uploadIntent(e.target.files[0])} /></label>{intentBaseline?.rows && intentBaseline.baselines && <><p className="baseline-meta">{intentBaseline.rows.toLocaleString()} 位用户 · 点击 {intentBaseline.clicked_count} 人 · 购买或加购 {intentBaseline.purchased_or_cart_count} 人 · 留出 {intentBaseline.split?.test_rows.toLocaleString()} 人</p><div className="table-wrap"><table><thead><tr><th>点击预测方法</th><th>Log Loss ↓</th><th>Brier ↓</th><th>ROC AUC ↑</th><th>AP ↑</th></tr></thead><tbody>{[['训练集点击率', intentBaseline.baselines.historical_click_frequency], ['五级购买意向', intentBaseline.baselines.human_purchase_intention_logistic], ['九项问卷量表', intentBaseline.baselines.all_nine_survey_items_logistic]].map(([name, value]) => { const scores = value as NonNullable<IntentBaseline['baselines']>[string]; return <tr key={name as string}><td>{name as string}</td><td>{fmt(scores.log_loss, 4)}</td><td>{fmt(scores.brier_score, 4)}</td><td>{fmt(scores.roc_auc, 4)}</td><td>{fmt(scores.average_precision, 4)}</td></tr> })}</tbody></table></div><p className="muted">{intentBaseline.scope}</p></>}</section>
        <section className="card"><div className="section-title"><span className="step">05</span><div><h2>Twin-2K-500 真人重测基线</h2><p>按参与者隔离训练与留出，比较训练人群题目众数和本人早期同题回答。</p></div></div><div className="notice">选择题的真人重测参照；商品购买题的本机模型画像对照见本页上方。请将官方 wave1_3_response.csv、wave4_response.csv、question_catalog.json 打包为 ZIP 上传。</div><label className="upload">选择 Twin 三文件 ZIP<input type="file" accept=".zip" disabled={busy} onChange={e => e.target.files?.[0] && uploadPersona(e.target.files[0])} /></label>{personaBaseline?.participants && personaBaseline.baselines && <><p className="baseline-meta">{personaBaseline.participants.toLocaleString()} 位参与者 · 留出 {personaBaseline.split?.test_participants} 位 · {personaBaseline.eligible_choice_columns} 个可重测题列 · {personaBaseline.test_answer_cells?.toLocaleString()} 个留出答案</p><div className="table-wrap"><table><thead><tr><th>方法</th><th>参与者平均准确率 ↑</th><th>题目平均准确率 ↑</th><th>答案整体准确率 ↑</th></tr></thead><tbody>{[['训练人群题目众数', personaBaseline.baselines.training_population_question_mode], ['本人早期同题回答', personaBaseline.baselines.own_earlier_answer]].map(([name, value]) => { const scores = value as NonNullable<PersonaBaseline['baselines']>[string]; return <tr key={name as string}><td>{name as string}</td><td>{fmt(scores.participant_macro_accuracy * 100, 2)}%</td><td>{fmt(scores.question_macro_accuracy * 100, 2)}%</td><td>{fmt(scores.answer_micro_accuracy * 100, 2)}%</td></tr> })}</tbody></table></div><p className="muted">{personaBaseline.scope}</p></>}</section></>}
      {tab === 'baseline' && <section className="card">
        <div className="section-title"><span className="step">06</span><div><h2>OPeRA 下一步购物行为</h2><p>官方筛选动作按会话划分训练和测试，比较历史频率与一阶行为转移。</p></div></div>
        {behaviorBaseline?.test_actions && behaviorBaseline.historical_frequency && behaviorBaseline.first_order_transition ? <>
          <p className="baseline-meta">训练 {behaviorBaseline.split?.train_sessions} 会话 · 测试 {behaviorBaseline.split?.test_sessions} 会话、{behaviorBaseline.test_actions} 动作 · 跨分区同一用户 {behaviorBaseline.split?.user_overlap} 位</p>
          <div className="table-wrap"><table><thead><tr><th>方法</th><th>下一步 Log Loss ↓</th><th>Top-1 准确率 ↑</th></tr></thead><tbody>
            <tr><td>训练集历史频率</td><td>{fmt(behaviorBaseline.historical_frequency.log_loss, 4)}</td><td>{fmt(behaviorBaseline.historical_frequency.top1_accuracy * 100, 1)}%</td></tr>
            <tr><td>一阶行为转移</td><td>{fmt(behaviorBaseline.first_order_transition.log_loss, 4)}</td><td>{fmt(behaviorBaseline.first_order_transition.top1_accuracy * 100, 1)}%</td></tr>
          </tbody></table></div>
          <p className="muted">Log Loss 改善 {fmt(behaviorBaseline.transition_minus_frequency_log_loss_gain, 4)}；按会话重抽样的 95% 区间 [{behaviorBaseline.gain_95pct_session_bootstrap_interval?.map(value => fmt(value, 4)).join(', ')}]。purchase 类别含加购意向点击，不是支付成交。{behaviorBaseline.scope}</p>
        </> : <p className="muted">本机还没有 OPeRA 多文件评测报告。按数据注册表中的固定版本与哈希获取七个 Parquet 文件后，运行本地评测命令。</p>}
      </section>}
      {tab === 'baseline' && <section className="card">
        <div className="section-title"><span className="step">07</span><div><h2>REES46 浏览后购买事件</h2><p>使用电子与家电事件原文件，按时间留出比较历史购买率与商品条件 Logistic。</p></div></div>
        <div className="notice">每行是一次访问中某商品的首次浏览；目标是该访问内随后发生同商品 purchase 事件。数据没有完整页面素材或支付凭证。</div>
        <label className="upload">选择官方 electronics-events.csv.gz<input type="file" accept=".gz" disabled={busy} onChange={e => e.target.files?.[0] && uploadRees46(e.target.files[0])} /></label>
        {rees46Baseline?.split && rees46Baseline.historical_frequency && rees46Baseline.product_context_logistic && <>
          <p className="baseline-meta">训练 {rees46Baseline.split.train_rows.toLocaleString()} 行、{rees46Baseline.split.train_purchase_events.toLocaleString()} 次购买事件 · 留出 {rees46Baseline.split.test_rows.toLocaleString()} 行、{rees46Baseline.split.test_purchase_events.toLocaleString()} 次购买事件</p>
          <div className="table-wrap"><table><thead><tr><th>方法</th><th>Log Loss ↓</th><th>Brier ↓</th><th>ROC AUC ↑</th></tr></thead><tbody>
            <tr><td>训练集历史购买率</td><td>{fmt(rees46Baseline.historical_frequency.log_loss, 4)}</td><td>{fmt(rees46Baseline.historical_frequency.brier_score, 4)}</td><td>{fmt(rees46Baseline.historical_frequency.roc_auc, 4)}</td></tr>
            <tr><td>品类、品牌与价格 Logistic</td><td>{fmt(rees46Baseline.product_context_logistic.log_loss, 4)}</td><td>{fmt(rees46Baseline.product_context_logistic.brier_score, 4)}</td><td>{fmt(rees46Baseline.product_context_logistic.roc_auc, 4)}</td></tr>
          </tbody></table></div>
          <p className="muted">Log Loss 改善 {fmt(rees46Baseline.log_loss_gain, 5)}；按用户重抽样的 95% 区间 [{rees46Baseline.gain_95pct_user_bootstrap_interval?.map(value => fmt(value, 5)).join(', ')}]。家电类留出 {rees46Baseline.appliance_test?.rows.toLocaleString()} 行、{rees46Baseline.appliance_test?.purchase_events} 次购买事件。</p>
          {rees46NewSku?.new_sku && <p className="muted">未见 SKU 事后诊断：{rees46NewSku.new_sku.distinct_skus.toLocaleString()} 款、{rees46NewSku.new_sku.rows.toLocaleString()} 次首次浏览、{rees46NewSku.new_sku.purchase_events} 次购买事件；Log Loss {fmt(rees46NewSku.new_sku.historical_frequency.log_loss, 5)} → {fmt(rees46NewSku.new_sku.product_context_logistic.log_loss, 5)}，改善区间 [{rees46NewSku.new_sku.gain_95pct_user_bootstrap_interval.map(value => fmt(value, 5)).join(', ')}]。该分群的 10 桶 ECE 未改善。</p>}
          <p className="muted">原文件时间：{rees46Baseline.quality?.observed_start_utc.slice(0, 10)} 至 {rees46Baseline.quality?.observed_end_utc.slice(0, 10)}；缺少会话 ID 的 {rees46Baseline.quality?.missing_session_rows_excluded} 行未进入评测。{rees46Baseline.scope}</p>
        </>}
      </section>}
      {tab === 'baseline' && <section className="card">
        <div className="section-title"><span className="step">08</span><div><h2>84.51° completejourney 优惠券触达购买</h2><p>Type B/C 优惠活动—家庭收件关系按活动时间留出，比较历史购买率与活动前 90 天特征 Logistic。</p></div></div>
        {completeJourneyBaseline?.split && completeJourneyBaseline.historical_rate && completeJourneyBaseline.pre_campaign_logistic ? <>
          <p className="baseline-meta">训练 {completeJourneyBaseline.split.train_campaigns.length} 活动（{completeJourneyBaseline.split.train_rows.toLocaleString()} 行、{completeJourneyBaseline.split.train_positive} 正例） · 留出 {completeJourneyBaseline.split.test_campaigns.length} 活动（{completeJourneyBaseline.split.test_rows.toLocaleString()} 行、{completeJourneyBaseline.split.test_positive} 正例） · 跨期重复家庭 {completeJourneyBaseline.split.household_overlap} 户</p>
          <div className="table-wrap"><table><thead><tr><th>方法</th><th>Log Loss ↓</th><th>Brier ↓</th><th>ROC AUC ↑</th></tr></thead><tbody>
            <tr><td>训练集历史购买率</td><td>{fmt(completeJourneyBaseline.historical_rate.log_loss, 4)}</td><td>{fmt(completeJourneyBaseline.historical_rate.brier_score, 4)}</td><td>{fmt(completeJourneyBaseline.historical_rate.roc_auc, 4)}</td></tr>
            <tr><td>活动前 90 天特征 Logistic</td><td>{fmt(completeJourneyBaseline.pre_campaign_logistic.log_loss, 4)}</td><td>{fmt(completeJourneyBaseline.pre_campaign_logistic.brier_score, 4)}</td><td>{fmt(completeJourneyBaseline.pre_campaign_logistic.roc_auc, 4)}</td></tr>
          </tbody></table></div>
          <p className="muted">跨训练与测试存在重复家庭且测试活动数较少，不作独立样本显著性或因果 Lift 解释。{completeJourneyBaseline.scope}</p>
        </> : <p className="muted">本机还没有 completejourney 评测报告。按数据注册表运行 `python -m marketbench.completejourney` 生成。</p>}
      </section>}
      {tab === 'business' && <section className="card"><div className="section-title"><span className="step">01</span><div><h2>营销素材与结果配对导入</h2><p>一行对应一个案例、方案、人群和统计窗口。先检查，全部通过后写入本地数据库。</p></div></div><p className="muted">CSV 字段模板见 README。导入记录标记为用户提供；不会自动赋予真实实验或预测验证状态。</p><label className="upload">选择业务文件<input type="file" accept=".csv,.xlsx,.json,.parquet" disabled={busy} onChange={e => e.target.files?.[0] && inspectBusiness(e.target.files[0])} /></label>{inspection && <><div className="notice">文件 SHA-256：{inspection.sha256}<br />共 {inspection.source_rows} 行，有效 {inspection.valid_rows} 行，问题 {inspection.problems.length} 行。</div><p className="muted">{inspection.quality.campaign_count} 个案例 · {inspection.quality.sku_count} 个商品 · {inspection.quality.material_version_count} 个素材版本 · {inspection.quality.groups_with_multiple_variants} 个多方案组 · {inspection.quality.groups_with_one_variant} 个单方案组 · {inspection.quality.assigned_rows} 行含随机分配人数</p><p className="muted">逐行计数合计：曝光 {inspection.quality.row_count_totals.exposure_count}、点击 {inspection.quality.row_count_totals.click_count}、独立访客 {inspection.quality.row_count_totals.unique_visitors}、支付用户 {inspection.quality.row_count_totals.paid_users}。{inspection.quality.aggregation_note}</p></>}{inspection?.problems.map(problem => <p className="error" key={problem.line}>第 {problem.line} 行：{problem.error}</p>)}{inspection && <button className="primary" disabled={busy || inspection.problems.length > 0} onClick={saveBusiness}>保存 {inspection.valid_rows} 行</button>}<h3 className="subheading">已导入批次</h3>{businessImports.length ? businessImports.map(item => <div className="history-row" key={item.sha256}><div><strong>{item.filename}</strong><small>{item.row_count} 行 · {new Date(item.imported_at).toLocaleString('zh-CN')} · {item.sha256}</small></div></div>) : <p className="empty">还没有业务数据。</p>}</section>}
      {tab === 'business' && inspection && inspection.quality.segment_count > 0 && <section className="card"><p className="muted">已识别 {inspection.quality.segment_count} 个分群；重复行与多方案配对均按分群分别检查。</p></section>}
      {tab === 'business' && inspection && Object.values(inspection.quality.optional_outcome_coverage).some(count => count > 0) && <section className="card"><h3>扩展结果字段</h3><p className="muted">仅在每行都有值时展示全批次合计；金额按原文件币种保存，多币种批次不合并金额。币种：{inspection.quality.currency_codes.join('、') || '未填写'}。</p><div className="table-wrap"><table><thead><tr><th>字段</th><th>有值行数</th><th>全批次合计</th></tr></thead><tbody>{Object.entries(inspection.quality.optional_outcome_coverage).map(([field, count]) => <tr key={field}><td>{optionalOutcomeLabels[field]}</td><td>{count} / {inspection.valid_rows}</td><td>{inspection.quality.complete_optional_outcome_totals[field] ?? '—'}</td></tr>)}</tbody></table></div></section>}
      {tab === 'business' && <BusinessEvaluation imports={businessImports} />}
      {tab === 'models' && <BusinessModels imports={businessImports} />}
      {tab === 'forecasts' && <BusinessForecasts onBusinessImport={() => api<BusinessImport[]>('/api/business-data/imports').then(setBusinessImports).catch(cause => setError(String(cause)))} />}
    </main>
  </div>
}
