import { useEffect, useState } from 'react'

type RankingMetrics = { observed_pair_accuracy: number | null; macro_observed_regret_percentage_points: number }
type UpworthyReport = {
  evaluation_status: string
  evaluated_pairs?: number
  baselines?: Record<string, RankingMetrics>
  persona_vs_repeated_regret_gain_pp?: number
  paired_bootstrap_95pct_interval_pp?: number[]
  usage_by_condition?: Record<string, { calls: number; prompt_tokens: number; completion_tokens: number; latency_seconds: number }>
}
type TwinReport = {
  evaluation_status?: string
  participants?: number
  target_questions?: number
  participant_macro_accuracy?: Record<string, number>
  observed_yes_rate?: number
  predicted_yes_rate?: Record<string, number>
  training_population_question_mode_accuracy?: number
  own_earlier_target_answer_accuracy?: number
  profile_minus_no_profile_95pct_participant_bootstrap_interval?: number[]
  resources?: Record<string, { calls: number; prompt_tokens: number; completion_tokens: number; latency_seconds: number }>
}
type TwinShuffleReport = {
  evaluation_status: string
  test_answer_cells: number
  participant_macro_accuracy: { no_profile: number; own_profile: number; swapped_profile: number }
  swapped_minus_own_accuracy: number
  swapped_minus_own_95pct_participant_bootstrap_interval: number[]
}
type CreativeVisionReport = {
  evaluation_status: string
  sample_items: number
  observed_top1_accuracy: number
  posterior_expected_top1_accuracy: number
  observed_pairwise_accuracy: number
  random_top1_reference: number
}
type AaReport = {
  evaluation_status: string
  complete_paired_runs?: number
  summary?: { mean_absolute_expected_intent_score_difference: number | null; mean_absolute_persona_score_difference: number | null; selected_action_agreement: number | null }
  resource_usage?: { chat_calls_succeeded: number; chat_prompt_tokens_reported: number; chat_completion_tokens_reported: number }
}

const fmt = (value: number | null | undefined, digits = 2) => value == null ? '—' : value.toFixed(digits)

export default function ResearchResults() {
  const [upworthy, setUpworthy] = useState<UpworthyReport | null>(null)
  const [twin, setTwin] = useState<TwinReport | null>(null)
  const [twinShuffle, setTwinShuffle] = useState<TwinShuffleReport | null>(null)
  const [creativeVision, setCreativeVision] = useState<CreativeVisionReport | null>(null)
  const [aa, setAa] = useState<AaReport | null>(null)
  const [semantic, setSemantic] = useState<AaReport | null>(null)
  const [error, setError] = useState('')

  async function reload() {
    try {
      const responses = await Promise.all(['upworthy-llm-holdout', 'twin-purchase-llm', 'twin-profile-shuffle', 'creative-ranking-vision', 'aa-stability', 'semantic-equivalence'].map(id => fetch(`/api/research/${id}`)))
      if (responses.some(response => !response.ok)) throw new Error('研究报告读取失败')
      const [ranking, persona, swapped, creative, stability, equivalence] = await Promise.all(responses.map(response => response.json()))
      setUpworthy(ranking as UpworthyReport)
      setTwin(persona as TwinReport)
      setTwinShuffle(swapped as TwinShuffleReport)
      setCreativeVision(creative as CreativeVisionReport)
      setAa(stability as AaReport)
      setSemantic(equivalence as AaReport)
      setError('')
    } catch (cause) { setError(String(cause)) }
  }

  useEffect(() => { void reload() }, [])

  return <section className="card">
    <div className="section-title"><span className="step">↗</span><div><h2>本机模型研究对照</h2><p>冻结数据与提示后运行，公开数据结果只说明对应任务。</p></div></div>
    <button className="subtle-button" onClick={() => void reload()}>刷新报告</button>
    {error && <p className="error">{error}</p>}
    <h3 className="subheading">Upworthy：同批标题点击排序</h3>
    {upworthy?.evaluated_pairs && upworthy.baselines ? <>
      <p className="baseline-meta">{upworthy.evaluated_pairs} 组独立留出 · 状态：{upworthy.evaluation_status}</p>
      <div className="table-wrap"><table><thead><tr><th>方法</th><th>观测胜者准确率 ↑</th><th>平均观测决策损失 · 百分点 ↓</th></tr></thead><tbody>
        {([['较短标题', 'shorter_headline'], ['TF-IDF + Logistic', 'pairwise_tfidf_logistic'], ['Nomic 向量 + Logistic', 'pairwise_embedding_logistic'], ['单次无画像', 'single_no_persona'], ['三次无画像', 'repeated_no_persona'], ['三人合成画像', 'synthetic_persona_panel']] as const).map(([label, key]) => {
          const row = upworthy.baselines?.[key]
          return row && <tr key={key}><td>{label}</td><td>{row.observed_pair_accuracy == null ? '—' : `${fmt(row.observed_pair_accuracy * 100, 1)}%`}</td><td>{fmt(row.macro_observed_regret_percentage_points, 4)}</td></tr>
        })}
      </tbody></table></div>
      <p className="muted">画像面板相对三次无画像的决策损失改善 {fmt(upworthy.persona_vs_repeated_regret_gain_pp, 4)} 个百分点；配对 95% 区间 [{upworthy.paired_bootstrap_95pct_interval_pp?.map(value => fmt(value, 4)).join(', ')}]。</p>
      {upworthy.usage_by_condition && <p className="muted">调用及 Token：无画像 {upworthy.usage_by_condition.no_persona.calls} 次，输入 {upworthy.usage_by_condition.no_persona.prompt_tokens.toLocaleString()}、输出 {upworthy.usage_by_condition.no_persona.completion_tokens.toLocaleString()}；画像 {upworthy.usage_by_condition.synthetic_persona.calls} 次，输入 {upworthy.usage_by_condition.synthetic_persona.prompt_tokens.toLocaleString()}、输出 {upworthy.usage_by_condition.synthetic_persona.completion_tokens.toLocaleString()}。</p>}
    </> : <p className="muted">独立留出报告尚未生成。</p>}

    <h3 className="subheading">CreativeRanking：商品图片点击排序</h3>
    {creativeVision?.sample_items ? <p className="muted">第三方镜像探索样本 {creativeVision.sample_items} 个商品、每个 3 张图片；视觉模型命中最高观察 CTR 图片 {fmt(creativeVision.observed_top1_accuracy * 100, 1)}%，计数后验期望 {fmt(creativeVision.posterior_expected_top1_accuracy * 100, 1)}%，随机参考 {fmt(creativeVision.random_top1_reference * 100, 1)}%。两两排序准确率 {fmt(creativeVision.observed_pairwise_accuracy * 100, 1)}%。观察点击不是随机营销效果。</p> : <p className="muted">图片排序探索报告尚未生成。</p>}

    <h3 className="subheading">Twin：真人商品购买题重测</h3>
    {twin?.participants && twin.participant_macro_accuracy ? <>
      <p className="baseline-meta">{twin.participants} 位留出参与者 · 每人 {twin.target_questions} 题 · 探索性评测</p>
      <div className="table-wrap"><table><thead><tr><th>方法</th><th>参与者平均准确率 ↑</th></tr></thead><tbody>
        <tr><td>训练人群题目众数</td><td>{twin.training_population_question_mode_accuracy == null ? '—' : `${fmt(twin.training_population_question_mode_accuracy * 100, 2)}%`}</td></tr>
        <tr><td>本人早期同题回答</td><td>{twin.own_earlier_target_answer_accuracy == null ? '—' : `${fmt(twin.own_earlier_target_answer_accuracy * 100, 2)}%`}</td></tr>
        <tr><td>无画像 LLM</td><td>{fmt(twin.participant_macro_accuracy.no_profile * 100, 2)}%</td></tr>
        <tr><td>其他早期购买题画像 LLM</td><td>{fmt(twin.participant_macro_accuracy.other_early_purchase_answers * 100, 2)}%</td></tr>
      </tbody></table></div>
      <p className="muted">画像减无画像准确率的参与者配对 95% 区间：[{twin.profile_minus_no_profile_95pct_participant_bootstrap_interval?.map(value => `${fmt(value * 100, 2)}%`).join(', ')}]。</p>
      {twin.observed_yes_rate != null && twin.predicted_yes_rate && <p className="muted">问卷回答“愿意购买”占比：真人重测 {fmt(twin.observed_yes_rate * 100, 1)}%，无画像模型 {fmt(twin.predicted_yes_rate.no_profile * 100, 1)}%，其他早期购买题画像模型 {fmt(twin.predicted_yes_rate.other_early_purchase_answers * 100, 1)}%。这些是自报意向，不是实际成交。</p>}
    </> : <p className="muted">画像对照报告尚未生成。</p>}

    <h3 className="subheading">Twin：提示层画像置乱</h3>
    {twinShuffle?.test_answer_cells ? <p className="muted">同一批 {twinShuffle.test_answer_cells} 道真人目标题：无画像 {fmt(twinShuffle.participant_macro_accuracy.no_profile * 100, 2)}%，本人画像 {fmt(twinShuffle.participant_macro_accuracy.own_profile * 100, 2)}%，他人画像 {fmt(twinShuffle.participant_macro_accuracy.swapped_profile * 100, 2)}%。他人减本人 {fmt(twinShuffle.swapped_minus_own_accuracy * 100, 2)} 个百分点；参与者配对 95% 区间 [{twinShuffle.swapped_minus_own_95pct_participant_bootstrap_interval.map(value => `${fmt(value * 100, 2)}%`).join(', ')}]。该问卷不代表家电成交。</p> : <p className="muted">提示层画像置乱报告尚未生成。</p>}

    <h3 className="subheading">A/A：同文案重复模拟</h3>
    {aa?.complete_paired_runs && aa.summary ? <p className="muted">状态：{aa.evaluation_status}。完整运行 {aa.complete_paired_runs} 轮；方案平均意向分数的平均绝对差 {fmt(aa.summary.mean_absolute_expected_intent_score_difference, 4)}，逐人平均绝对差 {fmt(aa.summary.mean_absolute_persona_score_difference, 4)}，行为选择一致率 {aa.summary.selected_action_agreement == null ? '—' : `${fmt(aa.summary.selected_action_agreement * 100, 1)}%`}。本项只检查模拟稳定性。</p> : <p className="muted">本机模型 A/A 报告尚未生成。</p>}
    <h3 className="subheading">语义等价：同权益不同说法</h3>
    {semantic?.complete_paired_runs && semantic.summary ? <p className="muted">状态：{semantic.evaluation_status}。完整运行 {semantic.complete_paired_runs} 轮；方案平均意向分数的平均绝对差 {fmt(semantic.summary.mean_absolute_expected_intent_score_difference, 4)}，逐人平均绝对差 {fmt(semantic.summary.mean_absolute_persona_score_difference, 4)}，行为选择一致率 {semantic.summary.selected_action_agreement == null ? '—' : `${fmt(semantic.summary.selected_action_agreement * 100, 1)}%`}。文案的真人感知等价性尚未验证。</p> : <p className="muted">语义等价控制报告尚未生成。</p>}
  </section>
}
