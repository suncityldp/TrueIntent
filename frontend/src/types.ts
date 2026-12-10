export type Product = {
  title: string
  brand: string
  description: string
  final_price: number
  benefits: string
  image_material_id?: string | null
}

export type OfferFacts = {
  final_price: number
  benefits: string
}

export type BusinessContext = {
  campaign_id: string
  experiment_id: string
  sku_id: string
  material_version: string
  audience_id: string
}

export type Variant = {
  id: string
  name: string
  copy: string
  provenance?: '用户输入' | 'AI 草稿（已选用）'
  offer?: OfferFacts | null
  image_material_id?: string | null
}

export type DraftFactCheck = {
  status: 'passed' | 'needs_review'
  warnings: string[]
}

export type GeneratedDraft = {
  name: string
  copy: string
}

export type GenerationResult = {
  variants: GeneratedDraft[]
  fact_checks?: DraftFactCheck[]
  status: 'model_generated_unverified'
  model_id: string
  prompt_version: string
  usage?: { prompt_tokens?: number; completion_tokens?: number }
}

export type AnchorVersion =
  | 'zh-v0.1'
  | 'zh-v0.2'
  | 'ecommerce_zh_v2'
  | 'content_click_zh_v1'
  | 'saas_trial_zh_v1'
  | 'event_signup_zh_v1'
  | 'resume_interview_zh_v1'

export type AnchorPack = {
  id: AnchorVersion
  name: string
  scenario: string
  measurement_target: string
  description: string
  anchor_set_count: number
}

export type CommitteeEndpoint = {
  base_url: string
  chat_model: string
  api_key: string
  temperature?: number | null
  label?: string
}

export type ProviderConfig = {
  base_url: string
  chat_model: string
  embedding_model: string
  api_key: string
  embedding_base_url: string
  embedding_api_key: string
  embedding_prefix: string
  temperature: number
  max_concurrency: number
  request_timeout_seconds: number
  call_budget: number | null
  use_cache?: boolean
  scoring_mode?: 'auto' | 'ssr' | 'direct_likert'
  enable_vision?: boolean
  committee_chat_models?: string[]
  committee_endpoints?: CommitteeEndpoint[]
}

export type PersonaValidationIssue = {
  severity: 'error' | 'warning'
  persona_id: string | null
  code: string
  message: string
  suggestion: string
}

export type PersonaValidation = {
  health_score: number
  status: 'healthy' | 'needs_attention' | 'high_risk'
  issue_count: number
  issues: PersonaValidationIssue[]
  metrics: {
    persona_count: number
    unique_segments: number
    budget_min: number
    budget_max: number
    kish_effective_sample_size: number
    duplicate_pairs: number
  }
}

export type PersonaGenerateResult = {
  source: 'llm' | 'offline_template'
  domain?: string
  model_id?: string
  cache_hit?: boolean
  reference_price: number
  personas: Persona[]
  validation: PersonaValidation
}

export type PanelUncertainty = {
  interpretation_version?: 1
  paired_persona_count: number
  kish_effective_sample_size: number
  equivalent_human_sample_size: number
  assumed_intra_model_correlation: number
  rho_source?: 'exploratory_variance_bound' | 'conservative_default' | 'manual_override'
  rho_calibrated_pairs?: number
  top_pair: {
    leader_id: string
    leader_name: string
    runner_up_id: string
    runner_up_name: string
  } | null
  paired_delta: number | null
  paired_se: number | null
  ci95_low: number | null
  ci95_high: number | null
  mde_80_power: number | null
  confidence_level: 'high_separation' | 'moderate_signal' | 'noisy_indeterminate' | 'insufficient_sample'
  verdict_text: string
}

export type CommitteeMemberSummary = {
  chat_model: string
  label?: string
  base_url?: string
  paired_persona_count: number
  leader_variant_id: string | null
  leader_variant_name: string | null
  leader_score: number | null
  top_delta: number | null
  variant_scores: Record<string, number | null>
  chat_cache_hits: number
}

export type CommitteeReport = {
  model_count: number
  models: string[]
  consensus_status: 'high_consensus' | 'mixed' | 'conflict' | 'insufficient'
  agreement_rate: number
  majority_winner_id: string | null
  winner_votes: Record<string, number>
  per_model: CommitteeMemberSummary[]
  consensus_summary: string
}

export type FollowupItem = {
  persona_id: string
  segment: string
  previous_score: number | null
  previous_action: string | null
  previous_barriers: string[]
  followup_score: number | null
  delta: number | null
  reconsidered: boolean
  cache_hit: boolean
  followup_response: {
    natural_response: string
    selected_action: string
    purchase_barriers: string[]
    recognized_benefits: string[]
  }
}

export type FollowupRecord = {
  id: string
  experiment_id: string
  created_at: string
  variant_id: string
  variant_name: string
  question: string
  chat_model: string
  scoring_mode: string
  probed_count: number
  reconsidered_count: number
  mean_delta: number | null
  items: FollowupItem[]
}

export type DiscoveredEndpoint = {
  label: string
  base_url: string
  reachable: boolean
  models: string[]
  chat_models: string[]
  embedding_models: string[]
  suggested_chat_model?: string
  suggested_embedding_model?: string
  suggested_embedding_prefix?: string
  embedding_warning?: string
  error?: string
}

export type Persona = {
  id: string
  segment: string
  need: string
  budget: number
  concern: string
  weight: number
  provenance: string
  attributes?: Record<string, string>
}

export type AudienceCalibration = {
  source: string
  population_scope: string
  margins: Record<string, Record<string, number>>
  algorithm_version: string
  iterations: number
  max_abs_margin_error: number
  effective_sample_size: number
  verification_status: string
}

export type CalibrationResult = {
  personas: Persona[]
  metadata: AudienceCalibration
  achieved_margins: Record<string, Record<string, number>>
}

export type AudienceSampling = {
  algorithm_version: 'weighted-bootstrap-v1'
  seed: number
  source_personas: Persona[]
  source_calibration: AudienceCalibration | null
  source_panel_sha256: string
  selected_indices: number[]
}

export type SamplingResult = {
  personas: Persona[]
  metadata: AudienceSampling
}

export type Outcome = {
  variant_id: string
  data_source: string
  measurement_start: string
  measurement_end: string
  attribution_window: string
  exposure_count: number
  click_count: number
  unique_visitors: number
  paid_users: number
  assigned_users: number | null
  assignment_unit: string | null
  verification_status?: string
  outcome_version_id?: string
}

export type PredictionLock = {
  locked_at: string
  snapshot_sha256: string
  matches_current_snapshot: boolean
}

export type SsrDiagnostics = {
  status: 'healthy' | 'degraded_embedding_separation' | 'direct_likert_mode'
  anchor_set_count: number
  embedding_dim: number
  mean_polar_cosine_l1_l5: number
  max_polar_cosine_l1_l5: number
  ordinal_monotonicity_rate: number
  response_count: number
  mean_similarity_spread: number | null
  mean_anchor_set_disagreement: number | null
  health_flags: string[]
  note?: string
}

export type PairwiseSummary = {
  protocol: string
  dual_pass_counterbalanced: boolean
  variants: string[]
  executed_personas: number
  total_personas: number
  win_rate_by_variant: Record<string, number>
  neither_or_tie_rate: number
  net_win_delta_a_minus_b: number | null
  position_bias_audit?: {
    raw_jia_votes: number
    raw_yi_votes: number
    raw_neither_votes: number
    jia_share_among_decided: number | null
    two_sided_binomial_p_value: number
    position_bias_alert: boolean
  }
}

export type ExperimentResult = {
  id: string
  created_at: string
  evaluation_protocol?: 'monadic' | 'counterbalanced_pairwise'
  scoring_mode?: 'ssr' | 'direct_likert' | 'hybrid_gated'
  ssr_diagnostics?: SsrDiagnostics | null
  pairwise_summary?: PairwiseSummary | null
  committee?: CommitteeReport | null
  summary: {
    status: string
    scoring_mode?: 'ssr' | 'direct_likert'
    measurement_target?: string
    paired_persona_count: number
    total_persona_count: number
    uncertainty?: PanelUncertainty | null
    pairing_diagnostics?: {
      total_weight: number
      paired_weight_fraction: number
      by_segment: {
        segment: string
        total_count: number
        paired_count: number
        total_weight: number
        paired_weight: number
        paired_weight_fraction: number
      }[]
    }
    variants: {
      id: string
      name: string
      intent_distribution: number[] | null
      expected_intent_score: number | null
      mean_intent_score_0_100?: number | null
      top_two_box_probability: number | null
      barriers: [string, number][]
      valid_count: number
    }[]
  }
  records: {
    persona_id: string
    variant_id: string
    status: string
    cache_hit?: boolean
    response?: {
      natural_response: string
      selected_action: string
      purchase_barriers: string[]
      recognized_benefits: string[]
      purchase_motives?: string[]
    }
    ssr?: { expected_intent_score: number; anchor_set_version?: string }
    error?: string
    attempts?: { status: string; error?: string }[]
  }[]
  resource_usage?: {
    chat_calls_attempted: number
    chat_calls_succeeded: number
    chat_cache_hits?: number
    chat_cache_misses?: number
    chat_usage_reported_calls: number
    chat_prompt_tokens_reported: number
    chat_completion_tokens_reported: number
    chat_latency_seconds: number
    vision_images_sent?: number
    embedding_calls: number
    embedding_input_count: number
    embedding_cache_hits?: number
    embedding_cache_misses?: number
    embedding_latency_seconds: number
  }
  cost?: { amount: number | null; currency: string | null; status: string }
  replay_execution?: {
    new_chat_calls: number
    new_embedding_calls: number
    verified_cache_keys: number
    historical_unkeyed_records: number
  }
  input: {
    product: Product
    variants: Variant[]
    personas: Persona[]
    provider: ProviderConfig
    anchor_version?: AnchorVersion
    ssr_temperature?: number
    evaluation_protocol?: 'monadic' | 'counterbalanced_pairwise'
    business_context?: BusinessContext | null
  }
  replayed_from?: string
  retry_count?: number
  last_retry_at?: string
  outcomes: Outcome[]
  prediction_lock?: PredictionLock | null
}

export type PastExperiment = { id: string; created_at: string; product: string }

export type RunState = {
  id: string
  status: 'queued' | 'running' | 'interrupted' | 'failed' | 'cancelled' | 'completed'
  total: number
  completed: number
  error: string | null
  input: {
    product: Product
    variants: Variant[]
    personas: Persona[]
    provider: ProviderConfig
    seed: number
    anchor_version?: AnchorVersion
    ssr_temperature?: number
    evaluation_protocol?: 'monadic' | 'counterbalanced_pairwise'
    audience_calibration: AudienceCalibration | null
    audience_sampling?: AudienceSampling | null
    business_context?: BusinessContext | null
  }
  cancel_requested: boolean
}

export type RunSummary = Pick<RunState, 'id' | 'status' | 'completed' | 'total' | 'error'> & {
  created_at: string
  product: string
}

export type BusinessImport = {
  sha256: string
  imported_at: string
  filename: string
  row_count: number
  already_imported?: boolean
}

export type ExperimentPreset = {
  id: string
  title: string
  subtitle: string
  product: Product
  variants: Variant[]
}

export type AudienceTemplate = {
  id: string
  name: string
  description: string
  personas: Persona[]
}

export type MaterialRecord = {
  id: string
  created_at: string
  filename: string
  sha256: string
  width: number
  height: number
  model_id: string
  prompt_version: string
  verification_status: string
  omitted_empty_items: number
  extraction: {
    items: {
      field_name: string
      value: string
      evidence_text: string
      region: string
      source_kind: string
    }[]
  }
}

export type MaterialSummary = Pick<MaterialRecord, 'id' | 'created_at' | 'filename' | 'sha256' | 'model_id'>

export async function api<T>(path: string, options?: RequestInit): Promise<T> {
  const response = await fetch(path, options)
  const body = await response.json()
  if (!response.ok) {
    throw new Error(typeof body.detail === 'string' ? body.detail : JSON.stringify(body.detail))
  }
  return body as T
}

export const fmt = (value: number | null | undefined, digits = 2) =>
  value == null ? '—' : value.toFixed(digits)

export const runStatusLabel: Record<RunState['status'], string> = {
  queued: '排队中',
  running: '运行中',
  interrupted: '已中断',
  failed: '失败',
  cancelled: '已取消',
  completed: '已完成',
}
