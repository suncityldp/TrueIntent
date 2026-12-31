import JourneyBinding from './JourneyBinding'
import { useState } from 'react'
import { type JourneyStep, type Persona, type GroundTruthLedger, type AppPlatform } from './types'
import './journey.css'

type Fraction = {
  count: number
  denominator_count: number
  weight: number
  denominator_weight: number
  share: number | null
}
type Pair = {
  pair_count: number
  panel_count: number
  weighted_coverage: number
  pair_ess: number | null
  base_mean: number | null
  current_mean: number | null
  delta: number | null
  display_state: string
  limitations: string[]
  positive_burden: number | null
  up_share: number | null
  excluded: Record<string, number>
  pairs: { persona_id: string; delta: number }[]
}
type Quote = {
  group: string
  final_price: number | null
  perceived: number | null
  gap: number | null
  status: string
  alternatives?: { final_price: number }[]
  decomposition?: { label: string; delta_t: number }
}
type Metric = JourneyStep & {
  raw_url: string | null
  time_label: string
  currency: string
  events: string[]
  input_mode: string
  mean_perceived_price: number | null
  mean_signed_gap: number | null
  mae: number | null
  vs_previous: Pair | null
  vs_first: Pair | null
  quotes: Record<string, Quote>
  counts: Record<string, Fraction>
  price_unknown_share: number | null
  distribution?: {mean_under_fen:number|null;conditional_mean_under_fen:number|null;under_share:number|null;over_share:number|null;comparable:Fraction;verified:Fraction;reason:string|null}
  verifiable: Fraction
  step_dropoff_rate: number | null
  sample_quotes: { persona_id: string; quote: string }[]
}
export type Draft = {
  steps: JourneyStep[]
  personas: Persona[]
  journey_name: string
  app_platform: AppPlatform
  ground_truth_ledger: GroundTruthLedger | null
  confirmed_sku?: string | null
  cautious_prior: boolean
  seed: number
}
export type ReviewReport = {
  id: string
  report_schema_version: number
  journey_name: string
  snapshot_id: string
  demo?: string
  parent_id?: string
  snapshot: { request: Draft; model: { name: string; vision: boolean }; events: unknown[] }
  steps: Metric[]
  warnings: string[]
  outcomes: Record<string, Fraction>
  completion_bounds: number[]
  max_adjacent_shock_step: Metric | null
  max_price_shock_step: Metric | null
  vs_previous_state: string
  condition_audit?:{condition_id:string;text:string;first_seen_step:number|null;required_by_step:number;disclosure_state:string;review_state:string}[]
  findings: {
    step_index: number
    fact: string
    concern: string
    suggestion: string
    verify: string
    affected: string[]
    counterexamples: string[]
    evidence_ids: string[]
  }[]
  evidence: { evidence_id: string; step_id: string; text: string }[]
  display_policy: { min_pair_ess: number; min_weight_coverage: number }
}
export type Comparison = {
  id: string
  report_schema_version: number
  journey_a: ReviewReport
  journey_b: ReviewReport
  comparison: {
    summary_zh: string
    single_variable: boolean
    condition_changes?:{added:string[];resolved:string[];remaining:string[];incomparable:string[]}
    changes: string[]
    confounds: string[]
    completion_bounds_pp: number[] | null
    metrics: Record<
      string,
      {
        value: number | null
        pair_count: number
        panel_count: number
        weighted_coverage: number
        excluded: Record<string, number>
        label: string
      }
    >
  }
}
export type Report = ReviewReport | Comparison
const pct = (n: number | null) => (n == null ? '未知' : (n * 100).toFixed(2) + '%')
const val = (n: number | null | undefined) => (n == null ? '未知' : n.toFixed(2))
const signed = (n: number | null | undefined) => (n == null ? '无法估计' : (n > 0 ? '+' : '') + val(n))
const states: Record<string, string> = {
  individual_only: '个例',
  low_coverage: '低覆盖，供复核',
  unavailable: '无法估计',
  rankable: '可描述排序',
  insufficient: '无法判断',
  decrease: '均为下降',
  unchanged: '价格没有变化',
  no_mean_increase: '未观察到均值上调',
}
const outcomes: Record<string, string> = {
  completed: '模拟完成',
  abandoned: '主动退出',
  unknown: '未确定',
  technical_failure: '技术中断',
  invalid_response: '无效回答',
  needs_review: '返回核实',
  cancelled: '取消',
  known_completion: '已知结局完成率',
}
function ImageEvidence({ m }: { m: Metric }) {
  return (
    <div>
      <strong>
        第 {m.step_index} 屏 · {m.time_label}
      </strong>
      {m.raw_url ? (
        <div className="j-photo">
          <img src={m.raw_url} alt={'第' + m.step_index + '屏证据'} />
          {m.regions?.map(({ bbox_norm: [x, y, w, h], role }, i) => (
            <i
              key={i}
              title={role}
              style={{ left: x * 100 + '%', top: y * 100 + '%', width: w * 100 + '%', height: h * 100 + '%' }}
            />
          ))}
        </div>
      ) : (
        <p>{m.material_id ? '原图不可用' : '纯文字材料'}</p>
      )}
      <p>
        {m.visible_price_text} {m.visible_summary}
      </p>
      {m.regions?.length ? (
        m.regions.map((r, i) => (
          <p key={i}>
            {r.role} · {r.text}
          </p>
        ))
      ) : (
        <small>未标框，定位整屏</small>
      )}
    </div>
  )
}
function Detail({ r }: { r: ReviewReport }) {
  const [index, setIndex] = useState(r.findings[0]?.step_index ?? r.steps[0].step_index)
  const [view, setView] = useState('paired')
  const [person, setPerson] = useState('')
  const [group, setGroup] = useState('')
  const pos = r.steps.findIndex((m) => m.step_index === index),
    cur = r.steps[pos]
  const prev = view === 'first' ? r.steps[0] : r.steps[pos - 1]
  const pair = view === 'first' ? cur.vs_first : cur.vs_previous
  const shock = r.max_adjacent_shock_step
  const rows = Object.entries(cur.quotes).filter(
    ([p, q]) => (!person || p === person) && (!group || group === q.group),
  )
  const locate = (idx: number) => {
    setIndex(idx)
    document.getElementById('proof' + r.id)?.focus()
  }
  return (
    <section className="section-block j-report">
      <h2>{r.journey_name} · 先改哪里</h2>
      {r.demo && <strong className="j-tag">{r.demo}</strong>}
      {r.findings.length === 0 && <p>缺少足够的对照证据，暂不提出改法。</p>}
      {cur.distribution&&<section aria-label="理解误差">
        <h3>第 {index} 屏 · 可核价 {pct(cur.distribution.verified.share)} · 可比 {cur.distribution.comparable.count} 人</h3>
        <p>低估 {pct(cur.distribution.under_share)}，高估 {pct(cur.distribution.over_share)}，人均低估 {cur.distribution.mean_under_fen===null?'未知':(cur.distribution.mean_under_fen/100).toFixed(2)+' 元'}，仅低估者均值 {cur.distribution.conditional_mean_under_fen===null?'不适用':(cur.distribution.conditional_mean_under_fen/100).toFixed(2)+' 元'}。</p>
        {cur.distribution.reason&&<p>暂无可比金额 · {cur.distribution.reason}</p>}
        {r.condition_audit?.map(c=><p key={c.condition_id}>{c.text} · 应在第 {c.required_by_step} 屏披露 · {c.first_seen_step?'首见第 '+c.first_seen_step+' 屏':'采集范围内未见'} · {c.review_state==='confirmed'?'已复核':'待补证'}</p>)}
      </section>}
      {r.findings.map((x, i) => (
        <article key={i}>
          <button
            type="button"
            onClick={() => {
              setView(x.fact.includes('首次') ? 'first' : 'paired')
              locate(x.step_index)
            }}
          >
            定位第 {x.step_index} 屏
          </button>
          <p>{x.fact}</p>
          <small>
            {r.evidence
              .filter((e) => x.evidence_ids.includes(e.evidence_id) && e.text)
              .map((e) => r.steps.find((m) => m.step_id === e.step_id)?.time_label)
              .filter((v, i, a) => a.indexOf(v) === i)
              .join(' → ')}
          </small>
          <p>模拟顾虑 · {x.concern}</p>
          <strong>{x.suggestion}</strong>
          <p>待验证 · {x.verify}</p>
          <small>
            涉及 {x.affected.join('、') || '未知'}　相反样本 {x.counterexamples.join('、') || '未观察到'}
          </small>
        </article>
      ))}
      <div className="j-kpis">
        <button onClick={() => locate(shock?.step_index ?? r.steps[0].step_index)}>
          最大单步上调
          <b>
            {shock
              ? '第 ' + shock.step_index + ' 屏 ' + signed(shock.vs_previous?.delta)
              : states[r.vs_previous_state]}
          </b>
        </button>
        <button onClick={() => locate(r.steps[0].step_index)}>
          首屏偏差 · 正值低估<b>{signed(r.steps[0].mean_signed_gap)}</b>
        </button>
        <div>
          主动退出<b>{pct(r.outcomes.abandoned.share)}</b>
        </div>
        <div>
          未确定<b>{pct(r.outcomes.unknown.share)}</b>
        </div>
      </div>
      {r.warnings.map((s) => (
        <p key={s}>{s}</p>
      ))}
      <details>
        <summary>结局、权重和分母</summary>
        {Object.entries(r.outcomes).map(([key, x]) => (
          <p key={key}>
            {outcomes[key]} {pct(x.share)} · {x.count}/{x.denominator_count} 人 · 权重 {x.weight}/
            {x.denominator_weight}
          </p>
        ))}
        完成占比情景边界 {r.completion_bounds.map(pct).join(' 至 ')}。Kish ESS 只描述权重集中度。排名至少 2 对，ESS
        ≥ {r.display_policy.min_pair_ess}，权重覆盖 ≥ {pct(r.display_policy.min_weight_coverage)}。
      </details>
      <h3>三价时间线</h3>
      <div className="action-row">
        <label>
          比较口径
          <select value={view} onChange={(e) => setView(e.target.value)}>
            <option value="paired">同人 · 相邻屏</option>
            <option value="first">同人 · 较首屏</option>
            <option value="all">全体均价 · 人群构成可能变化</option>
          </select>
        </label>
        <label>
          角色
          <select
            value={person}
            onChange={(e) => {
              setPerson(e.target.value)
              setGroup('')
            }}
          >
            <option value="">全部角色</option>
            {Object.keys(cur.quotes).map((p) => (
              <option key={p}>{p}</option>
            ))}
          </select>
        </label>
        <label>
          资格组
          <select
            value={group}
            onChange={(e) => {
              setGroup(e.target.value)
              setPerson('')
            }}
          >
            <option value="">全部资格</option>
            {[...new Set(r.steps.flatMap((m) => Object.values(m.quotes).map((q) => q.group)))].map((g) => (
              <option key={g}>{g}</option>
            ))}
          </select>
        </label>
      </div>
      <div className="j-scroll" tabIndex={0}>
        <table>
          <thead>
            <tr>
              {['时刻', '画面原文 / 规格', '感知总价', '核算价', '变化与覆盖', '新增信息'].map((x) => (
                <th key={x}>{x}</th>
              ))}
            </tr>
          </thead>
          <tbody>
            {r.steps.map((m) => {
              const d = view === 'first' ? m.vs_first : m.vs_previous
              const sample = Object.entries(m.quotes).filter(
                ([p, q]) => (!person || p === person) && (!group || q.group === group),
              )
              return (
                <tr key={m.step_index}>
                  <td>
                    <button aria-pressed={index === m.step_index} onClick={() => locate(m.step_index)}>
                      第 {m.step_index} 屏 · {m.time_label}
                    </button>
                  </td>
                  <td>
                    {m.visible_price_text || m.visible_summary}
                    <br />
                    {m.sku_id || '规格未确认'} {m.specification} · {m.currency}
                  </td>
                  <td>
                    {person || group
                      ? sample.map(([p, q]) => (
                          <div key={p}>
                            {p} {val(q.perceived)}
                          </div>
                        ))
                      : view === 'all'
                        ? val(m.mean_perceived_price)
                        : d
                          ? val(d.base_mean) + ' → ' + val(d.current_mean)
                          : '基准屏'}
                  </td>
                  <td>
                    {[
                      ...new Set(
                        sample.map(
                          ([, q]) =>
                            q.group +
                            ' · ' +
                            (q.alternatives?.map((x) => val(x.final_price)).join(' 或 ') || val(q.final_price)),
                        ),
                      ),
                    ].join(' / ') || '未知'}
                  </td>
                  <td>
                    {person || group
                      ? d?.pairs
                          .filter((x) => sample.some(([p]) => p === x.persona_id))
                          .map((x) => (
                            <div key={x.persona_id}>
                              {x.persona_id} {signed(x.delta)}
                            </div>
                          ))
                      : d
                        ? signed(d.delta) +
                          ' · ' +
                          d.pair_count +
                          ' 对 ' +
                          pct(d.weighted_coverage) +
                          ' ' +
                          states[d.display_state]
                        : '—'}
                  </td>
                  <td>{m.events.join(' · ') || '—'}</td>
                </tr>
              )
            })}
          </tbody>
        </table>
      </div>
      <section tabIndex={-1} id={'proof' + r.id}>
        <h3>核验证据 · 第 {index} 屏</h3>
        <button onClick={() => setView(view === 'first' ? 'paired' : 'first')}>
          {view === 'first' ? '对照上一屏' : '对照首屏'}
        </button>
        {pair && (
          <p>
            全组同款 {pair.pair_count}/{pair.panel_count} 对 · ESS {val(pair.pair_ess)} ·{' '}
            {states[pair.display_state]} {pair.limitations.join('、')} · 正向负担 {val(pair.positive_burden)} ·
            上调 {pct(pair.up_share)} · 排除 {JSON.stringify(pair.excluded)}
          </p>
        )}
        <p>
          价格未知 {pct(cur.price_unknown_share)} · 可核价 {pct(cur.verifiable.share)} · 主动退出{' '}
          {pct(cur.step_dropoff_rate)} · {cur.input_mode}
        </p>
        <div className="j-proof">
          {prev && <ImageEvidence m={prev} />}
          <ImageEvidence m={cur} />
        </div>
        {cur.sample_quotes
          .filter((x) => rows.some(([p]) => p === x.persona_id))
          .map((x) => (
            <p key={x.persona_id}>
              模拟原话 · {x.persona_id}「{x.quote}」
            </p>
          ))}
        {rows.map(([id, q]) => (
          <details key={id}>
            <summary>
              {id} · {q.group} · 差额 {signed(q.gap)} {q.decomposition?.label} · {q.status}
            </summary>
            <pre>{JSON.stringify(q, null, 2)}</pre>
          </details>
        ))}
        <details>
          <summary>规则、分母和请求记录</summary>
          <pre>
            {JSON.stringify({ rules: cur.scenario, counts: cur.counts, events: r.snapshot.events }, null, 2)}
          </pre>
        </details>
      </section>
      <JourneyBinding r={r} />
    </section>
  )
}
export default function JourneyReport({ result }: { result: Report }) {
  if (![2,3].includes(result.report_schema_version))
    return (
      <details open>
        <summary>旧口径，未做同人校正 · 只读</summary>
        <pre>{JSON.stringify(result, null, 2)}</pre>
      </details>
    )
  return (
    <div className="j-results">
      <div className="action-row">
        {['md', 'json'].map((x) => (
          <a key={x} href={'/api/journey/export/' + result.id + '?format=' + x} download>
            导出 {x === 'md' ? 'Markdown 修改单' : 'JSON'}
          </a>
        ))}
      </div>
      {'comparison' in result ? (
        <>
          <section className="section-block">
            <h2>{result.comparison.single_variable ? '单变量复测' : '探索性比较'}</h2>
            {result.journey_a.demo && <p>{result.journey_a.demo}</p>}
            <strong>{result.comparison.summary_zh}</strong>
            {result.comparison.condition_changes&&<div>
              <p>新增 · {result.comparison.condition_changes.added.join('、')||'无'}</p>
              <p>已解决 · {result.comparison.condition_changes.resolved.join('、')||'无'}</p>
              <p>仍需整改 · {result.comparison.condition_changes.remaining.join('、')||'无'}</p>
              <p>不可比较 · {result.comparison.condition_changes.incomparable.join('、')||'无'}</p>
            </div>}
            <p>
              {result.comparison.changes
                .join(' · ')
                .replaceAll('visible_price_text', '价格文字')
                .replaceAll('visible_summary', '可见文字')
                .replaceAll('image_hash', '画面')}{' '}
              {result.comparison.confounds.join(' · ')}
            </p>
            {Object.values(result.comparison.metrics).map((x) => (
              <p key={x.label}>
                {x.label} {signed(x.value)} · {x.pair_count}/{x.panel_count} 对 · 权重覆盖{' '}
                {pct(x.weighted_coverage)}{' '}
                {Object.keys(x.excluded).length
                  ? ' · ' +
                    Object.entries(x.excluded)
                      .map(([name, n]) => name + ' ' + n + ' 人')
                      .join('、')
                  : ''}
              </p>
            ))}
            <p>
              完成差全面板边界{' '}
              {result.comparison.completion_bounds_pp?.map((x) => signed(x)).join(' 至 ') || '不可比'} 个百分点
            </p>
          </section>
          <Detail r={result.journey_a} />
          <Detail r={result.journey_b} />
        </>
      ) : (
        <Detail r={result} />
      )}
    </div>
  )
}
