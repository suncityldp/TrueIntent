import { useEffect, useState } from 'react'

type Model = { id: string; created_at: string; models: string[]; evaluation_status: string }
type PaidRateContrast = {
  compared_pairs: number
  skipped_groups: { single_variant: number; duplicate_variant: number; unlabeled: number; invalid_control_or_treatment: number }
  macro_absolute_error_percentage_points: number | null
  interval_method?: string
  interval_assumption_status?: string
  interpretation: string
  comparisons: { segment_id?: string; control_variant_id: string; treatment_variant_id: string; predicted_absolute_difference_percentage_points: number; observed_absolute_difference_percentage_points: number; observed_difference_95pct_interval_percentage_points?: [number, number]; predicted_minus_observed_percentage_points: number; absolute_error_percentage_points: number }[]
}
type CostBasis = 'total' | 'promotion_and_logistics'
type AssignedOutcomeContrast = {
  compared_pairs: number
  skipped_groups_or_pairs: { missing_or_zero_assignment_pairs: number }
  interpretation: string
  comparisons: { segment_id?: string; control_variant_id: string; treatment_variant_id: string; control_assigned_users: number; treatment_assigned_users: number; observed_paid_per_assigned_user_difference_percentage_points: number; observed_paid_per_assigned_user_difference_95pct_interval_percentage_points: [number, number]; observed_paid_orders_per_assigned_user_difference: number | null; currency_code: string | null; observed_gmv_per_assigned_user_difference: string | null; observed_gmv_minus_refunds_per_assigned_user_difference: string | null; cost_basis?: CostBasis; observed_contribution_profit_per_assigned_user_difference?: string | null }[]
}
type FunnelRow = { id: string; variant_id: string; segment_id?: string; currency_code: string | null; observed_ctr: number | null; observed_add_to_cart_rate: number | null; observed_paid_cvr: number | null; observed_paid_per_assigned_user: number | null; observed_net_paid_cvr?: number | null; observed_net_paid_per_assigned_user?: number | null; observed_refund_or_cancel_rate?: number | null; observed_gmv: string | null; observed_refund_amount: string | null; observed_gmv_minus_refunds: string | null; observed_gmv_per_paid_order: string | null; observed_gmv_per_assigned_user: string | null; cost_basis?: CostBasis; observed_total_cost?: string; observed_contribution_profit?: string | null; observed_contribution_profit_per_assigned_user?: string | null }
type NetProfitRanking = {
  status: string
  compared_groups: number
  itt_groups: number
  macro_gross_paid_rate_regret_pp: number | null
  macro_net_cvr_regret_pp: number | null
  net_cvr_top_choice_agreement: number | null
  profit_breakdown?: { currency_code: string; denominator_mode: string; cost_basis: CostBasis; groups: number; regret_per_100: number }[]
  net_profit_top_choice_agreement: number | null
  interpretation: string
  comparisons: {
    experiment_id: string
    sku_id: string
    segment_id?: string
    denominator_mode: string
    selected_variant_id: string
    gross_paid_rate_regret_pp: number
    net_cvr_regret_pp: number | null
    net_contribution_profit_regret_per_100_users: number | null
    currency_code: string | null
  }[]
}
type AssignmentAudit = { status: 'inconsistent' | 'counts_match_source_unverified'; causal_status: string; assignment_source_sha256: string; source_rows: number; matched_unique_units: number; interpretation: string; groups: { variant_id: string; segment_id: string; logged_assigned_users: number; reported_assigned_users: number; count_matches: boolean }[]; issues: { kind: string; line?: number }[] }
type Forecast = {
  id: string
  forecast_sha256: string
  forecast: { forecast_id: string; prediction_time: string; evaluation_status: string; status_reason: string; model_capability_status: string; catalog_model_id: string | null; prediction_model_version: string; input_rows: number; input_sha256: string; ai_feature_batches: Record<string, { simulation_run_ids?: string[]; simulation_run_id?: string }>; prediction_interval: { alpha: number; radius: number } | null; preregistration?: { experiment_id: string; protocol_intent: string; frozen_at: string; protocol_sha256: string; record_sha256: string } | null }
  prediction_preview: { id: string; probability: string; baseline_probability: string; lower_probability?: string; upper_probability?: string }[]
}
type Reconciliation = {
  id: string
  files: string[]
  integrity_status: 'checksummed_and_recomputed' | 'legacy_recomputed_no_checksum'
  assignment_audit: AssignmentAudit | null
  business_import: { sha256: string; imported_at: string; filename: string; row_count: number } | null
  report: { forecast_id: string; created_at: string; rows: number; unique_visitors: number; paid_users: number; forecast_timing_status: string; outcome_source_filename: string; outcome_source_sha256: string; metrics: { log_loss_per_visitor: number; brier_score_per_visitor: number; ece_10_bins: number; campaign_macro_absolute_rate_error: number }; prediction_interval_evaluation?: { row_coverage: number; mean_width: number }; observed_marketing_ranking: { status: string; compared_groups: number; top_choice_agreement: number | null; macro_observed_decision_regret_percentage_points: number | null; interpretation: string }; observed_net_and_profit_ranking?: NetProfitRanking; observed_paid_rate_contrasts?: PaidRateContrast; observed_assigned_outcome_contrasts?: AssignedOutcomeContrast; observed_funnel_metrics?: { rows: FunnelRow[]; interpretation: string } }
}
type ForecastListItem = Pick<Forecast, 'id' | 'forecast_sha256' | 'forecast'>
type ReconciliationListItem = { id: string; forecast_id: string; created_at: string; rows: number; outcome_source_sha256: string }
type Assembly = { id: string; manifest: { rows: number; business_data_sha256: string; simulation_run_ids_declared: string[]; sources: { reconciliation_id: string }[] }; business_import: { sha256: string; row_count: number } | null }

async function readJson<T>(response: Response): Promise<T> {
  const body = await response.json()
  if (!response.ok) throw new Error(typeof body.detail === 'string' ? body.detail : JSON.stringify(body.detail))
  return body as T
}

const percent = (value: number) => `${(value * 100).toFixed(2)}%`
const money = (value: string | null, currency: string | null) => value === null ? '—' : `${value} ${currency}`

const basisLabel = (basis?: CostBasis) => basis === 'promotion_and_logistics' ? '仅扣两项成本' : '总成本'

function DecisionReview({ ranking }: { ranking: NetProfitRanking }) {
  const amounts = ranking.profit_breakdown
  const covered = amounts?.reduce((n, row) => n + row.groups, 0) ?? 0
  const pp = (n: number | null) => n == null ? '—' : n.toFixed(2) + ' 个百分点'
  return <>
    <h3 className="subheading">所选方案与观测最优方案的差距</h3>
    <p className="muted">共 {ranking.compared_groups} 组，按分配人数计算 {ranking.itt_groups} 组，按访客计算 {ranking.compared_groups - ranking.itt_groups} 组。</p>
    <div className="table-wrap"><table>
      <thead><tr><th>支付率差距</th><th>净支付率差距</th><th>净支付首选命中率</th></tr></thead>
      <tbody><tr>
        <td>{pp(ranking.macro_gross_paid_rate_regret_pp)}</td>
        <td>{pp(ranking.macro_net_cvr_regret_pp)}</td>
        <td>{ranking.net_cvr_top_choice_agreement == null ? '—' : percent(ranking.net_cvr_top_choice_agreement)}</td>
      </tr></tbody>
    </table></div>
    {!amounts ? <p className="muted">旧版报告可能将缺失金额计为零，请重新回流后查看利润排名。</p> : <>
      <p className="muted">{covered} 组可比较金额，{ranking.compared_groups - covered} 组金额不全或口径不同。{ranking.interpretation}</p>
      {amounts.length > 0 && <div className="table-wrap"><table>
        <thead><tr><th>分母</th><th>成本范围</th><th>组数</th><th>每百人平均差额</th></tr></thead>
        <tbody>{amounts.map(row => <tr key={[row.currency_code, row.denominator_mode, row.cost_basis].join('/')}>
          <td>{row.denominator_mode === 'itt_assigned_users' ? '分配用户' : '独立访客'}</td>
          <td>{basisLabel(row.cost_basis)}</td><td>{row.groups}</td>
          <td>{row.regret_per_100.toFixed(2)} {row.currency_code}</td>
        </tr>)}</tbody>
      </table></div>}
      {ranking.net_profit_top_choice_agreement != null && <p>扣除所列成本后的首选命中率 {percent(ranking.net_profit_top_choice_agreement)}</p>}
    </>}
  </>
}

export default function BusinessForecasts({ onBusinessImport }: { onBusinessImport: () => void }) {
  const [models, setModels] = useState<Model[]>([])
  const [modelId, setModelId] = useState('')
  const [modelName, setModelName] = useState('')
  const [inputFile, setInputFile] = useState<File | null>(null)
  const [featureFiles, setFeatureFiles] = useState<File[]>([])
  const [preregistrationFile, setPreregistrationFile] = useState<File | null>(null)
  const [outcomeFile, setOutcomeFile] = useState<File | null>(null)
  const [assignmentFile, setAssignmentFile] = useState<File | null>(null)
  const [forecasts, setForecasts] = useState<ForecastListItem[]>([])
  const [reconciliations, setReconciliations] = useState<ReconciliationListItem[]>([])
  const [assemblySelection, setAssemblySelection] = useState<string[]>([])
  const [assemblies, setAssemblies] = useState<Assembly[]>([])
  const [selectedAssembly, setSelectedAssembly] = useState<Assembly | null>(null)
  const [selectedForecast, setSelectedForecast] = useState<Forecast | null>(null)
  const [selectedReconciliation, setSelectedReconciliation] = useState<Reconciliation | null>(null)
  const [busy, setBusy] = useState(false)
  const [error, setError] = useState('')
  const currentModel = models.find(item => item.id === modelId) ?? models[0]
  const currentModelId = currentModel?.id ?? ''
  const currentModelName = currentModel?.models.includes(modelName) ? modelName : (currentModel?.models[0] ?? '')

  useEffect(() => {
    fetch('/api/business-models').then(readJson<Model[]>).then(setModels).catch(cause => setError(String(cause)))
    fetch('/api/business-forecasts').then(readJson<ForecastListItem[]>).then(setForecasts).catch(cause => setError(String(cause)))
    fetch('/api/business-reconciliations').then(readJson<ReconciliationListItem[]>).then(setReconciliations).catch(cause => setError(String(cause)))
    fetch('/api/business-assemblies').then(readJson<Assembly[]>).then(setAssemblies).catch(cause => setError(String(cause)))
  }, [])

  async function openForecast(id: string) {
    setBusy(true); setError('')
    try { setSelectedForecast(await readJson<Forecast>(await fetch(`/api/business-forecasts/${id}`))); setSelectedReconciliation(null); setOutcomeFile(null) }
    catch (cause) { setError(String(cause)) }
    finally { setBusy(false) }
  }

  async function openReconciliation(id: string) {
    setBusy(true); setError('')
    try { setSelectedReconciliation(await readJson<Reconciliation>(await fetch(`/api/business-reconciliations/${id}`))) }
    catch (cause) { setError(String(cause)) }
    finally { setBusy(false) }
  }

  async function freeze() {
    if (!inputFile || !currentModelId || !currentModelName) return
    setBusy(true); setError('')
    try {
      const form = new FormData()
      form.append('model_id', currentModelId); form.append('model_name', currentModelName); form.append('file', inputFile)
      for (const file of featureFiles) form.append('feature_files', file)
      if (preregistrationFile) form.append('preregistration', preregistrationFile)
      const result = await readJson<Forecast>(await fetch('/api/business-forecasts', { method: 'POST', body: form }))
      setSelectedForecast(result); setSelectedReconciliation(null); setOutcomeFile(null)
      setForecasts(await readJson<ForecastListItem[]>(await fetch('/api/business-forecasts')))
    } catch (cause) { setError(String(cause)) }
    finally { setBusy(false) }
  }

  async function reconcile() {
    if (!selectedForecast || !outcomeFile) return
    setBusy(true); setError('')
    try {
      const form = new FormData(); form.append('file', outcomeFile)
      const result = await readJson<Reconciliation>(await fetch(`/api/business-forecasts/${selectedForecast.id}/reconciliations`, { method: 'POST', body: form }))
      setSelectedReconciliation(result)
      setReconciliations(await readJson<ReconciliationListItem[]>(await fetch('/api/business-reconciliations')))
    } catch (cause) { setError(String(cause)) }
    finally { setBusy(false) }
  }

  async function importOutcomes() {
    if (!selectedReconciliation) return
    setBusy(true); setError('')
    try {
      await readJson<{ sha256: string }>(await fetch(`/api/business-reconciliations/${selectedReconciliation.id}/import`, { method: 'POST' }))
      setSelectedReconciliation(await readJson<Reconciliation>(await fetch(`/api/business-reconciliations/${selectedReconciliation.id}`)))
      onBusinessImport()
    } catch (cause) { setError(String(cause)) }
    finally { setBusy(false) }
  }

  async function attachAssignmentAudit() {
    if (!selectedReconciliation || !assignmentFile) return
    setBusy(true); setError('')
    try {
      const form = new FormData(); form.append('file', assignmentFile)
      setSelectedReconciliation(await readJson<Reconciliation>(await fetch(`/api/business-reconciliations/${selectedReconciliation.id}/assignment-audit`, { method: 'POST', body: form })))
      setAssignmentFile(null)
    } catch (cause) { setError(String(cause)) }
    finally { setBusy(false) }
  }

  async function assembleReconciliations() {
    if (assemblySelection.length < 2) return
    setBusy(true); setError('')
    try {
      const assembled = await readJson<Assembly>(await fetch('/api/business-assemblies', {
        method: 'POST', headers: { 'Content-Type': 'application/json' }, body: JSON.stringify(assemblySelection),
      }))
      setSelectedAssembly(assembled)
      setAssemblies(await readJson<Assembly[]>(await fetch('/api/business-assemblies')))
      onBusinessImport()
    } catch (cause) { setError(String(cause)) }
    finally { setBusy(false) }
  }

  const needsAiFeatures = currentModelName.includes('_plus_')

  return <>
    <section className="card">
      <div className="card-header">
        <div>
          <h2>冻结新方案预测</h2>
          <p className="muted">选择已训练模型并上传事前方案 CSV，锁定预测时间、输入与概率哈希。</p>
        </div>
        <a className="ghost-btn" href="/api/business-forecasts/example-input.csv" download>下载事前模板 CSV</a>
      </div>
      {models.length ? <>
        <div className="grid three">
          <label>已保存模型<select value={currentModelId} disabled={busy} onChange={event => { setModelId(event.target.value); setModelName('') }}>{models.map(model => <option key={model.id} value={model.id}>{model.id.slice(0, 8)} · {new Date(model.created_at).toLocaleString('zh-CN')} · {model.evaluation_status}</option>)}</select></label>
          <label>预测方法<select value={currentModelName} disabled={busy} onChange={event => setModelName(event.target.value)}>{currentModel?.models.map(name => <option key={name} value={name}>{name}</option>)}</select></label>
          <label className="upload">{inputFile?.name ?? '上传新方案 CSV'}<input type="file" accept=".csv,text/csv" disabled={busy} onChange={event => setInputFile(event.target.files?.[0] ?? null)} /></label>
        </div>
        {needsAiFeatures && (
          <div style={{ marginTop: 10 }}>
            <label className="upload">{featureFiles.length ? `已选事前 AI 特征 ${featureFiles.length} 份` : '上传事前 AI 特征 CSV（当前增强模型必需）'}<input type="file" accept=".csv,text/csv" multiple disabled={busy} onChange={event => setFeatureFiles(Array.from(event.target.files ?? []))} /></label>
          </div>
        )}
        <details className="advanced-box">
          <summary>可选附件（预注册冻结记录{!needsAiFeatures ? ' / 事前 AI 特征' : ''}）</summary>
          <div className="grid two" style={{ marginTop: 10 }}>
            <label className="upload">{preregistrationFile?.name ?? '选择已冻结预注册 JSON（可选）'}<input type="file" accept=".json,application/json" disabled={busy} onChange={event => setPreregistrationFile(event.target.files?.[0] ?? null)} /></label>
            {!needsAiFeatures && (
              <label className="upload">{featureFiles.length ? `事前 AI 特征 ${featureFiles.length} 份` : '事前 AI 特征 CSV（可选）'}<input type="file" accept=".csv,text/csv" multiple disabled={busy} onChange={event => setFeatureFiles(Array.from(event.target.files ?? []))} /></label>
            )}
          </div>
        </details>
        <div className="form-actions">
          <button className="primary" disabled={busy || !inputFile || (needsAiFeatures && featureFiles.length === 0)} onClick={freeze}>{busy ? '处理中…' : '生成并冻结预测'}</button>
        </div>
      </> : <p className="empty">请先在「训练模型」步骤训练并保存至少一个模型。</p>}
      {error && <p className="error">{error}</p>}
      <h3 className="subheading">冻结预测历史</h3>
      {forecasts.length ? forecasts.map(item => <div className="history-row" key={item.id}><div><strong>{item.forecast.prediction_model_version.split(':')[0]} · {item.forecast.input_rows} 行</strong><small>{new Date(item.forecast.prediction_time).toLocaleString('zh-CN')} · {item.forecast.evaluation_status} · {item.id}</small></div><button className="subtle-button" disabled={busy} onClick={() => openForecast(item.id)}>查看预测</button></div>) : <p className="empty">还没有冻结预测。</p>}
    </section>
    {selectedForecast && <section className="card">
      <div className="card-header">
        <div>
          <h2>预测包与结果回流</h2>
          <p className="muted">预测 {selectedForecast.forecast.forecast_id}；上传同稳定 ID 的后续业务结果后独立复算。</p>
        </div>
      </div>
      <p className="muted">锁定时间 {new Date(selectedForecast.forecast.prediction_time).toLocaleString('zh-CN')} · 时点状态 {selectedForecast.forecast.evaluation_status} · 模型能力 {selectedForecast.forecast.model_capability_status}。{selectedForecast.forecast.status_reason}</p>
      <p className="muted">预测清单 SHA-256：{selectedForecast.forecast_sha256}<br />输入 SHA-256：{selectedForecast.forecast.input_sha256}</p>
      {Object.entries(selectedForecast.forecast.ai_feature_batches).map(([family, batch]) => batch.simulation_run_ids?.length && <p className="muted" key={family}>{family} 特征声明的模拟实验 ID：{batch.simulation_run_ids.join('、')}</p>)}
      {selectedForecast.forecast.preregistration && <p className="muted">预注册实验 {selectedForecast.forecast.preregistration.experiment_id} · 本地冻结 {new Date(selectedForecast.forecast.preregistration.frozen_at).toLocaleString('zh-CN')} · 协议 SHA-256 {selectedForecast.forecast.preregistration.protocol_sha256}。该记录仍须与外部上线时间核对。</p>}
      <div className="business-exports">{['forecast.json', 'forecast.sha256', 'input.csv', 'normalized-inputs.csv', 'predictions.csv', ...(selectedForecast.forecast.preregistration ? ['preregistration.json'] : []), ...Object.keys(selectedForecast.forecast.ai_feature_batches).map(family => `features-${family}.csv`)].map(filename => <a key={filename} href={`/api/business-forecasts/${selectedForecast.id}/files/${filename}`} download>{filename}</a>)}</div>
      <div className="table-wrap"><table><thead><tr><th>稳定 ID</th><th>预测支付率</th><th>历史基线</th><th>区间</th></tr></thead><tbody>{selectedForecast.prediction_preview.map(row => <tr key={row.id}><td>{row.id}</td><td>{percent(Number(row.probability))}</td><td>{percent(Number(row.baseline_probability))}</td><td>{row.lower_probability && row.upper_probability ? `${percent(Number(row.lower_probability))}～${percent(Number(row.upper_probability))}` : '—'}</td></tr>)}</tbody></table></div>
      {selectedForecast.forecast.input_rows > 20 && <p className="muted">仅预览前 20 行；完整结果见 predictions.csv。</p>}
      <label className="upload">{outcomeFile?.name ?? '选择后续业务结果 CSV / XLSX / JSON / Parquet'}<input type="file" accept=".csv,.xlsx,.json,.parquet" disabled={busy} onChange={event => setOutcomeFile(event.target.files?.[0] ?? null)} /></label>
      <button className="primary" disabled={busy || !outcomeFile} onClick={reconcile}>{busy ? '处理中…' : '上传结果并独立复算'}</button>
    </section>}
    <section className="card">
      <div className="card-header">
        <div>
          <h3>结果回流历史</h3>
          <p className="muted">回流结果均独立复算并核验 SHA-256，支持与新预测联动组装为下一版训练批次。</p>
        </div>
      </div>
      {reconciliations.length ? reconciliations.map(item => <div className="history-row" key={item.id}><div><strong>{item.rows} 行业务结果 · {item.id}</strong><small>{new Date(item.created_at).toLocaleString('zh-CN')} · 预测 {item.forecast_id} · 结果 SHA-256 {item.outcome_source_sha256}</small></div><button className="subtle-button" disabled={busy} onClick={() => openReconciliation(item.id)}>查看复算</button></div>) : <p className="empty">还没有结果回流。</p>}
      {(reconciliations.length >= 2 || assemblies.length > 0) && (
        <details className="advanced-box" open={assemblies.length > 0}>
          <summary>高级：汇集多个已冻结 SSR 回流为联合训练样本（{reconciliations.length} 条可选）</summary>
          <p className="muted" style={{ marginTop: 8 }}>选择至少两个含 SSR 特征的结果回流包。系统重新核对原预测、特征和业务结果，要求特征版本一致，再生成可用于下一版训练的联合样本。</p>
          {reconciliations.map(item => <label className="history-row assembly-choice" key={item.id}><input type="checkbox" disabled={busy} checked={assemblySelection.includes(item.id)} onChange={event => setAssemblySelection(current => event.target.checked ? [...current, item.id] : current.filter(id => id !== item.id))} /><span>{item.id} · {item.rows} 行 · 预测 {item.forecast_id}</span></label>)}
          <div className="form-actions">
            <button className="primary" disabled={busy || assemblySelection.length < 2} onClick={assembleReconciliations}>{busy ? '处理中…' : `组装并导入 ${assemblySelection.length} 个回流包`}</button>
          </div>
          {assemblies.length > 0 && <><h3 className="subheading">已保存联合样本</h3>{assemblies.map(item => <div className="history-row" key={item.id}><div><strong>{item.manifest.rows} 行 · {item.manifest.sources.length} 个回流包</strong><small>来源 SHA-256 {item.manifest.business_data_sha256} · {item.id}</small></div><button className="subtle-button" disabled={busy} onClick={() => setSelectedAssembly(item)}>查看文件</button></div>)}</>}
          {selectedAssembly && <div className="notice"><strong>联合样本已导入：{selectedAssembly.business_import?.row_count ?? selectedAssembly.manifest.rows} 行</strong><p>业务批次 SHA-256：{selectedAssembly.manifest.business_data_sha256}。在「训练模型」步骤选择该批次，下载并上传下方 SSR 特征文件即可训练。</p><div className="business-exports">{['business-data.json', 'features-ssr.csv', 'manifest.json'].map(filename => <a key={filename} href={`/api/business-assemblies/${selectedAssembly.id}/files/${filename}`} download>{filename}</a>)}</div></div>}
        </details>
      )}
    </section>
    {selectedReconciliation && <section className="card">
      <div className="card-header">
        <div>
          <h2>独立复算结果</h2>
          <p className="muted">{selectedReconciliation.report.rows} 行 · {selectedReconciliation.report.unique_visitors} 位计数访客 · {selectedReconciliation.report.paid_users} 位支付用户</p>
        </div>
      </div>
      <p className="muted">原始结果 {selectedReconciliation.report.outcome_source_filename} · SHA-256 {selectedReconciliation.report.outcome_source_sha256}。本地预测时点：{selectedReconciliation.report.forecast_timing_status}。报告核验：{selectedReconciliation.integrity_status === 'checksummed_and_recomputed' ? 'SHA-256 与独立复算一致' : '旧包无报告 SHA-256，指标和来源已独立复算'}。</p>
      <div className="table-wrap"><table><thead><tr><th>Log Loss ↓</th><th>Brier ↓</th><th>ECE ↓</th><th>案例平均误差 ↓</th><th>区间行覆盖</th></tr></thead><tbody><tr><td>{selectedReconciliation.report.metrics.log_loss_per_visitor.toFixed(4)}</td><td>{selectedReconciliation.report.metrics.brier_score_per_visitor.toFixed(4)}</td><td>{selectedReconciliation.report.metrics.ece_10_bins.toFixed(4)}</td><td>{(selectedReconciliation.report.metrics.campaign_macro_absolute_rate_error * 100).toFixed(2)} 个百分点</td><td>{selectedReconciliation.report.prediction_interval_evaluation ? percent(selectedReconciliation.report.prediction_interval_evaluation.row_coverage) : '—'}</td></tr></tbody></table></div>
      <p className="muted">同口径多方案组 {selectedReconciliation.report.observed_marketing_ranking.compared_groups} 个；首选与观测最高支付率一致比例 {selectedReconciliation.report.observed_marketing_ranking.top_choice_agreement == null ? '—' : percent(selectedReconciliation.report.observed_marketing_ranking.top_choice_agreement)}；平均观测决策损失 {selectedReconciliation.report.observed_marketing_ranking.macro_observed_decision_regret_percentage_points == null ? '—' : `${selectedReconciliation.report.observed_marketing_ranking.macro_observed_decision_regret_percentage_points.toFixed(2)} 个百分点`}。{selectedReconciliation.report.observed_marketing_ranking.interpretation}</p>
      {selectedReconciliation.report.observed_net_and_profit_ranking && selectedReconciliation.report.observed_net_and_profit_ranking.compared_groups > 0 &&
        <DecisionReview ranking={selectedReconciliation.report.observed_net_and_profit_ranking} />}
      {selectedReconciliation.report.observed_paid_rate_contrasts && <>
        <h3 className="subheading">对照方案支付率差值</h3>
        <p className="muted">明确标记的对照／处理方案 {selectedReconciliation.report.observed_paid_rate_contrasts.compared_pairs} 对；平均绝对差值误差 {selectedReconciliation.report.observed_paid_rate_contrasts.macro_absolute_error_percentage_points == null ? '—' : `${selectedReconciliation.report.observed_paid_rate_contrasts.macro_absolute_error_percentage_points.toFixed(2)} 个百分点`}。{selectedReconciliation.report.observed_paid_rate_contrasts.interpretation}</p>
        {selectedReconciliation.report.observed_paid_rate_contrasts.interval_method && <p className="muted">观测差值的 95% 抽样区间按独立二项计数的 Newcombe-Wilson 方法计算；访客独立性与去重尚未核验，多处理方案的逐对区间未做多重比较校正。区间跨 0 时，当前计数不足以确定差值方向。</p>}
        {selectedReconciliation.report.observed_paid_rate_contrasts.comparisons.length > 0 && <div className="table-wrap"><table><thead><tr><th>分群 · 对照 → 处理</th><th>预测差值</th><th>观测差值</th><th>观测差值 95% 区间</th><th>预测减观测</th><th>绝对误差</th></tr></thead><tbody>{selectedReconciliation.report.observed_paid_rate_contrasts.comparisons.map((row, index) => <tr key={index}><td>{row.segment_id ? `${row.segment_id} · ` : ''}{row.control_variant_id} → {row.treatment_variant_id}</td><td>{row.predicted_absolute_difference_percentage_points.toFixed(2)} 个百分点</td><td>{row.observed_absolute_difference_percentage_points.toFixed(2)} 个百分点</td><td>{row.observed_difference_95pct_interval_percentage_points ? `${row.observed_difference_95pct_interval_percentage_points[0].toFixed(2)}～${row.observed_difference_95pct_interval_percentage_points[1].toFixed(2)} 个百分点` : '—'}</td><td>{row.predicted_minus_observed_percentage_points.toFixed(2)} 个百分点</td><td>{row.absolute_error_percentage_points.toFixed(2)} 个百分点</td></tr>)}</tbody></table></div>}
        {selectedReconciliation.report.observed_paid_rate_contrasts.skipped_groups.unlabeled > 0 && <p className="muted">{selectedReconciliation.report.observed_paid_rate_contrasts.skipped_groups.unlabeled} 组缺少 treatment_assignment 标记，未计算差值。</p>}
      </>}
      {selectedReconciliation.report.observed_assigned_outcome_contrasts && (selectedReconciliation.report.observed_assigned_outcome_contrasts.compared_pairs > 0 || selectedReconciliation.report.observed_assigned_outcome_contrasts.skipped_groups_or_pairs.missing_or_zero_assignment_pairs > 0) && <>
        <h3 className="subheading">按分配用户的对照差值</h3>
        <p className="muted">可比较 {selectedReconciliation.report.observed_assigned_outcome_contrasts.compared_pairs} 对；缺少或为零的分配人数导致 {selectedReconciliation.report.observed_assigned_outcome_contrasts.skipped_groups_or_pairs.missing_or_zero_assignment_pairs} 对跳过。{selectedReconciliation.report.observed_assigned_outcome_contrasts.interpretation}支付率差值的 95% 区间按独立二项计数计算，逐对区间未做多重比较校正。</p>
        {selectedReconciliation.report.observed_assigned_outcome_contrasts.comparisons.length > 0 && <div className="table-wrap"><table><thead><tr><th>分群 · 对照 → 处理</th><th>分配人数（对照／处理）</th><th>支付率差值</th><th>支付率差值 95% 区间</th><th>每分配用户订单差值</th><th>每分配用户 GMV 差值</th><th>每分配用户 GMV−退款差值</th><th>每分配用户扣费后差值</th></tr></thead><tbody>{selectedReconciliation.report.observed_assigned_outcome_contrasts.comparisons.map((row, index) => <tr key={index}><td>{row.segment_id ? `${row.segment_id} · ` : ''}{row.control_variant_id} → {row.treatment_variant_id}</td><td>{row.control_assigned_users}／{row.treatment_assigned_users}</td><td>{row.observed_paid_per_assigned_user_difference_percentage_points.toFixed(2)} 个百分点</td><td>{row.observed_paid_per_assigned_user_difference_95pct_interval_percentage_points.map(value => value.toFixed(2)).join('～')} 个百分点</td><td>{row.observed_paid_orders_per_assigned_user_difference == null ? '—' : row.observed_paid_orders_per_assigned_user_difference.toFixed(4)}</td><td>{money(row.observed_gmv_per_assigned_user_difference, row.currency_code)}</td><td>{money(row.observed_gmv_minus_refunds_per_assigned_user_difference, row.currency_code)}</td><td>{money(row.observed_contribution_profit_per_assigned_user_difference ?? null, row.currency_code)}{row.cost_basis && <small>（{basisLabel(row.cost_basis)}）</small>}</td></tr>)}</tbody></table></div>}
      </>}
      {selectedReconciliation.report.observed_funnel_metrics && <>
        <h3 className="subheading">逐方案观测漏斗与金额</h3>
        <p className="muted">{selectedReconciliation.report.observed_funnel_metrics.interpretation}</p>
        <div className="table-wrap"><table><thead><tr><th>分群 · 方案</th><th>CTR</th><th>加购率</th><th>支付 CVR</th><th>支付/分配用户</th><th>GMV</th><th>退款额</th><th>GMV−退款额</th><th>GMV/支付订单</th><th>GMV/分配用户</th><th>计入成本</th><th>扣费后余额</th><th>扣费后余额/分配用户</th></tr></thead><tbody>{selectedReconciliation.report.observed_funnel_metrics.rows.slice(0, 20).map(row => <tr key={row.id}><td>{row.segment_id ? `${row.segment_id} · ` : ''}{row.variant_id}</td><td>{row.observed_ctr == null ? '—' : percent(row.observed_ctr)}</td><td>{row.observed_add_to_cart_rate == null ? '—' : percent(row.observed_add_to_cart_rate)}</td><td>{row.observed_paid_cvr == null ? '—' : percent(row.observed_paid_cvr)}</td><td>{row.observed_paid_per_assigned_user == null ? '—' : percent(row.observed_paid_per_assigned_user)}</td><td>{money(row.observed_gmv, row.currency_code)}</td><td>{money(row.observed_refund_amount, row.currency_code)}</td><td>{money(row.observed_gmv_minus_refunds, row.currency_code)}</td><td>{money(row.observed_gmv_per_paid_order, row.currency_code)}</td><td>{money(row.observed_gmv_per_assigned_user, row.currency_code)}</td><td>{money(row.observed_total_cost ?? null, row.currency_code)}{row.cost_basis && <small>（{basisLabel(row.cost_basis)}）</small>}</td><td>{money(row.observed_contribution_profit ?? null, row.currency_code)}</td><td>{money(row.observed_contribution_profit_per_assigned_user ?? null, row.currency_code)}</td></tr>)}</tbody></table></div>
        <p className="muted">扣费后余额 = GMV − 退款额 − 计入成本。总成本应含商品、履约、平台和营销费用，避免重复计入退款。仅有补贴促销和安装逆向物流两项时，余额未扣除其他成本。</p>
        {selectedReconciliation.report.observed_funnel_metrics.rows.length > 20 && <p className="muted">仅预览前 20 行，全部逐方案指标见 evaluation.json。</p>}
      </>}
      <h3 className="subheading">原始分配日志核验</h3>
      {selectedReconciliation.assignment_audit ? <>
        <p className="muted">{selectedReconciliation.assignment_audit.status === 'counts_match_source_unverified' ? '日志计数与结果汇总一致' : '分配记录存在不一致'} · 原始记录 {selectedReconciliation.assignment_audit.source_rows} 行 · 匹配的唯一单位 {selectedReconciliation.assignment_audit.matched_unique_units} 个 · 问题 {selectedReconciliation.assignment_audit.issues.length} 项。{selectedReconciliation.assignment_audit.interpretation}</p>
        <p className="muted">原始分配日志 SHA-256：{selectedReconciliation.assignment_audit.assignment_source_sha256}</p>
        <div className="table-wrap"><table><thead><tr><th>分群 · 方案</th><th>日志唯一单位</th><th>结果分配人数</th><th>一致</th></tr></thead><tbody>{selectedReconciliation.assignment_audit.groups.map((group, index) => <tr key={index}><td>{group.segment_id ? `${group.segment_id} · ` : ''}{group.variant_id}</td><td>{group.logged_assigned_users}</td><td>{group.reported_assigned_users}</td><td>{group.count_matches ? '是' : '否'}</td></tr>)}</tbody></table></div>
        {selectedReconciliation.assignment_audit.issues.length > 0 && <p className="muted">问题记录：{selectedReconciliation.assignment_audit.issues.map(issue => `${issue.kind}${issue.line ? `（第 ${issue.line} 行）` : ''}`).join('；')}。完整口径见下载包中的 assignment-audit.json。</p>}
      </> : <><p className="muted">上传 UTF-8 CSV，字段为 campaign_id、experiment_id、sku_id、variant_id、assignment_unit、unit_id、assigned_at；audience_id、segment_id 可选。unit_id 须为同一实验内稳定的脱敏单位 ID，assigned_at 须带时区。每个结果分组限单一统计窗口。</p>
        <label className="upload">{assignmentFile?.name ?? '选择原始分配日志 CSV'}<input type="file" accept=".csv,text/csv" disabled={busy} onChange={event => setAssignmentFile(event.target.files?.[0] ?? null)} /></label>
        <button className="primary" disabled={busy || !assignmentFile} onClick={attachAssignmentAudit}>{busy ? '处理中…' : '核验分配日志并附入回流包'}</button>
      </>}
      {selectedReconciliation.business_import ? <p className="notice">已保存到业务数据中心：{selectedReconciliation.business_import.row_count} 行 · 来源 SHA-256 {selectedReconciliation.business_import.sha256}。可用于后续版本的数据整理与训练；正式能力仍需独立验证。</p> : <button className="primary" disabled={busy} onClick={importOutcomes}>{busy ? '处理中…' : '保存回流结果到业务数据中心'}</button>}
      <div className="business-exports">{selectedReconciliation.files.map(filename => <a key={filename} href={`/api/business-reconciliations/${selectedReconciliation.id}/files/${filename}`} download>{filename}</a>)}</div>
    </section>}
  </>
}
