import { useState } from 'react'

type ImportBatch = { sha256: string; filename: string; row_count: number }
type Metrics = {
  log_loss_per_visitor: number
  brier_score_per_visitor: number
  ece_10_bins: number
  campaign_macro_absolute_rate_error: number
  observed_paid_rate: number
  predicted_paid_rate: number
}
type Report = {
  id: string
  evaluation_status: string
  rows: number
  campaigns: number
  unique_visitors: number
  paid_users: number
  metrics: Metrics
  baseline_metrics?: Metrics
  log_loss_gain_vs_baseline?: number
  paired_campaign_bootstrap_95pct_interval?: number[]
  prediction_interval_evaluation?: {
    row_coverage: number
    campaign_all_rows_coverage: number
    experiment_all_rows_coverage?: number
    sku_all_rows_coverage?: number
    mean_width: number
  }
}

export default function BusinessEvaluation({ imports }: { imports: ImportBatch[] }) {
  const [selected, setSelected] = useState('')
  const [predictions, setPredictions] = useState<File | null>(null)
  const [report, setReport] = useState<Report | null>(null)
  const [error, setError] = useState('')
  const [busy, setBusy] = useState(false)
  const checksum = imports.some(item => item.sha256 === selected) ? selected : (imports[0]?.sha256 ?? '')
  const base = `/api/business-data/imports/${encodeURIComponent(checksum)}`

  async function evaluate() {
    if (!checksum || !predictions) return
    setBusy(true)
    setError('')
    setReport(null)
    try {
      const labels = await fetch(`${base}/aggregate-labels.csv`)
      if (!labels.ok) throw new Error(`读取聚合标签失败：HTTP ${labels.status}`)
      if (labels.headers.get('X-Source-SHA256') !== checksum) throw new Error('聚合标签来源与所选批次不一致')
      const form = new FormData()
      form.append('predictions', predictions)
      form.append('labels', new Blob([await labels.arrayBuffer()], { type: 'text/csv' }), 'aggregate-labels.csv')
      const response = await fetch('/api/evaluations/aggregate-conversion/run', { method: 'POST', body: form })
      const body = await response.json()
      if (!response.ok) throw new Error(typeof body.detail === 'string' ? body.detail : JSON.stringify(body.detail))
      setReport(body as Report)
    } catch (cause) {
      setError(String(cause))
    } finally {
      setBusy(false)
    }
  }

  return <section className="card">
    <div className="section-title"><span className="step">02</span><div><h2>聚合支付率独立复算</h2><p>从已导入批次导出事前字段，冻结预测后按原始计数复算。</p></div></div>
    {imports.length ? <>
      <label>导入批次<select value={checksum} disabled={busy} onChange={event => { setSelected(event.target.value); setReport(null); setError('') }}>
        {imports.map(item => <option key={item.sha256} value={item.sha256}>{item.filename} · {item.row_count} 行 · {item.sha256.slice(0, 12)}</option>)}
      </select></label>
      <div className="business-exports"><a href={`${base}/prediction-inputs.csv`} download={`prediction-inputs-${checksum.slice(0, 12)}.csv`}>下载事前预测输入</a><a href={`${base}/aggregate-labels.csv`} download={`aggregate-labels-${checksum.slice(0, 12)}.csv`}>下载聚合标签</a></div>
      <p className="muted">预测文件列：id,probability；可加 baseline_probability 或成对的 lower_probability、upper_probability。ID 须与预测输入一致。先冻结预测文件，再评测。访客为零的行不进入两份导出文件。</p>
      <label className="upload">{predictions ? predictions.name : '选择冻结预测 CSV'}<input type="file" accept=".csv,text/csv" disabled={busy} onChange={event => { setPredictions(event.target.files?.[0] ?? null); setReport(null); setError('') }} /></label>
      <div><button className="primary" disabled={busy || !predictions} onClick={evaluate}>{busy ? '复算中…' : '复算聚合支付率'}</button></div>
      {error && <p className="error">{error}</p>}
      {report && <div className="notice"><strong>复算完成 · {report.evaluation_status}</strong><p>{report.rows} 行 · {report.campaigns} 个案例 · 逐行访客合计 {report.unique_visitors} · 支付用户合计 {report.paid_users}</p><p>Log Loss {report.metrics.log_loss_per_visitor.toFixed(4)} · Brier {report.metrics.brier_score_per_visitor.toFixed(4)} · 10 桶 ECE {report.metrics.ece_10_bins.toFixed(4)}</p><p>案例宏平均绝对支付率误差 {(report.metrics.campaign_macro_absolute_rate_error * 100).toFixed(2)} 个百分点 · 观察支付率 {(report.metrics.observed_paid_rate * 100).toFixed(2)}% · 预测支付率 {(report.metrics.predicted_paid_rate * 100).toFixed(2)}%</p>{report.baseline_metrics && <p>基线 Log Loss {report.baseline_metrics.log_loss_per_visitor.toFixed(4)} · 相对基线改善 {report.log_loss_gain_vs_baseline?.toFixed(4)}{report.paired_campaign_bootstrap_95pct_interval && ` · 案例 Bootstrap 95% 区间 [${report.paired_campaign_bootstrap_95pct_interval.map(value => value.toFixed(4)).join(', ')}]`}</p>}{report.prediction_interval_evaluation && <p>观测支付率区间：行覆盖率 {(report.prediction_interval_evaluation.row_coverage * 100).toFixed(1)}% · 案例整组覆盖率 {(report.prediction_interval_evaluation.campaign_all_rows_coverage * 100).toFixed(1)}%{report.prediction_interval_evaluation.experiment_all_rows_coverage != null && ` · 实验整组 ${(report.prediction_interval_evaluation.experiment_all_rows_coverage * 100).toFixed(1)}%`}{report.prediction_interval_evaluation.sku_all_rows_coverage != null && ` · SKU 整组 ${(report.prediction_interval_evaluation.sku_all_rows_coverage * 100).toFixed(1)}%`} · 平均宽度 {(report.prediction_interval_evaluation.mean_width * 100).toFixed(2)} 个百分点。名义水平及适用范围按训练清单核验。</p>}<small>报告 ID：{report.id}。本结果仅验证上传文件的指标；业务来源、预测时间与统计口径需另行核验。</small></div>}
    </> : <p className="empty">先导入业务数据，再导出预测输入。</p>}
  </section>
}
