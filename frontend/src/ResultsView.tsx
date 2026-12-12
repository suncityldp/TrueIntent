import { useEffect, useState } from 'react'
import OutcomeAnalysis from './OutcomeAnalysis'
import OutcomeHistory from './OutcomeHistory'
import { api, fmt, type ExperimentResult, type FollowupRecord, type Outcome, type ProviderConfig } from './types'

const flagLabels: Record<string, string> = {
  collapsed_anchor_polarity: '极性锚点塌缩（L1 与 L5 余弦过于接近）',
  non_monotonic_anchor_geometry: '五级锚点序结构非单调',
  narrow_similarity_spread: '回复与锚点相似度跨度过窄（易放大噪声）',
  high_anchor_set_disagreement: '多套中文锚点分差过大',
}

type Props = {
  result: ExperimentResult
  provider: ProviderConfig
  busy: boolean
  outcome: Outcome
  onOutcomeChange: (next: Outcome) => void
  onSaveOutcome: () => void
  onLockPrediction: () => void
  onReplay: () => void
  onRetryFailed: () => void
  onGenerateForBarriers: (barriers: string[]) => void
  onDownloadSsrFeatures: (file: File) => void
}

export default function ResultsView({
  result,
  provider,
  busy,
  outcome,
  onOutcomeChange,
  onSaveOutcome,
  onLockPrediction,
  onReplay,
  onRetryFailed,
  onGenerateForBarriers,
  onDownloadSsrFeatures,
}: Props) {
  const [detailTab, setDetailTab] = useState<'responses' | 'followup' | 'segments' | 'outcomes' | 'export'>('responses')
  const [simFile, setSimFile] = useState<File | null>(null)
  const [filterVariant, setFilterVariant] = useState<string>('ALL')
  const [followupVariantId, setFollowupVariantId] = useState<string>(result.input.variants[0]?.id ?? 'A')
  const [followupQuestion, setFollowupQuestion] = useState<string>('如果明确承诺“免打孔安装 + 7 天无理由包运费退换”，你现在会考虑下单吗？')
  const [followupBusy, setFollowupBusy] = useState(false)
  const [followupError, setFollowupError] = useState('')
  const [followups, setFollowups] = useState<FollowupRecord[]>([])

  useEffect(() => {
    setFollowupVariantId(result.input.variants[0]?.id ?? 'A')
    api<{ followups: FollowupRecord[] }>(`/api/experiments/${result.id}/followups`)
      .then(res => setFollowups(res.followups))
      .catch(() => setFollowups([]))
  }, [result.id])

  async function runFollowupProbe() {
    if (!followupQuestion.trim()) return
    setFollowupBusy(true)
    setFollowupError('')
    try {
      const created = await api<FollowupRecord>(`/api/experiments/${result.id}/followup`, {
        method: 'POST',
        headers: { 'Content-Type': 'application/json' },
        body: JSON.stringify({
          question: followupQuestion.trim(),
          variant_id: followupVariantId,
          max_personas: 5,
          provider: {
            ...result.input.provider,
            ...provider,
            chat_model: provider.chat_model || result.input.provider.chat_model,
            embedding_model: provider.embedding_model || result.input.provider.embedding_model,
          },
        }),
      })
      setFollowups(prev => [created, ...prev])
    } catch (cause) {
      setFollowupError(String(cause))
    } finally {
      setFollowupBusy(false)
    }
  }

  const uncertainty = result.summary.uncertainty
  const currentInterpretation = uncertainty?.interpretation_version === 1
  const leaderId = currentInterpretation && uncertainty.confidence_level === 'high_separation'
    ? uncertainty.top_pair?.leader_id
    : undefined

  const topBarriers = Array.from(
    new Set(result.summary.variants.flatMap(v => v.barriers.map(([text]) => text))),
  ).slice(0, 5)

  // Compute segment x variant mean SSR table
  const personaById = new Map((result.input.personas ?? []).map(p => [p.id, p]))
  const segments = Array.from(new Set((result.input.personas ?? []).map(p => p.segment)))
  const segmentMatrix = segments.map(segment => {
    const scoresByVariant: Record<string, number | null> = {}
    for (const v of result.input.variants) {
      const matched = result.records.filter(
        r => r.status === 'ok' && r.variant_id === v.id && personaById.get(r.persona_id)?.segment === segment && r.ssr,
      )
      scoresByVariant[v.id] = matched.length
        ? matched.reduce((sum, r) => sum + (r.ssr?.expected_intent_score ?? 0), 0) / matched.length
        : null
    }
    return { segment, scoresByVariant }
  })

  const filteredRecords = filterVariant === 'ALL'
    ? result.records
    : result.records.filter(r => r.variant_id === filterVariant)

  const diag = result.ssr_diagnostics

  return (
    <section className="section-block results-section" id="results">
      <div className="section-head">
        <div>
          <h2>实验结果 · {result.input.product.title}</h2>
          <p className="muted-inline">
            {new Date(result.created_at).toLocaleString('zh-CN')} · 完整配对 {result.summary.paired_persona_count}/{result.summary.total_persona_count} 人 · 探索性购买意向（非真实转化承诺）
          </p>
        </div>
        <div className="action-row">
          {topBarriers.length > 0 && (
            <button className="subtle-button" disabled={busy} onClick={() => onGenerateForBarriers(topBarriers)}>
              针对高频障碍生成改进文案
            </button>
          )}
          <button className="subtle-button" disabled={busy} onClick={onReplay}>
            重放 SSR 计算
          </button>
        </div>
      </div>

      {diag && diag.status === 'degraded_embedding_separation' && (
        <div className="notice warn">
          <strong>SSR 中文向量空间预警（可能存在测量失真）</strong>
          <p>
            检出问题：{diag.health_flags.map(flag => flagLabels[flag] ?? flag).join('；')}。
            首尾极性余弦 <span className="num">{fmt(diag.mean_polar_cosine_l1_l5, 4)}</span> ·
            序单调率 <span className="num">{fmt(diag.ordinal_monotonicity_rate * 100, 1)}%</span> ·
            平均相似度跨度 <span className="num">{fmt(diag.mean_similarity_spread, 4)}</span> ·
            锚点组分差 <span className="num">{fmt(diag.mean_anchor_set_disagreement, 3)}</span>。
            建议在模型设置中更换中文强向量模型（如 BGE-M3 / Qwen3-Embedding）并对比 zh-v0.2 锚点。
          </p>
        </div>
      )}

      {result.replayed_from && (
        <div className="notice">
          已从历史向量与原始响应零成本重算（新调用 0 次；校验 {result.replay_execution?.verified_cache_keys ?? 0} 条缓存键）。
        </div>
      )}

      {result.records.some(r => r.status === 'failed') && (
        <div className="notice warn">
          <strong>{result.records.filter(r => r.status === 'failed').length} 条消费者响应失败</strong>
          <div className="action-row" style={{ marginTop: 8 }}>
            <button
              className="subtle-button"
              disabled={busy || !!result.prediction_lock || result.outcomes.length > 0}
              onClick={onRetryFailed}
            >
              仅重跑失败项
            </button>
          </div>
        </div>
      )}

      {result.pairwise_summary && (() => {
        const pw = result.pairwise_summary
        const pba = pw.position_bias_audit
        return (
          <div className={pba?.position_bias_alert ? 'notice warn' : 'notice'}>
            <strong>
              双盲顺序对冲成对比较 · {pw.dual_pass_counterbalanced ? '双通正反互换' : '群内交替展示'}
            </strong>
            <p>
              {pw.valid_personas === 0 ? '没有完整评判，无法比较。' : <>
                各方案加权胜率：{pw.variants.map(vid => `${vid} ${Math.round((pw.win_rate_by_variant[vid] ?? 0) * 100)}%`).join(' / ')} ·
                中立/平局率 {pw.neither_or_tie_rate == null ? '—' : Math.round(pw.neither_or_tie_rate * 100) + '%'}
              </>}
              {pw.valid_personas != null && pw.valid_personas < pw.executed_personas && ` · 完整评判 ${pw.valid_personas}/${pw.executed_personas}`}
              {!!pw.unbalanced_segments?.length && ' · 群内顺序权重不平衡，仅作描述'}
              {pba && (
                <>
                  {' '}· 首位置「方案甲」占比 <span className="num">{pba.jia_share_among_decided == null ? '—' : `${(pba.jia_share_among_decided * 100).toFixed(1)}%`}</span>
                  （精确二项 p=<span className="num">{pba.two_sided_binomial_p_value}</span>
                  {pba.position_bias_alert ? ' · 已触发位置偏置告警' : ' · 总体未触发顺位告警'}）
                </>
              )}
            </p>
          </div>
        )
      })()}

      <div className="result-grid">
        {result.summary.variants.map(v => {
          const leads = v.id === leaderId
          const variantMeta = result.input.variants.find(item => item.id === v.id)
          const effectivePrice = variantMeta?.offer?.final_price ?? result.input.product.final_price
          const effectiveBenefits = variantMeta?.offer?.benefits ?? result.input.product.benefits
          return (
            <div className={`result-card${leads ? ' leading' : ''}`} key={v.id}>
              <div className="result-card-top">
                <span>方案 {v.id}{leads ? ' · 模拟意向领先' : ''}</span>
                <span className="muted-inline">{v.valid_count} 条有效</span>
              </div>
              <h3>{v.name}</h3>
              <p className="muted-inline">到手价 ¥{effectivePrice} · {effectiveBenefits || '默认权益'}</p>
              <div className="score-row">
                <div className="big-number num">{fmt(v.expected_intent_score)} <small>/ 5</small></div>
                {v.mean_intent_score_0_100 != null && (
                  <div className="score-meta">
                    <span>0–100 精细均分</span>
                    <strong className="num">{fmt(v.mean_intent_score_0_100, 1)}</strong>
                  </div>
                )}
                <div className="score-meta">
                  <span>4–5 级高意向占比</span>
                  <strong className="num">
                    {v.top_two_box_probability == null ? '—' : `${Math.round(v.top_two_box_probability * 100)}%`}
                  </strong>
                </div>
              </div>
              <div className="bars">
                {v.intent_distribution?.map((val, idx) => (
                  <div className="bar-row" key={idx}>
                    <span>{idx + 1} 级</span>
                    <div><i style={{ width: `${Math.max(1, val * 100)}%` }} /></div>
                    <b className="num">{Math.round(val * 100)}%</b>
                  </div>
                )) || <p className="muted-inline">缺少完整配对样本</p>}
              </div>
              <div className="barriers-box">
                <strong>主要购买障碍</strong>
                <p>{v.barriers.length ? v.barriers.map(([text, count]) => `${text}（${count}）`).join(' · ') : '未记录明显障碍'}</p>
              </div>
            </div>
          )
        })}
      </div>

      <div className="meta-strip">
        {result.resource_usage && (
          <span>
            调用 {result.resource_usage.chat_calls_succeeded}/{result.resource_usage.chat_calls_attempted} 次 ·
            耗时 {fmt(result.resource_usage.chat_latency_seconds, 1)}s
            {(result.scoring_mode ?? result.summary.scoring_mode) === 'direct_likert' ? ' · 免向量 Direct Likert 模式' : ''}
            {(result.resource_usage.vision_images_sent ?? 0) > 0 ? ` · VLM 视觉读图 ${result.resource_usage.vision_images_sent} 次` : ''}
            {(result.resource_usage.chat_cache_hits ?? 0) > 0 || (result.resource_usage.embedding_cache_hits ?? 0) > 0
              ? ` · 缓存命中 ${result.resource_usage.chat_cache_hits ?? 0} 聊天 / ${result.resource_usage.embedding_cache_hits ?? 0} 向量`
              : ''}
            {result.resource_usage.chat_usage_reported_calls > 0
              ? ` · Token ${result.resource_usage.chat_prompt_tokens_reported.toLocaleString()} / ${result.resource_usage.chat_completion_tokens_reported.toLocaleString()}`
              : ''}
          </span>
        )}
        <span>目标：{result.summary.measurement_target ?? '购买意向'} · 实验 ID：{result.id}</span>
      </div>

      {uncertainty && (
        <div className={`notice${leaderId ? '' : ' warn'}`}>
          <strong>{currentInterpretation ? (leaderId ? '模拟意向有区分' : '暂无法区分方案') : '历史结果 · 重放后可按当前口径判读'}</strong>
          {currentInterpretation && <p>{uncertainty.verdict_text}</p>}
          <p>模拟有效样本量 ESS {fmt(uncertainty.equivalent_human_sample_size, 1)}（假设 ρ={fmt(uncertainty.assumed_intra_model_correlation, 2)}）
            {uncertainty.paired_se != null && ` · 面板内配对标准误 ${fmt(uncertainty.paired_se, 3)} 分`}</p>
        </div>
      )}

      {result.committee && (
        <div className={`notice${result.committee.consensus_status === 'conflict' ? ' warn' : ''}`}>
          <strong>
            多模型评委团共识度（{Math.round(result.committee.agreement_rate * 100)}% · {result.committee.model_count} 个模型）
          </strong>
          <p style={{ marginTop: 4 }}>{result.committee.consensus_summary}</p>
          <div className="table-wrap" style={{ marginTop: 8 }}>
            <table>
              <thead>
                <tr>
                  <th>评委模型</th>
                  <th>领先方案</th>
                  <th>领先分差 Δ</th>
                  {result.input.variants.map(v => <th key={v.id}>方案 {v.id}</th>)}
                </tr>
              </thead>
              <tbody>
                {result.committee.per_model.map(member => (
                  <tr key={`${member.base_url ?? ''}-${member.chat_model}`}>
                    <td>{member.label || member.chat_model}</td>
                    <td>{member.leader_variant_id ? `方案 ${member.leader_variant_id}` : '—'}</td>
                    <td className="num">{member.top_delta != null ? `+${fmt(member.top_delta, 3)}` : '—'}</td>
                    {result.input.variants.map(v => (
                      <td className="num" key={v.id}>{fmt(member.variant_scores[v.id])}</td>
                    ))}
                  </tr>
                ))}
              </tbody>
            </table>
          </div>
        </div>
      )}

      <div className="subtabs">
        <button className={detailTab === 'responses' ? 'active' : ''} onClick={() => setDetailTab('responses')}>
          逐人原始反馈（{result.records.length}）
        </button>
        <button className={detailTab === 'followup' ? 'active' : ''} onClick={() => setDetailTab('followup')}>
          追问犹豫顾客（{followups.length}）
        </button>
        <button className={detailTab === 'segments' ? 'active' : ''} onClick={() => setDetailTab('segments')}>
          分群意向对比
        </button>
        <button className={detailTab === 'outcomes' ? 'active' : ''} onClick={() => setDetailTab('outcomes')}>
          真实结果回流（{result.outcomes.length}）
        </button>
        <button className={detailTab === 'export' ? 'active' : ''} onClick={() => setDetailTab('export')}>
          预测锁定与 SSR 导出
        </button>
      </div>

      {detailTab === 'followup' && (
        <div className="form-stack">
          <div className="preview-box">
            <strong>定向假设追问（What-if 1 轮回访）</strong>
            <p className="muted-inline">
              自动召回指定方案下得分最低 / 最犹豫的最多 5 位画像，追问一条新承诺或改动条件，几秒检验改写方向是否真能打动他们。
            </p>
            <div className="grid two" style={{ marginTop: 8 }}>
              <label>
                追问目标方案
                <select value={followupVariantId} onChange={e => setFollowupVariantId(e.target.value)}>
                  {result.input.variants.map(v => (
                    <option key={v.id} value={v.id}>方案 {v.id} · {v.name}</option>
                  ))}
                </select>
              </label>
              <label>
                新增假设或补充承诺
                <input
                  value={followupQuestion}
                  onChange={e => setFollowupQuestion(e.target.value)}
                  placeholder="例如：如果赠送 2 年只换不修并支持 12 期免息，你会下单吗？"
                />
              </label>
            </div>
            {followupError && <div className="notice warn" style={{ marginTop: 8 }}>{followupError}</div>}
            <div style={{ marginTop: 10 }}>
              <button className="primary" disabled={busy || followupBusy || !followupQuestion.trim()} onClick={() => void runFollowupProbe()}>
                {followupBusy ? '正在追问犹豫顾客…' : '追问最犹豫的 5 位顾客'}
              </button>
            </div>
          </div>

          {followups.map(rec => (
            <div className="preview-box" key={rec.id}>
              <div className="row-between">
                <strong>方案 {rec.variant_id} · 「{rec.question}」</strong>
                <span className="muted-inline">
                  回访 {rec.probed_count} 人 · 态度松动/转化 {rec.reconsidered_count} 人 · 平均变化{' '}
                  {rec.mean_delta != null ? `${rec.mean_delta >= 0 ? '+' : ''}${fmt(rec.mean_delta, 3)}` : '—'}
                </span>
              </div>
              <div className="response-list" style={{ marginTop: 8 }}>
                {rec.items.map(item => (
                  <article key={`${rec.id}-${item.persona_id}`}>
                    <div className="response-head">
                      <b>{item.segment || item.persona_id}</b>
                      <span>{item.previous_action} → {item.followup_response.selected_action}</span>
                      <strong className="num">
                        {fmt(item.previous_score)} → {fmt(item.followup_score)}
                        {item.delta != null ? ` (${item.delta >= 0 ? '+' : ''}${fmt(item.delta, 2)})` : ''}
                      </strong>
                    </div>
                    <p>{item.followup_response.natural_response}</p>
                  </article>
                ))}
              </div>
            </div>
          ))}
        </div>
      )}

      {detailTab === 'responses' && (
        <div className="form-stack">
          <div className="segmented compact">
            <button className={filterVariant === 'ALL' ? 'active' : ''} onClick={() => setFilterVariant('ALL')}>全部方案</button>
            {result.input.variants.map(v => (
              <button key={v.id} className={filterVariant === v.id ? 'active' : ''} onClick={() => setFilterVariant(v.id)}>
                方案 {v.id} · {v.name}
              </button>
            ))}
          </div>
          <div className="response-list">
            {filteredRecords.map((record, i) => (
              <article key={`${record.persona_id}-${record.variant_id}-${i}`}>
                <div className="response-head">
                  <b>{personaById.get(record.persona_id)?.segment ?? record.persona_id}</b>
                  <span>方案 {record.variant_id}</span>
                  <span>{record.status === 'ok' ? record.response?.selected_action : '调用失败'}</span>
                  <strong className="num">{record.ssr ? `${fmt(record.ssr.expected_intent_score)} / 5` : '—'}</strong>
                </div>
                <p>{record.response?.natural_response || record.error}</p>
                {record.response?.purchase_barriers.length ? (
                  <small>障碍：{record.response.purchase_barriers.join(' · ')}</small>
                ) : null}
              </article>
            ))}
          </div>
        </div>
      )}

      {detailTab === 'segments' && (
        <div className="table-wrap">
          <table>
            <thead>
              <tr>
                <th>消费人群</th>
                {result.input.variants.map(v => (
                  <th key={v.id}>方案 {v.id} · {v.name}</th>
                ))}
              </tr>
            </thead>
            <tbody>
              {segmentMatrix.map(row => (
                <tr key={row.segment}>
                  <td>{row.segment}</td>
                  {result.input.variants.map(v => (
                    <td className="num" key={v.id}>{fmt(row.scoresByVariant[v.id])}</td>
                  ))}
                </tr>
              ))}
            </tbody>
          </table>
        </div>
      )}

      {detailTab === 'outcomes' && (
        <div className="form-stack">
          <p className="muted-inline">录入真实曝光、点击、访客与支付用户计数，系统将保存版本历史并自动复盘排序一致性。</p>
          <div className="grid three">
            <label>
              方案
              <select value={outcome.variant_id} onChange={e => onOutcomeChange({ ...outcome, variant_id: e.target.value })}>
                {result.input.variants.map(v => <option key={v.id} value={v.id}>{v.id} · {v.name}</option>)}
              </select>
            </label>
            <label>
              数据来源
              <input value={outcome.data_source} onChange={e => onOutcomeChange({ ...outcome, data_source: e.target.value })} placeholder="如：活动后台导出" />
            </label>
            <label>
              归因窗口
              <input value={outcome.attribution_window} onChange={e => onOutcomeChange({ ...outcome, attribution_window: e.target.value })} />
            </label>
            <label>
              统计开始
              <input type="date" value={outcome.measurement_start} onChange={e => onOutcomeChange({ ...outcome, measurement_start: e.target.value })} />
            </label>
            <label>
              统计结束
              <input type="date" value={outcome.measurement_end} onChange={e => onOutcomeChange({ ...outcome, measurement_end: e.target.value })} />
            </label>
            <label>
              独立访客数
              <input type="number" min="0" value={outcome.unique_visitors} onChange={e => onOutcomeChange({ ...outcome, unique_visitors: Number(e.target.value) })} />
            </label>
            <label>
              支付用户数
              <input type="number" min="0" value={outcome.paid_users} onChange={e => onOutcomeChange({ ...outcome, paid_users: Number(e.target.value) })} />
            </label>
            <label>
              曝光次数
              <input type="number" min="0" value={outcome.exposure_count} onChange={e => onOutcomeChange({ ...outcome, exposure_count: Number(e.target.value) })} />
            </label>
            <label>
              点击次数
              <input type="number" min="0" value={outcome.click_count} onChange={e => onOutcomeChange({ ...outcome, click_count: Number(e.target.value) })} />
            </label>
          </div>
          <details>
            <summary className="collapse-summary">随机实验分配口径（可选）</summary>
            <div className="grid two" style={{ marginTop: 12 }}>
              <label>
                随机分配用户数
                <input
                  type="number"
                  min="0"
                  value={outcome.assigned_users ?? ''}
                  onChange={e => onOutcomeChange({ ...outcome, assigned_users: e.target.value === '' ? null : Number(e.target.value) })}
                />
              </label>
              <label>
                分配单位
                <input
                  value={outcome.assignment_unit ?? ''}
                  onChange={e => onOutcomeChange({ ...outcome, assignment_unit: e.target.value || null })}
                  placeholder="例如：用户"
                />
              </label>
            </div>
          </details>
          <div>
            <button
              className="primary"
              onClick={onSaveOutcome}
              disabled={busy || !outcome.data_source || !outcome.measurement_start || !outcome.measurement_end}
            >
              保存真实结果
            </button>
          </div>

          {result.outcomes.length > 0 && (
            <div className="table-wrap">
              <table>
                <thead>
                  <tr><th>方案</th><th>曝光</th><th>点击</th><th>CTR</th><th>访客</th><th>支付</th><th>CVR</th><th>分配用户</th></tr>
                </thead>
                <tbody>
                  {result.outcomes.map(row => (
                    <tr key={row.variant_id}>
                      <td>{row.variant_id}</td>
                      <td className="num">{row.exposure_count}</td>
                      <td className="num">{row.click_count}</td>
                      <td className="num">{row.exposure_count ? `${fmt((row.click_count / row.exposure_count) * 100)}%` : '—'}</td>
                      <td className="num">{row.unique_visitors}</td>
                      <td className="num">{row.paid_users}</td>
                      <td className="num">{row.unique_visitors ? `${fmt((row.paid_users / row.unique_visitors) * 100)}%` : '—'}</td>
                      <td className="num">{row.assigned_users ?? '—'}</td>
                    </tr>
                  ))}
                </tbody>
              </table>
            </div>
          )}
          <OutcomeHistory
            key={`${result.id}:${outcome.variant_id}`}
            experimentId={result.id}
            variantId={outcome.variant_id}
            latestVersionId={result.outcomes.find(row => row.variant_id === outcome.variant_id)?.outcome_version_id}
          />
          {result.outcomes.length > 0 && (
            <OutcomeAnalysis key={result.id} experimentId={result.id} versions={result.outcomes} />
          )}
        </div>
      )}

      {detailTab === 'export' && (
        <div className="form-stack">
          <div className="preview-box">
            <strong>上线前预测快照锁定</strong>
            {result.prediction_lock ? (
              <p className="muted-inline">
                已锁定：{new Date(result.prediction_lock.locked_at).toLocaleString('zh-CN')} ·
                SHA-256 {result.prediction_lock.snapshot_sha256.slice(0, 16)}… ·
                {result.prediction_lock.matches_current_snapshot ? '快照匹配' : '快照不匹配'}
              </p>
            ) : (
              <div className="row-between" style={{ marginTop: 8 }}>
                <span className="muted-inline">在正式投放并录入真实结果前锁定，确保预测留痕不可篡改。</span>
                <button className="subtle-button" disabled={busy || result.outcomes.length > 0} onClick={onLockPrediction}>
                  锁定预测快照
                </button>
              </div>
            )}
          </div>

          <div className="preview-box">
            <strong>导出本次模拟的事前 SSR 特征 CSV</strong>
            <p className="muted-inline">上传对应的新方案事前输入 CSV，即可生成带实验 ID 与哈希签名的 SSR 五级特征文件，供「业务建模」使用。</p>
            <div className="action-row" style={{ marginTop: 10 }}>
              <label className="upload">
                {simFile?.name ?? '选择新方案输入 CSV'}
                <input type="file" accept=".csv,text/csv" disabled={busy} onChange={e => setSimFile(e.target.files?.[0] ?? null)} />
              </label>
              <button className="primary" disabled={busy || !simFile} onClick={() => simFile && onDownloadSsrFeatures(simFile)}>
                下载 SSR 特征 CSV
              </button>
            </div>
          </div>
        </div>
      )}
    </section>
  )
}
