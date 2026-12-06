import { useEffect, useState } from 'react'

type ImportBatch = { sha256: string; filename: string; row_count: number }
type ModelListItem = { id: string; created_at: string; source_sha256: string; split: { mode: string; train_rows: number; test_rows: number }; evaluation_status: string; models: string[] }
type ReconciliationListItem = { id: string; created_at: string; outcome_source_sha256: string }
type ModelSummary = {
  id: string
  manifest: {
    created_at: string
    source_sha256: string
    split: { mode: string; train_rows: number; test_rows: number }
    evaluation_status: string
    training_strategy?: string
    target?: string
    development_utilization_fraction?: number
    sample_size_guardrail?: { development_independent_groups: number; tier: string; recommended_model: string; note: string }
    model_sha256: string
    scope: string
    calibration: { method: string; strategy?: string }
    prediction_interval: { alpha: number; nominal_coverage: number; method?: string } | null
    ai_feature_batches: Record<string, { sha256: string; source_sha256?: string; simulation_run_ids?: string[]; simulation_run_id?: string; frozen_reconciliation_id?: string; forecast_sha256?: string }>
  }
  holdout_evaluations: Record<string, { metrics: { log_loss_per_visitor: number; brier_score_per_visitor: number; ece_10_bins: number; campaign_macro_absolute_rate_error: number }; prediction_interval_evaluation: { row_coverage: number; mean_width: number } | null }>
}

async function readJson<T>(response: Response): Promise<T> {
  const body = await response.json()
  if (!response.ok) throw new Error(typeof body.detail === 'string' ? body.detail : JSON.stringify(body.detail))
  return body as T
}

export default function BusinessModels({ imports }: { imports: ImportBatch[] }) {
  const [selectedImport, setSelectedImport] = useState('')
  const [split, setSplit] = useState('experiment')
  const [strategy, setStrategy] = useState('oof_adaptive')
  const [target, setTarget] = useState('paid_rate')
  const [calibration, setCalibration] = useState('both')
  const [intervalAlpha, setIntervalAlpha] = useState('')
  const [featureFiles, setFeatureFiles] = useState<File[]>([])
  const [reconciliations, setReconciliations] = useState<ReconciliationListItem[]>([])
  const [selectedReconciliationId, setSelectedReconciliationId] = useState('')
  const [models, setModels] = useState<ModelListItem[]>([])
  const [selectedModel, setSelectedModel] = useState<ModelSummary | null>(null)
  const [busy, setBusy] = useState(false)
  const [error, setError] = useState('')
  const importSha = imports.some(item => item.sha256 === selectedImport) ? selectedImport : (imports[0]?.sha256 ?? '')
  const matchingReconciliations = reconciliations.filter(item => item.outcome_source_sha256 === importSha)
  const reconciliationId = matchingReconciliations.some(item => item.id === selectedReconciliationId) ? selectedReconciliationId : ''

  useEffect(() => {
    fetch('/api/business-models').then(response => {
      if (response.status === 404) throw new Error('当前后端尚未加载业务模型中心接口，请按 README 重新启动服务。')
      return readJson<ModelListItem[]>(response)
    }).then(setModels).catch(cause => setError(String(cause)))
    fetch('/api/business-reconciliations').then(readJson<ReconciliationListItem[]>).then(setReconciliations).catch(cause => setError(String(cause)))
  }, [])

  async function selectModel(id: string) {
    setBusy(true); setError('')
    try { setSelectedModel(await readJson<ModelSummary>(await fetch(`/api/business-models/${id}`))) }
    catch (cause) { setError(String(cause)) }
    finally { setBusy(false) }
  }

  async function train() {
    if (!importSha) return
    setBusy(true); setError('')
    try {
      const form = new FormData()
      form.append('import_sha256', importSha)
      form.append('split', split)
      form.append('strategy', strategy)
      form.append('target', target)
      form.append('calibration', calibration)
      if (intervalAlpha) form.append('prediction_interval_alpha', intervalAlpha)
      if (reconciliationId) form.append('reconciliation_id', reconciliationId)
      for (const file of featureFiles) form.append('feature_files', file)
      const summary = await readJson<ModelSummary>(await fetch('/api/business-models/train', { method: 'POST', body: form }))
      setSelectedModel(summary)
      setModels(await readJson<ModelListItem[]>(await fetch('/api/business-models')))
    } catch (cause) { setError(String(cause)) }
    finally { setBusy(false) }
  }

  const manifest = selectedModel?.manifest
  const filesBase = selectedModel && `/api/business-models/${selectedModel.id}/files`
  return <section className="card">
    <div className="section-title"><span className="step">03</span><div><h2>业务模型训练与留出评测</h2><p>从已导入计数训练；测试集预测与标签分开保存，可下载后独立复算。</p></div></div>
    {imports.length ? <>
      <div className="grid two">
        <label>业务导入批次<select value={importSha} disabled={busy} onChange={event => setSelectedImport(event.target.value)}>{imports.map(item => <option key={item.sha256} value={item.sha256}>{item.filename} · {item.row_count} 行</option>)}</select></label>
        <label>独立留出方式<select value={split} disabled={busy} onChange={event => setSplit(event.target.value)}><option value="experiment">按原始实验留出（推荐）</option><option value="sku">按新 SKU 留出</option><option value="time">按时间留出</option></select></label>
      </div>
      <details style={{ margin: '12px 0' }}>
        <summary className="collapse-summary">高级训练选项（Grouped OOF 无损校准、级联 NetCVR、预测区间与 AI 特征消融）</summary>
        <div className="grid two" style={{ marginTop: 12 }}>
          <label>训练与校准架构<select value={strategy} disabled={busy} onChange={event => setStrategy(event.target.value)}><option value="oof_adaptive">Grouped OOF + PairwiseDeltaGLM + 无损保形区间（v1.0 推荐）</option><option value="legacy_split">经典三重分组切分（v0.4 兼容）</option></select></label>
          <label>预测目标<select value={target} disabled={busy} onChange={event => setTarget(event.target.value)}><option value="paid_rate">毛支付转化率（Gross CVR）</option><option value="net_paid_rate">双塔级联净转化率（NetCVR，需退单/净支付列）</option></select></label>
          <label>概率校准<select value={calibration} disabled={busy} onChange={event => setCalibration(event.target.value)}><option value="both">Platt 与 Isotonic（推荐）</option><option value="none">不校准</option></select></label>
          <label>预测区间 alpha（可选）<input type="number" min="0.01" max="0.99" step="0.01" value={intervalAlpha} disabled={busy} onChange={event => setIntervalAlpha(event.target.value)} placeholder="留空不生成；如 0.1 表示 90% 覆盖" /></label>
          <label className="upload">{featureFiles.length ? `已选 AI 特征 ${featureFiles.length} 份` : '上传 AI 特征 CSV（支持 SSR / 理解偏差 / 三维量表消融）'}<input type="file" accept=".csv,text/csv" multiple disabled={busy} onChange={event => setFeatureFiles(Array.from(event.target.files ?? []))} /></label>
          {matchingReconciliations.length > 0 && <label>冻结特征来源<select value={reconciliationId} disabled={busy} onChange={event => setSelectedReconciliationId(event.target.value)}><option value="">本批次单独生成的特征</option>{matchingReconciliations.map(item => <option key={item.id} value={item.id}>已核验回流包 {item.id.slice(0, 8)} · {new Date(item.created_at).toLocaleString('zh-CN')}</option>)}</select></label>}
        </div>
        <p className="muted">Grouped OOF 模式将开发集样本利用率提升至 75%～80%，剔除字符长度伪特征，并按独立实验组数 G 自动限制模型复杂度。</p>
      </details>
      <button className="primary" disabled={busy || !importSha || (!!intervalAlpha && !(Number(intervalAlpha) > 0 && Number(intervalAlpha) < 1))} onClick={train}>{busy ? '处理中…' : '训练并评测'}</button>
    </> : <p className="empty">先导入具有独立实验或商品组的业务数据。</p>}
    {error && <p className="error">{error}</p>}
    <h3 className="subheading">已保存模型</h3>
    {models.length ? models.map(item => <div className="history-row" key={item.id}><div><strong>{imports.find(batch => batch.sha256 === item.source_sha256)?.filename ?? item.source_sha256.slice(0, 12)} · {item.split.mode} 留出</strong><small>{new Date(item.created_at).toLocaleString('zh-CN')} · 训练 {item.split.train_rows} 行 / 测试 {item.split.test_rows} 行 · {item.evaluation_status} · {item.id}</small></div><button className="subtle-button" disabled={busy} onClick={() => selectModel(item.id)}>查看留出结果</button></div>) : <p className="empty">还没有训练模型。</p>}
    {selectedModel && manifest && filesBase && <div className="results"><h3>冻结留出结果 · {selectedModel.id}</h3><p className="muted">训练来源 {manifest.source_sha256} · 模型文件 SHA-256 {manifest.model_sha256} · 能力状态 {manifest.evaluation_status}。{manifest.scope}</p>{manifest.sample_size_guardrail && <p className="notice"><strong>小样本自适应路由（{manifest.sample_size_guardrail.tier}，独立开发组 G={manifest.sample_size_guardrail.development_independent_groups}，推荐模型：{manifest.sample_size_guardrail.recommended_model}）</strong>：{manifest.sample_size_guardrail.note}</p>}<p className="muted">架构：{manifest.training_strategy ?? 'legacy_split'} · 目标：{manifest.target ?? 'paid_rate'} · 校准：{manifest.calibration.method}；区间：{manifest.prediction_interval ? `名义覆盖 ${(manifest.prediction_interval.nominal_coverage * 100).toFixed(1)}%（${manifest.prediction_interval.method ?? 'split'}）` : '未生成'}。本表指标来自独立复算器对测试集文件的计算，不表示目标业务已验证。</p>{Object.entries(manifest.ai_feature_batches).map(([family, batch]) => <p className="muted" key={family}>{family} 特征来源 {batch.source_sha256 ?? manifest.source_sha256}{batch.frozen_reconciliation_id && ` · 冻结回流包 ${batch.frozen_reconciliation_id} · 预测 SHA-256 ${batch.forecast_sha256}`}</p>)}<div className="business-exports"><a href={`${filesBase}/manifest.json`} download>训练清单</a><a href={`${filesBase}/models.joblib`} download>模型文件</a><a href={`${filesBase}/test-labels.csv`} download>分离测试标签</a>{Object.keys(manifest.ai_feature_batches).map(family => <a key={family} href={`${filesBase}/features-${family}.csv`} download>{family} 特征原文件</a>)}</div><div className="table-wrap"><table><thead><tr><th>模型</th><th>Log Loss ↓</th><th>Brier ↓</th><th>ECE ↓</th><th>案例误差 ↓</th><th>区间行覆盖</th><th>预测文件</th></tr></thead><tbody>{Object.entries(selectedModel.holdout_evaluations).map(([name, result]) => <tr key={name}><td>{name}</td><td>{result.metrics.log_loss_per_visitor.toFixed(4)}</td><td>{result.metrics.brier_score_per_visitor.toFixed(4)}</td><td>{result.metrics.ece_10_bins.toFixed(4)}</td><td>{(result.metrics.campaign_macro_absolute_rate_error * 100).toFixed(2)} 个百分点</td><td>{result.prediction_interval_evaluation ? `${(result.prediction_interval_evaluation.row_coverage * 100).toFixed(1)}%` : '—'}</td><td><a href={`${filesBase}/${name}-predictions.csv`} download>下载</a></td></tr>)}</tbody></table></div></div>}
  </section>
}
