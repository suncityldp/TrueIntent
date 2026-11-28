import { useEffect, useState } from 'react'

type Observation = {
  variant_id: string
  name: string
  expected_intent_score: number | null
  observed_paid_rate: number | null
  observed_paid_rate_gap_vs_first_variant_percentage_points?: number
}
type Report = {
  status: string
  reason: string
  evaluation_status: string
  prediction_lock_sha256: string | null
  selected_by_intent?: string
  observed_paid_rate_winners?: string[]
  top_choice_matches_observed?: boolean
  observed_decision_regret_percentage_points?: number
  pairwise_direction_correct?: number
  pairwise_direction_compared?: number
  observations: Observation[]
  prediction_error_reason: string
}

export default function OutcomeAnalysis({ experimentId, versions }: { experimentId: string; versions: { variant_id: string; outcome_version_id?: string }[] }) {
  const [report, setReport] = useState<Report | null>(null)
  const [error, setError] = useState('')
  const versionKey = versions.map(row => `${row.variant_id}:${row.outcome_version_id ?? ''}`).join('|')

  useEffect(() => {
    let active = true
    setReport(null)
    setError('')
    fetch(`/api/experiments/${encodeURIComponent(experimentId)}/outcome-analysis`)
      .then(async response => {
        if (!response.ok) throw new Error('结果复盘读取失败')
        return await response.json() as Report
      })
      .then(value => { if (active) { setReport(value); setError('') } })
      .catch(cause => { if (active) { setReport(null); setError(String(cause)) } })
    return () => { active = false }
  }, [experimentId, versionKey])

  return <div className="outcome-panel">
    <h3>意向初筛与观测结果复盘</h3>
    <p>按最新结果修订记录计算。支付率差值和决策损失只描述用户提供的计数，不代表随机实验增量。</p>
    {error && <p className="error">{error}</p>}
    {report && <>
      {report.status === 'descriptive_comparison' ? <>
        <div className="notice">意向初筛首选：{report.selected_by_intent}；观测支付率最高：{report.observed_paid_rate_winners?.join('、')}。{report.top_choice_matches_observed ? '首选与观测最高方案一致。' : '首选与观测最高方案不一致。'}观测决策损失 {report.observed_decision_regret_percentage_points?.toFixed(2)} 个百分点；可比较的两两顺序 {report.pairwise_direction_correct}/{report.pairwise_direction_compared} 一致。</div>
        <div className="table-wrap"><table><thead><tr><th>方案</th><th>探索性意向分数</th><th>观测支付率</th><th>相对首方案观测差值</th></tr></thead><tbody>
          {report.observations.map(row => <tr key={row.variant_id}><td>{row.variant_id} · {row.name}</td><td>{row.expected_intent_score?.toFixed(2) ?? '—'}</td><td>{row.observed_paid_rate == null ? '—' : `${(row.observed_paid_rate * 100).toFixed(2)}%`}</td><td>{row.observed_paid_rate_gap_vs_first_variant_percentage_points?.toFixed(2)} 个百分点</td></tr>)}
        </tbody></table></div>
      </> : <div className="notice">暂不比较方案顺序：{report.reason}</div>}
      <p className="muted">用户录入数据的探索性复盘。{report.prediction_lock_sha256 ? `本地预测锁定 ${report.prediction_lock_sha256.slice(0, 12)}…；仍须核对外部上线时间。` : '未保存本地预测锁定凭证。'}{report.prediction_error_reason}</p>
    </>}
  </div>
}
