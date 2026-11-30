import { useEffect, useState } from 'react'
import ResearchResults from './ResearchResults'
import { api, fmt } from './types'

type BaselineScores = { log_loss: number; brier_score: number; roc_auc: number; ece_10_bins?: number }
type BenchmarkRunManifest = { id: string; benchmark_id: string; dataset_id: string; created_at: string; source_filename: string; source_sha256: string; split_version: string; preprocessing_version: string }
type SsrAuditReport = {
  report_version: string
  created_at: string
  aggregate_summary: {
    mean_polar_cosine_l1_l5: number
    mean_similarity_spread: number
    mean_anchor_set_disagreement: number
    health_flags: string[]
  }
  root_cause_findings: string[]
  recommended_next_checks: string[]
  controls: Record<string, {
    ok_records: number
    embedding_model: string
    ssr_diagnostics: {
      mean_polar_cosine_l1_l5: number
      ordinal_monotonicity_rate: number
      mean_similarity_spread: number
      mean_anchor_set_disagreement: number
    }
  }>
}

type DatasetKey = 'uci' | 'upworthy' | 'hillstrom' | 'taobao' | 'twin' | 'opera' | 'rees46' | 'completejourney'

export default function BenchmarkHub() {
  const [section, setSection] = useState<'ssr_audit' | 'controls' | 'baselines' | 'archive'>('ssr_audit')
  const [dataset, setDataset] = useState<DatasetKey>('rees46')
  const [ssrAudit, setSsrAudit] = useState<SsrAuditReport | null>(null)
  const [uci, setUci] = useState<any>(null)
  const [upworthy, setUpworthy] = useState<any>(null)
  const [hillstrom, setHillstrom] = useState<any>(null)
  const [hillstromRct, setHillstromRct] = useState<any>(null)
  const [taobao, setTaobao] = useState<any>(null)
  const [twin, setTwin] = useState<any>(null)
  const [opera, setOpera] = useState<any>(null)
  const [rees46, setRees46] = useState<any>(null)
  const [rees46NewSku, setRees46NewSku] = useState<any>(null)
  const [completeJourney, setCompleteJourney] = useState<any>(null)
  const [runs, setRuns] = useState<BenchmarkRunManifest[]>([])
  const [busy, setBusy] = useState(false)
  const [error, setError] = useState('')

  useEffect(() => {
    api<SsrAuditReport>('/api/research/ssr-root-cause-audit').then(setSsrAudit).catch(() => {})
    api<any>('/api/benchmarks/uci').then(setUci).catch(() => {})
    api<any>('/api/benchmarks/upworthy').then(setUpworthy).catch(() => {})
    api<any>('/api/benchmarks/hillstrom').then(setHillstrom).catch(() => {})
    api<any>('/api/research/hillstrom-email-rct').then(setHillstromRct).catch(() => {})
    api<any>('/api/benchmarks/taobao-intent').then(setTaobao).catch(() => {})
    api<any>('/api/benchmarks/twin-persona').then(setTwin).catch(() => {})
    api<any>('/api/benchmarks/opera-behavior').then(setOpera).catch(() => {})
    api<any>('/api/benchmarks/rees46-electronics').then(setRees46).catch(() => {})
    api<any>('/api/research/rees46-new-sku').then(setRees46NewSku).catch(() => {})
    api<any>('/api/research/completejourney-coupon-baseline').then(setCompleteJourney).catch(() => {})
    api<BenchmarkRunManifest[]>('/api/benchmark-runs').then(setRuns).catch(() => {})
  }, [])

  async function uploadBenchmark(endpoint: string, file: File, setter: (v: any) => void) {
    setBusy(true)
    setError('')
    try {
      const form = new FormData()
      form.append('file', file)
      setter(await api<any>(`/api/benchmarks/${endpoint}`, { method: 'POST', body: form }))
      setRuns(await api<BenchmarkRunManifest[]>('/api/benchmark-runs'))
    } catch (cause) {
      setError(String(cause))
    } finally {
      setBusy(false)
    }
  }

  return (
    <div className="form-stack">
      <div className="segmented" role="tablist" aria-label="研究与基准维度">
        <button className={section === 'ssr_audit' ? 'active' : ''} onClick={() => setSection('ssr_audit')}>
          SSR 中文失真根因诊断
        </button>
        <button className={section === 'controls' ? 'active' : ''} onClick={() => setSection('controls')}>
          本机 LLM 与控制实验
        </button>
        <button className={section === 'baselines' ? 'active' : ''} onClick={() => setSection('baselines')}>
          公开基准数据集（8 项）
        </button>
        <button className={section === 'archive' ? 'active' : ''} onClick={() => setSection('archive')}>
          上传运行归档（{runs.length}）
        </button>
      </div>

      {error && <div className="error">{error}</div>}

      {section === 'ssr_audit' && (
        <section className="section-block">
          <h2>中文 SSR 测量失真根因审计</h2>
          <p className="muted-inline">基于四项已保存控制日志（180 条有效回复与原向量）零新增调用复核，定位降价反降分与虚假补贴反高分的直接根因。</p>
          {ssrAudit ? (
            <div className="form-stack">
              <div className="kpi-grid">
                <div className="kpi-box">
                  <span>首尾极性余弦 cos(L1, L5)</span>
                  <strong className="num danger-text">{fmt(ssrAudit.aggregate_summary.mean_polar_cosine_l1_l5, 4)}</strong>
                  <small>越接近 1 说明极性越塌缩</small>
                </div>
                <div className="kpi-box">
                  <span>回复-锚点相似度跨度</span>
                  <strong className="num danger-text">{fmt(ssrAudit.aggregate_summary.mean_similarity_spread, 4)}</strong>
                  <small>低于 0.03 会被 min-subtract 放大噪声</small>
                </div>
                <div className="kpi-box">
                  <span>跨锚点组平均分差</span>
                  <strong className="num danger-text">{fmt(ssrAudit.aggregate_summary.mean_anchor_set_disagreement, 3)} 分</strong>
                  <small>1–5 分量表上两套锚点系统性偏移</small>
                </div>
              </div>

              <div className="notice warn">
                <strong>核心根因结论</strong>
                <ul>
                  {ssrAudit.root_cause_findings.map((finding, idx) => <li key={idx}>{finding}</li>)}
                </ul>
              </div>

              <div className="table-wrap">
                <table>
                  <thead>
                    <tr><th>控制实验</th><th>向量模型</th><th>样本数</th><th>极性余弦</th><th>序单调通过率</th><th>相似度跨度</th><th>锚点分差</th></tr>
                  </thead>
                  <tbody>
                    {Object.entries(ssrAudit.controls).map(([key, item]) => (
                      <tr key={key}>
                        <td>{key}</td>
                        <td>{item.embedding_model}</td>
                        <td className="num">{item.ok_records}</td>
                        <td className="num">{fmt(item.ssr_diagnostics.mean_polar_cosine_l1_l5, 4)}</td>
                        <td className="num">{fmt(item.ssr_diagnostics.ordinal_monotonicity_rate * 100, 1)}%</td>
                        <td className="num">{fmt(item.ssr_diagnostics.mean_similarity_spread, 4)}</td>
                        <td className="num">{fmt(item.ssr_diagnostics.mean_anchor_set_disagreement, 3)}</td>
                      </tr>
                    ))}
                  </tbody>
                </table>
              </div>

              <div className="preview-box">
                <strong>下一步验证建议（CLI 压测入口已就绪）</strong>
                <ul>
                  {ssrAudit.recommended_next_checks.map((step, idx) => <li key={idx}>{step}</li>)}
                </ul>
              </div>
            </div>
          ) : (
            <p className="muted-inline">尚未生成 SSR 根因审计报告。</p>
          )}
        </section>
      )}

      {section === 'controls' && <ResearchResults />}

      {section === 'baselines' && (
        <section className="section-block">
          <div className="section-head">
            <div>
              <h2>公开数据基线库</h2>
              <p className="muted-inline">按数据集切换查看留出指标与适用边界；支持上传原文件生成独立可核验运行包。</p>
            </div>
            <select aria-label="选择公开数据集" value={dataset} onChange={e => setDataset(e.target.value as DatasetKey)} style={{ maxWidth: 280 }}>
              <option value="rees46">REES46 · 电子家电浏览购买</option>
              <option value="completejourney">84.51° completejourney · 优惠券购买</option>
              <option value="uci">UCI · 购物会话转化</option>
              <option value="upworthy">Upworthy · 标题 A/B 排序</option>
              <option value="hillstrom">Hillstrom · 随机邮件增量</option>
              <option value="opera">OPeRA · 下一步购物行为</option>
              <option value="taobao">Taobao · 真人意向与点击</option>
              <option value="twin">Twin-2K-500 · 真人重测</option>
            </select>
          </div>

          {dataset === 'rees46' && (
            <div className="form-stack">
              <div className="row-between">
                <strong>REES46 电子与家电首次浏览后购买事件</strong>
                <label className="upload">上传 electronics-events.csv.gz<input type="file" accept=".gz" disabled={busy} onChange={e => e.target.files?.[0] && void uploadBenchmark('rees46-electronics', e.target.files[0], setRees46)} /></label>
              </div>
              {rees46?.split && (
                <>
                  <p className="muted-inline">训练 {rees46.split.train_rows.toLocaleString()} 行 · 留出 {rees46.split.test_rows.toLocaleString()} 行（家电类 {rees46.appliance_test?.rows?.toLocaleString()} 行）</p>
                  <div className="table-wrap">
                    <table>
                      <thead><tr><th>方法</th><th>Log Loss ↓</th><th>Brier ↓</th><th>ROC AUC ↑</th></tr></thead>
                      <tbody>
                        <tr><td>训练集历史购买率</td><td className="num">{fmt(rees46.historical_frequency?.log_loss, 4)}</td><td className="num">{fmt(rees46.historical_frequency?.brier_score, 4)}</td><td className="num">{fmt(rees46.historical_frequency?.roc_auc, 4)}</td></tr>
                        <tr><td>品类/品牌/价格 Logistic</td><td className="num">{fmt(rees46.product_context_logistic?.log_loss, 4)}</td><td className="num">{fmt(rees46.product_context_logistic?.brier_score, 4)}</td><td className="num">{fmt(rees46.product_context_logistic?.roc_auc, 4)}</td></tr>
                      </tbody>
                    </table>
                  </div>
                  {rees46NewSku?.new_sku && (
                    <p className="muted-inline">
                      未见 SKU 诊断：{rees46NewSku.new_sku.distinct_skus.toLocaleString()} 款商品 / {rees46NewSku.new_sku.rows.toLocaleString()} 次首次浏览，Log Loss {fmt(rees46NewSku.new_sku.historical_frequency.log_loss, 5)} → {fmt(rees46NewSku.new_sku.product_context_logistic.log_loss, 5)}（ECE 未改善）。
                    </p>
                  )}
                </>
              )}
            </div>
          )}

          {dataset === 'completejourney' && (
            <div className="form-stack">
              <strong>84.51° completejourney Type B/C 收券家庭购买时间留出</strong>
              {completeJourney?.split ? (
                <>
                  <p className="muted-inline">训练 {completeJourney.split.train_campaigns.length} 活动（{completeJourney.split.train_rows} 行） · 留出 {completeJourney.split.test_campaigns.length} 活动（{completeJourney.split.test_rows} 行） · 跨期重叠家庭 {completeJourney.split.household_overlap} 户</p>
                  <div className="table-wrap">
                    <table>
                      <thead><tr><th>方法</th><th>Log Loss ↓</th><th>Brier ↓</th><th>ROC AUC ↑</th></tr></thead>
                      <tbody>
                        <tr><td>训练集历史购买率</td><td className="num">{fmt(completeJourney.historical_rate?.log_loss, 4)}</td><td className="num">{fmt(completeJourney.historical_rate?.brier_score, 4)}</td><td className="num">{fmt(completeJourney.historical_rate?.roc_auc, 4)}</td></tr>
                        <tr><td>活动前 90 天特征 Logistic</td><td className="num">{fmt(completeJourney.pre_campaign_logistic?.log_loss, 4)}</td><td className="num">{fmt(completeJourney.pre_campaign_logistic?.brier_score, 4)}</td><td className="num">{fmt(completeJourney.pre_campaign_logistic?.roc_auc, 4)}</td></tr>
                      </tbody>
                    </table>
                  </div>
                  <p className="muted-inline">{completeJourney.scope}</p>
                </>
              ) : <p className="muted-inline">尚未加载 completejourney 报告。</p>}
            </div>
          )}

          {dataset === 'uci' && (
            <div className="form-stack">
              <div className="row-between">
                <strong>UCI 购物会话购买预测（排除 PageValues）</strong>
                <label className="upload">上传 online_shoppers_intention.csv<input type="file" accept=".csv" disabled={busy} onChange={e => e.target.files?.[0] && void uploadBenchmark('uci', e.target.files[0], setUci)} /></label>
              </div>
              {uci?.rows && (
                <div className="table-wrap">
                  <table>
                    <thead><tr><th>方法</th><th>Log Loss ↓</th><th>Brier ↓</th><th>ROC AUC ↑</th><th>ECE ↓</th></tr></thead>
                    <tbody>
                      {([['历史频率', uci.historical_frequency], ['Logistic', uci.logistic_regression], ['Logistic + Platt', uci.logistic_platt_cv5], ['CatBoost', uci.catboost]] as [string, BaselineScores][]).filter(([, s]) => s).map(([label, s]) => (
                        <tr key={label}><td>{label}</td><td className="num">{fmt(s.log_loss, 4)}</td><td className="num">{fmt(s.brier_score, 4)}</td><td className="num">{fmt(s.roc_auc, 4)}</td><td className="num">{fmt(s.ece_10_bins, 4)}</td></tr>
                      ))}
                    </tbody>
                  </table>
                </div>
              )}
            </div>
          )}

          {dataset === 'upworthy' && (
            <div className="form-stack">
              <div className="row-between">
                <strong>Upworthy 同图标题点击排序</strong>
                <label className="upload">上传 exploratory CSV<input type="file" accept=".csv" disabled={busy} onChange={e => e.target.files?.[0] && void uploadBenchmark('upworthy', e.target.files[0], setUpworthy)} /></label>
              </div>
              {upworthy?.baselines && (
                <div className="table-wrap">
                  <table>
                    <thead><tr><th>方法</th><th>胜者准确率 ↑</th><th>平均决策损失 (pp) ↓</th></tr></thead>
                    <tbody>
                      {[['随机期望', upworthy.baselines.random_expected], ['较短标题', upworthy.baselines.shorter_headline], ['TF-IDF + Logistic', upworthy.baselines.pairwise_tfidf_logistic]].filter(([, r]) => r).map(([label, r]: any) => (
                        <tr key={label}><td>{label}</td><td className="num">{r.observed_pair_accuracy == null ? '—' : `${fmt(r.observed_pair_accuracy * 100, 1)}%`}</td><td className="num">{fmt(r.macro_observed_regret_percentage_points, 4)}</td></tr>
                      ))}
                    </tbody>
                  </table>
                </div>
              )}
            </div>
          )}

          {dataset === 'hillstrom' && (
            <div className="form-stack">
              <div className="row-between">
                <strong>Hillstrom 64,000 人随机邮件增量实验</strong>
                <label className="upload">上传 hillstorm_no_indices.csv.gz<input type="file" accept=".gz,.csv" disabled={busy} onChange={e => e.target.files?.[0] && void uploadBenchmark('hillstrom', e.target.files[0], setHillstrom)} /></label>
              </div>
              {hillstrom?.policy_values && (
                <div className="table-wrap">
                  <table>
                    <thead><tr><th>策略</th><th>留出双重稳健支付率</th></tr></thead>
                    <tbody>
                      <tr><td>不发邮件</td><td className="num">{fmt(hillstrom.policy_values.no_email.doubly_robust_conversion_rate * 100, 3)}%</td></tr>
                      <tr><td>训练集最优固定方案</td><td className="num">{fmt(hillstrom.policy_values.best_fixed_email_or_control_from_train.doubly_robust_conversion_rate * 100, 3)}%</td></tr>
                      <tr><td>个性化 T-Learner</td><td className="num">{fmt(hillstrom.policy_values.personalized_t_learner.doubly_robust_conversion_rate * 100, 3)}%</td></tr>
                    </tbody>
                  </table>
                </div>
              )}
              {hillstromRct?.effects_vs_no_email && (
                <div className="table-wrap">
                  <table>
                    <thead><tr><th>全量 64,000 人 RCT 分组</th><th>访问率差 (pp)</th><th>购买率差 (pp)</th><th>人均消费差 ($)</th></tr></thead>
                    <tbody>
                      {Object.entries(hillstromRct.effects_vs_no_email).map(([arm, eff]: [string, any]) => (
                        <tr key={arm}>
                          <td>{arm}</td>
                          <td className="num">+{fmt(eff.visit.difference * 100, 2)}</td>
                          <td className="num">+{fmt(eff.conversion.difference * 100, 3)}</td>
                          <td className="num">+{fmt(eff.spend.difference, 3)}</td>
                        </tr>
                      ))}
                    </tbody>
                  </table>
                </div>
              )}
            </div>
          )}

          {dataset === 'opera' && opera?.first_order_transition && (
            <div className="form-stack">
              <strong>OPeRA 筛选版下一步购物动作（{opera.test_actions} 个留出动作）</strong>
              <div className="table-wrap">
                <table>
                  <thead><tr><th>方法</th><th>Log Loss ↓</th><th>Top-1 准确率 ↑</th></tr></thead>
                  <tbody>
                    <tr><td>历史频率</td><td className="num">{fmt(opera.historical_frequency.log_loss, 4)}</td><td className="num">{fmt(opera.historical_frequency.top1_accuracy * 100, 1)}%</td></tr>
                    <tr><td>一阶行为转移</td><td className="num">{fmt(opera.first_order_transition.log_loss, 4)}</td><td className="num">{fmt(opera.first_order_transition.top1_accuracy * 100, 1)}%</td></tr>
                  </tbody>
                </table>
              </div>
              <p className="muted-inline">{opera.scope}</p>
            </div>
          )}

          {dataset === 'taobao' && (
            <div className="form-stack">
              <div className="row-between">
                <strong>淘宝调查：真人自报购买意向与推荐点击</strong>
                <label className="upload">上传 umap2020_TSD_Wang.csv<input type="file" accept=".csv" disabled={busy} onChange={e => e.target.files?.[0] && void uploadBenchmark('taobao-intent', e.target.files[0], setTaobao)} /></label>
              </div>
              {taobao?.baselines && (
                <div className="table-wrap">
                  <table>
                    <thead><tr><th>点击预测基线</th><th>Log Loss ↓</th><th>ROC AUC ↑</th></tr></thead>
                    <tbody>
                      <tr><td>历史点击率</td><td className="num">{fmt(taobao.baselines.historical_click_frequency.log_loss, 4)}</td><td className="num">{fmt(taobao.baselines.historical_click_frequency.roc_auc, 4)}</td></tr>
                      <tr><td>真人五级意向</td><td className="num">{fmt(taobao.baselines.human_purchase_intention_logistic.log_loss, 4)}</td><td className="num">{fmt(taobao.baselines.human_purchase_intention_logistic.roc_auc, 4)}</td></tr>
                      <tr><td>九项问卷量表</td><td className="num">{fmt(taobao.baselines.all_nine_survey_items_logistic.log_loss, 4)}</td><td className="num">{fmt(taobao.baselines.all_nine_survey_items_logistic.roc_auc, 4)}</td></tr>
                    </tbody>
                  </table>
                </div>
              )}
            </div>
          )}

          {dataset === 'twin' && (
            <div className="form-stack">
              <div className="row-between">
                <strong>Twin-2K-500 真人重测参照</strong>
                <label className="upload">上传三文件 ZIP<input type="file" accept=".zip" disabled={busy} onChange={e => e.target.files?.[0] && void uploadBenchmark('twin-persona', e.target.files[0], setTwin)} /></label>
              </div>
              {twin?.baselines && (
                <div className="table-wrap">
                  <table>
                    <thead><tr><th>参照方法</th><th>参与者平均准确率 ↑</th><th>答案整体准确率 ↑</th></tr></thead>
                    <tbody>
                      <tr><td>训练人群题目众数</td><td className="num">{fmt(twin.baselines.training_population_question_mode.participant_macro_accuracy * 100, 2)}%</td><td className="num">{fmt(twin.baselines.training_population_question_mode.answer_micro_accuracy * 100, 2)}%</td></tr>
                      <tr><td>本人早期同题回答</td><td className="num">{fmt(twin.baselines.own_earlier_answer.participant_macro_accuracy * 100, 2)}%</td><td className="num">{fmt(twin.baselines.own_earlier_answer.answer_micro_accuracy * 100, 2)}%</td></tr>
                    </tbody>
                  </table>
                </div>
              )}
            </div>
          )}
        </section>
      )}

      {section === 'archive' && (
        <section className="section-block">
          <h2>公开评测上传归档</h2>
          {runs.length ? runs.map(item => (
            <div className="history-row" key={item.id}>
              <div>
                <strong>{item.dataset_id} · {item.source_filename}</strong>
                <small>{new Date(item.created_at).toLocaleString('zh-CN')} · SHA-256 {item.source_sha256.slice(0, 16)}…</small>
              </div>
              <div className="business-exports">
                <a href={`/api/benchmark-runs/${item.id}/files/source-original`} download>原文件</a>
                <a href={`/api/benchmark-runs/${item.id}/files/evaluation.json`} download>报告</a>
                <a href={`/api/benchmark-runs/${item.id}/files/manifest.json`} download>清单</a>
              </div>
            </div>
          )) : <p className="muted-inline">暂无上传归档记录。</p>}
        </section>
      )}
    </div>
  )
}
