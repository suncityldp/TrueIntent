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
  valid_personas?: number
  unbalanced_segments?: string[]
  win_rate_by_variant: Record<string, number | null>
  neither_or_tie_rate: number | null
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

export type ShelfItem = {
  id: string
  is_self: boolean
  brand: string
  title: string
  price: number
  highlights: string[]
  promo_text: string
  service_text: string
  image_material_id?: string | null
}

export type ShelfPreset = {
  id: string
  title: string
  subtitle: string
  category_context: string
  items: ShelfItem[]
}

export type ShelfComparisonResult = {
  id: string
  created_at: string
  category_context: string
  status: string
  executed_personas: number
  total_personas: number
  effective_sample_size: number
  no_buy_share: number
  items: {
    id: string
    is_self: boolean
    brand: string
    title: string
    price: number
    choice_share: number
    runner_up_share: number
    mean_score_0_100: number | null
    win_count: number
    top_rejection_reasons: [string, number][]
    hard_veto_counts: Record<string, number>
  }[]
  self_diagnostics?: {
    self_item_id: string
    self_title: string
    self_choice_share: number
    no_buy_share: number
    lost_to_competitors: {
      competitor_id: string
      competitor_title: string
      stolen_share: number
      reasons_against_self: [string, number][]
      competitor_win_reasons: [string, number][]
      segments: string[]
    }[]
  } | null
  segment_breakdown: Record<string, {
    persona_count: number
    chosen_counts: Record<string, number>
    share_by_item: Record<string, number>
    no_buy_share: number
  }>
  position_bias_audit: {
    slot_count: number
    decided_choices: number
    no_buy_choices: number
    slot_1_choices: number
    slot_1_share_among_decided: number | null
    expected_uniform_share: number
    binomial_two_sided_p: number
    position_bias_alert: boolean
  }
  note: string
}

export type VisibleStimulus = {
  display_title: string
  display_price_banner: string
  display_bullets: string[]
  marketing_copy: string
  media_slots?: unknown[]
}

export type GroundTruthLedger = {
  true_list_price: number
  true_net_price: number
  subsidy_cap_amount: number | null
  mandatory_conditions: string[]
  included_services: string[]
  unit_cogs_and_fulfillment_cost?: number | null
}

export type CompliancePreset = {
  id: string
  title: string
  subtitle: string
  visible_stimulus: VisibleStimulus
  ground_truth_ledger: GroundTruthLedger
}

export type ComplianceScanResult = {
  id: string
  created_at: string
  status: string
  overall_risk_score: number
  overall_risk_level: 'low' | 'medium' | 'high'
  rule_scan: {
    advertised_prices_detected: number[]
    true_net_price: number
    true_list_price: number
    condition_coverage_rate: number
    missed_conditions: string[]
    rule_risk_score: number
    rule_risk_level: 'low' | 'medium' | 'high'
    findings: {
      code: string
      severity: 'low' | 'medium' | 'high'
      title: string
      evidence: string
      suggested_fix: string
    }[]
    compliant_disclosure_checklist: string[]
  }
  perception_audit?: {
    price_unknown_rate: number | null
    price_optimism_bias: number | null
    mean_perceived_price: number | null
    condition_miss_rate: number | null
    high_refund_risk_warning: boolean
    hard_veto_counts?: Record<string, number>
  } | null
  note: string
}

export type ConceptOption = {
  id: string
  name: string
  tagline: string
  description: string
  target_price: number
  core_benefits: string[]
}

export type ConceptPricingPreset = {
  id: string
  title: string
  subtitle: string
  mode: 'price_ladder' | 'van_westendorp' | 'concept_compare'
  concept_title: string
  concept_description: string
  core_benefits: string[]
  price_points: number[]
  concepts: ConceptOption[]
}

export type ConceptPricingResult = {
  id: string
  created_at: string
  mode: 'price_ladder' | 'van_westendorp' | 'concept_compare'
  status: string
  scoring_mode?: string
  concept_title?: string
  effective_sample_size: number
  mean_concept_appeal_0_100?: number | null
  price_points?: {
    price: number
    n_responses: number
    expected_intent_score: number
    mean_score_0_100: number
    top_two_box_probability: number
    over_budget_veto_rate: number
    exploratory_revenue_index: number
    top_barriers: [string, number][]
  }[]
  demand_monotonic_decreasing?: { mean_score_0_100: boolean; top_two_box: boolean }
  steepest_price_cliff?: {
    from_price: number
    to_price: number
    drop_score_0_100: number
    drop_top_two_box: number
    over_budget_segments_at_upper: string[]
  } | null
  van_westendorp?: {
    n_respondents: number
    acceptable_price_range: [number, number] | null
    pmc: number | null
    pme: number | null
    optimal_price_point_opp: number | null
    indifference_price_point_idp: number | null
    inconsistent_order_count: number
    diagnostic_note: string
  }
  top_value_drivers?: [string, number][]
  top_concerns?: [string, number][]
  concepts?: {
    id: string
    name: string
    tagline: string
    target_price: number
    mean_score_0_100: number
    expected_intent_score: number
    top_two_box_probability: number
    value_for_money_0_100: number
    uniqueness_0_100: number
    top_motives: [string, number][]
    top_barriers: [string, number][]
  }[]
  leader_gap?: {
    leader_id: string
    runner_up_id: string
    mean_diff_0_100: number
    paired_se_0_100: number | null
  } | null
  note: string
}

export type AppPlatform = 'taobao' | 'tmall' | 'douyin' | 'pdd' | 'jd' | 'xiaohongshu' | 'other'
export type JourneyStageType =
  | 'entry_feed'
  | 'pdp_above_fold'
  | 'pdp_scroll'
  | 'coupon_or_subsidy_modal'
  | 'sku_picker'
  | 'cart_or_bundle'
  | 'checkout_confirm'
  | 'other'

export type Region = {bbox_norm: number[], role: string, text: string}
export type JourneyStep = {
  reading_mode?: 'natural' | 'assisted'
  quote_inputs?: Record<string,unknown>
  synthetic_reference_fen?: number
  step_id?: string
  frame_id?: string
  source_id?: string
  source_type?: string
  timestamp_ms?: number | null
  revision?: number
  selected?: boolean
  reviewed?: boolean
  reason?: string
  text_source?: string
  coverage?: string
  sku_id?: string | null
  specification?: string
  quantity?: number
  regions?: Region[]
  locked?: boolean
  expected_image_hash?: string | null
  scenario?: Record<string,unknown> | null
  step_index: number
  stage_type: JourneyStageType
  user_action_taken: string
  elapsed_seconds?: number | null
  material_id?: string | null
  visible_price_text: string
  visible_summary: string
}

export type JourneyPreset = {
  id: string
  title: string
  subtitle: string
  app_platform: AppPlatform
  journey_name: string
  ground_truth_ledger?: GroundTruthLedger | null
  steps: JourneyStep[]
}

export type JourneyStepMetric = {
  step_index: number
  stage_type: JourneyStageType
  user_action_taken: string
  elapsed_seconds?: number | null
  material_id?: string | null
  raw_url?: string | null
  visible_price_text: string
  entered_count: number
  entered_share: number
  continued_count: number
  continued_share: number
  abandoned_count: number
  step_dropoff_rate: number | null
  panel_dropoff_share: number
  hesitate_or_backtrack_rate: number | null
  mean_intent_score_0_100: number | null
  mean_direct_intent_score: number | null
  mean_perceived_price: number | null
  price_shock_vs_step1: number | null
  price_pair_count?: number
  price_composition_change?: number | null
  price_shock_pct_vs_step1: number | null
  top_friction_tags: [string, number][]
  sample_quotes: {
    persona_id: string
    segment: string
    step_action: string
    quote: string
  }[]
}

export type JourneyFunnelResult = {
  id: string
  created_at: string
  journey_name: string
  app_platform: AppPlatform
  step_count: number
  total_personas: number
  total_panel_weight: number
  effective_sample_size: number
  failed_calls: number
  terminal_completion_share: number
  overall_abandon_share: number
  unknown_share?: number
  completion_bounds?: [number, number]
  top_dropoff_step: {
    step_index: number
    stage_type: string
    user_action_taken: string
    panel_dropoff_share: number
    step_dropoff_rate: number | null
  } | null
  max_price_shock_step: {
    step_index: number
    stage_type: string
    price_shock_vs_step1: number
    price_shock_pct_vs_step1: number | null
  } | null
  ground_truth_price_gap: {
    true_net_price: number
    step1_mean_perceived_price: number | null
    terminal_mean_perceived_price: number | null
    initial_optimism_gap: number | null
    terminal_gap: number | null
  } | null
  top_frictions_overall: [string, number][]
  steps: JourneyStepMetric[]
  persona_trajectories: {
    persona_id: string
    segment: string
    weight: number
    reached_steps: number[]
    completed: boolean
    abandoned_at_step: number | null
    initial_perceived_price: number | null
    last_perceived_price: number | null
    final_intent_0_100: number | null
    frictions: string[]
  }[]
  chat_model: string
  seed: number
  status: string
  note: string
}

export type JourneyCompareResult = {
  id: string
  created_at: string
  mode: 'journey_compare'
  journey_a_id: string
  journey_b_id: string
  journey_a: JourneyFunnelResult
  journey_b: JourneyFunnelResult
  effective_sample_size: number
  comparison: {
    paired_count?: number
    paired_weight_share?: number
    leader_id: string | null
    terminal_completion_diff_a_minus_b: number | null
    terminal_completion_paired_se: number | null
    final_intent_diff_a_minus_b: number | null
    final_intent_paired_se: number | null
    noise_verdict: 'signal_above_noise' | 'noisy_indeterminate' | 'insufficient_data'
    summary_zh: string
  }
  status: string
  note: string
}

export type MobileCapturedItem = {
  step_index: number
  material_id: string
  raw_url: string
  stage_type: JourneyStageType
  user_action_taken: string
  elapsed_seconds?: number | null
  width?: number
  height?: number
}

export type MobileCaptureSession = {
  owner_token?: string;
  id?: string
  session_id?: string
  token?: string
  created_at: string
  expires_at: string
  app_platform: string
  journey_name: string
  lan_ip?: string
  mobile_url?: string
  local_url?: string
  qr_svg?: string
  items: MobileCapturedItem[]
}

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
