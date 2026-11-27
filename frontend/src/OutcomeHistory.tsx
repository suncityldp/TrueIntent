import { useEffect, useState } from 'react'

type Version = {
  outcome_version_id?: string
  saved_at: string | null
  history_status?: string
  data_source: string
  exposure_count: number
  click_count: number
  unique_visitors: number
  paid_users: number
  assigned_users?: number | null
  assignment_unit?: string | null
}

export default function OutcomeHistory({ experimentId, variantId, latestVersionId }: { experimentId: string; variantId: string; latestVersionId?: string }) {
  const [versions, setVersions] = useState<Version[] | null>(null)
  const [error, setError] = useState('')

  async function reload() {
    try {
      const response = await fetch(`/api/experiments/${encodeURIComponent(experimentId)}/outcomes/${encodeURIComponent(variantId)}/history`)
      if (!response.ok) throw new Error('结果修订记录读取失败')
      setVersions(await response.json() as Version[])
      setError('')
    } catch (cause) { setError(String(cause)) }
  }

  useEffect(() => { if (versions !== null) void reload() }, [latestVersionId])

  return <div>
    <button className="subtle-button" onClick={() => void reload()}>查看方案 {variantId} 的结果修订记录</button>
    {error && <p className="error">{error}</p>}
    {versions && (versions.length ? <div className="table-wrap"><table><thead><tr><th>保存时间</th><th>来源</th><th>曝光</th><th>点击</th><th>独立访客</th><th>支付用户</th><th>分配用户及单位</th></tr></thead><tbody>
      {versions.map((version, index) => <tr key={version.outcome_version_id ?? index}>
        <td>{version.saved_at ? new Date(version.saved_at).toLocaleString('zh-CN') : '旧记录，时间未知'}<br /><small>{version.outcome_version_id ?? '旧版未编号'}</small></td>
        <td>{version.data_source}</td><td>{version.exposure_count}</td><td>{version.click_count}</td><td>{version.unique_visitors}</td><td>{version.paid_users}</td><td>{version.assigned_users == null ? '—' : `${version.assigned_users} ${version.assignment_unit ?? ''}`}</td>
      </tr>)}
    </tbody></table></div> : <p className="muted">该方案尚无已保存结果。</p>)}
  </div>
}
