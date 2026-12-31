import { useEffect, useRef, useState } from 'react'
import { Icon } from './Navigation'

type Forecast = {
  pick: string | null
  campaign_version?: 2
  synthetic?: boolean
  economic_pick?: string | null
  release_pick?: string | null
  publication_status_by_variant?: Record<string, string>
  decision_reasons?: { selection: string; by_variant: Record<string, string[]> }
  sensitivity?: Record<
    string,
    { break_even_subsidy_fen: number | null; scenarios: { subsidy_fen: number; pick: string | null }[] }
  >
  evidence_revision?: number
  parent_sha256?: string
  forecast_limit?: string
  scenario_reports?: Record<
    string,
    Pick<Forecast, 'economic_pick' | 'release_pick' | 'versions' | 'publication_status_by_variant'>
  >
  baseline: string
  experiment_id: string
  sha256: string
  versions: Record<
    string,
    {
      assigned: number
      open_rate: number
      yuan_per_1000: number | null
      partial_refund_fen?: number
      price_protection_fen?: number
      audit?: { verification_state: string; verified_price_fen: number | null; source_ref: string }
      components: Record<string, number>
      findings: {
        evidence?: string
        suggested_fix: string
        metric?: string
        text?: string
        source_refs?: string[]
      }[]
    }
  >
}
type Result = {
  experiment_id: string
  pick: string | null
  synthetic?: boolean
  adjustments?: unknown[]
  baseline: string
  gain: number | null
  regret: number | null
  baseline_regret: number | null
  observed: Record<
    string,
    {
      assigned: number
      yuan_per_1000: number | null
      rates: Record<string, number | null>
      customer_net_fen?: number
      merchant_received_fen?: number
      refund_fen?: number
      price_protection_fen?: number
      pending_users?: number
      incomplete_costs?: number
    }
  >
}
const terms: Record<string, string> = {
  gmv: '支付金额',
  refund: '退款',
  subsidy: '补贴',
  installation: '安装',
  reverse: '逆向物流',
  goods_and_other: '商品与其他成本',
  paid: '支付',
  refunded: '退款',
  cancelled: '取消',
  complaint: '误解客诉',
  extra_charge: '安装加价',
  retained: '确认留存',
  fully_refunded_or_cancelled: '全退或取消',
  blocked: '已拦截',
  review_required: '待核实',
  eligible_for_test: '可进入人工测试评估',
  only_eligible_not_proven: '唯一可测，未证明优胜',
  unique_eligible_leader: '可测范围内经济排名第一',
  sensitive_to_subsidy: '商补区间内可能翻转或持平',
  inconsistent_scenarios: '资格变化会改变可测候选，请按情景复核',
  no_eligible_variant: '暂无可测版本',
  missing_costs: '缺少成本，无法排名',
  tie: '经济持平',
  unverified: '尚未核价',
  unknown_scope: '需补齐交易范围',
  conflict: '凭证冲突',
  rule_based: '仅规则试算',
  verified: '已核价',
  expired_scope: '适用范围已过期',
  incomplete_capture: '采集不全',
  eligibility_unknown: '资格待确认',
  visual_review_pending: '视觉疑点待复核',
  conditions_unreviewed: '条件待复核',
  hidden_mandatory_condition: '缺少必要条件',
  price_understatement_risk: '宣传低报',
  service_fee_conflict: '服务收费冲突',
  settlement_conflict: '核价与账本冲突',
  missing_condition_evidence: '条件缺少依据',
}
const money = (n: number | null) =>
  n === null ? '待补证' : n.toLocaleString('zh-CN', { maximumFractionDigits: 2, minimumFractionDigits: 2 })
const pct = (n: number | null) => (n === null ? '待确认' : (100 * n).toFixed(2) + '%')
const label = (key: string) => terms[key] ?? key
const download = (report: unknown) =>
  'data:application/json;charset=utf-8,' + encodeURIComponent(JSON.stringify(report, null, 2))

export default function CampaignDialog() {
  const ref = useRef<HTMLDialogElement>(null)
  useEffect(() => {
    if (location.hash === '#campaign') ref.current?.showModal()
  }, [])
  const [reveal, setReveal] = useState(false)
  const [busy, setBusy] = useState(false)
  const [error, setError] = useState('')
  const [lock, setLock] = useState<Forecast>()
  const [result, setResult] = useState<Result>()
  const [parent, setParent] = useState<Forecast>()
  function clear() {
    setError('')
    setLock(undefined)
    setResult(undefined)
    setParent(undefined)
  }
  async function submit(form: HTMLFormElement) {
    clear()
    setBusy(true)
    try {
      const files = new FormData(form)
      const read = async (key: string) => JSON.parse(await (files.get(key) as File).text())
      const campaign = await read('campaign')
      let payload = campaign
      if (reveal) {
        const saved = await read('saved')
        if (!saved?.sha256) throw new Error('请选择第 3 天保存的预测报告。')
        payload = { campaign, saved, settlement: await read('settlement') }
      } else if ((files.get('parent') as File)?.size) {
        const prior = await read('parent')
        if (
          !prior?.sha256 ||
          prior.sha256 !== campaign.parent_sha256 ||
          prior.experiment_id !== campaign.roster?.plan?.experiment_id ||
          !prior.publication_status_by_variant
        ) {
          throw new Error('请核对原活动和修订快照中引用的 parent_sha256。')
        }
        setParent(prior)
      }
      const response = await fetch('/api/review/' + (reveal ? 'settle' : 'freeze'), {
        method: 'POST',
        headers: { 'Content-Type': 'application/json' },
        body: JSON.stringify(payload),
      })
      const data = await response.json()
      if (!response.ok) {
        const d = data.detail
        throw new Error(
          Array.isArray(d) ? d[0].loc.slice(1).join('.') + ' · ' + d[0].msg : (d?.suggestion ?? d),
        )
      }
      if (reveal) setResult(data)
      else setLock(data)
    } catch (e) {
      setError(e instanceof SyntaxError ? '请检查 JSON 文件格式。' : String((e as Error).message))
    } finally {
      setBusy(false)
    }
  }
  return (
    <>
      <button onClick={() => ref.current?.showModal()}>家电活动盲测</button>
      <dialog ref={ref} className="r-dialog campaign" aria-labelledby="campaign-title">
        <form
          onSubmit={(e) => {
            e.preventDefault()
            void submit(e.currentTarget)
          }}
          onChange={clear}
        >
          <div className="r-flex">
            <h2 id="campaign-title">家电活动盲测</h2>
            <button type="button" aria-label="关闭" onClick={() => ref.current?.close()}>
              <Icon name="close" />
            </button>
          </div>
          <div className="r-buttons">
            {['第 3 天 · 锁定预测', '第 14 天 · 揭盲'].map((label, i) => (
              <button
                key={label}
                type="button"
                disabled={busy}
                aria-pressed={reveal === !!i}
                className={reveal === !!i ? 'r-primary' : ''}
                onClick={() => {
                  clear()
                  setReveal(!!i)
                }}
              >
                {label}
              </button>
            ))}
          </div>
          <p>
            {reveal
              ? '使用锁定时的原始快照与预测报告，对照全员实际结算。'
              : '文件将交由当前站点的服务计算。涉密活动请使用内网离线命令。请在揭盲前独立保存报告及摘要。'}
          </p>
          <label>
            活动快照 · JSON　
            <span>
              <a href="/campaign-v2.json" download>
                下载 v2 模拟快照
              </a>{' '}
              ·{' '}
              <a href="/campaign-demo.json" download>
                旧版
              </a>
            </span>
            <input name="campaign" type="file" accept=".json" required disabled={busy} />
          </label>
          {!reveal && (
            <label>
              对照原锁档（修订稿选填，只读比较）
              <input name="parent" type="file" accept=".json" disabled={busy} />
            </label>
          )}
          {reveal && (
            <>
              <label>
                已保存的预测报告
                <input name="saved" type="file" accept=".json" required disabled={busy} />
              </label>
              <label>
                全员结算 · JSON　
                <span>
                  <a href="/settlement-v2.json" download>
                    下载 v2 模拟结算
                  </a>{' '}
                  ·{' '}
                  <a href="/settlement-demo.json" download>
                    旧版
                  </a>
                </span>
                <input name="settlement" type="file" accept=".json" required disabled={busy} />
              </label>
            </>
          )}
          <button className="r-primary" disabled={busy}>
            {busy ? '计算中…' : reveal ? '核对摘要并揭盲' : '生成预测报告'}
          </button>
          {error && (
            <div role="alert" className="error">
              {error}
            </div>
          )}
          {lock && (
            <div aria-live="polite">
              <strong>
                {lock.synthetic || lock.experiment_id === 'demo-install'
                  ? '模拟活动 · 禁止投放'
                  : lock.experiment_id}
              </strong>
              {lock.decision_reasons ? (
                <>
                  <h3>
                    经济首选 {lock.economic_pick ?? '无'} · 可测试版本 {lock.release_pick ?? '暂缓'} ·
                    <span style={{ display: 'inline-block' }}>
                      未解决事项 {Object.values(lock.decision_reasons.by_variant).flat().length}
                    </span>
                  </h3>
                  <p>
                    证据修订 {lock.evidence_revision} · {label(lock.decision_reasons.selection)}。
                    {lock.forecast_limit}
                  </p>
                  {lock.scenario_reports && (
                    <details>
                      <summary>其他资格情景 · 分别计算</summary>
                      {Object.entries(lock.scenario_reports).map(([name, s]) => (
                        <section key={name}>
                          <strong>
                            {name} · 经济首选 {s.economic_pick ?? '无'} · 可测候选 {s.release_pick ?? '暂缓'}
                          </strong>
                          {Object.entries(s.versions).map(([k, v]) => (
                            <p key={k}>
                              {k} · {money(v.yuan_per_1000)} 元 / 千人 ·{' '}
                              {label(s.publication_status_by_variant?.[k] ?? '')}
                            </p>
                          ))}
                        </section>
                      ))}
                    </details>
                  )}
                </>
              ) : (
                <h3>当时仅计算经济排名 · 首选 {lock.pick}</h3>
              )}
              <p>第 3 天未退支付率优先选 {lock.baseline}。金额单位为元 / 千人，平局保留对照组。</p>
              <a download="TrueIntent-lock.json" href={download(lock)}>
                保存预测报告
              </a>
              <small>SHA-256 · {lock.sha256}</small>
              {Object.entries(lock.versions).map(([key, v]) => (
                <article key={key}>
                  <h3>
                    {key} · ¥{money(v.yuan_per_1000)}
                  </h3>
                  {lock.publication_status_by_variant && (
                    <>
                      <strong>
                        {parent?.publication_status_by_variant?.[key] &&
                          label(parent.publication_status_by_variant[key]) + ' → '}
                        {label(lock.publication_status_by_variant[key])}
                      </strong>
                      <p>{lock.decision_reasons?.by_variant[key].map(label).join(' · ') || '无待办'}</p>
                      {parent?.decision_reasons && (
                        <small>
                          上版待办 · {parent.decision_reasons.by_variant[key]?.map(label).join(' · ') || '无'}
                        </small>
                      )}
                      {v.audit && (
                        <p>
                          {label(v.audit.verification_state)}{' '}
                          {v.audit.verified_price_fen != null &&
                            '¥' + money(v.audit.verified_price_fen / 100)}{' '}
                          · 截至第 3 天部分退 ¥{money((v.partial_refund_fen ?? 0) / 100)}，价保 ¥
                          {money((v.price_protection_fen ?? 0) / 100)}
                        </p>
                      )}
                      {lock.sensitivity?.[key] && (
                        <details>
                          <summary>
                            单笔商补平局临界值{' '}
                            {lock.sensitivity[key].break_even_subsidy_fen?.toFixed(4) ?? '无'} 分
                          </summary>
                          {lock.sensitivity[key].scenarios.map((s) => (
                            <div key={s.subsidy_fen}>
                              商补 {s.subsidy_fen} 分 · 经济首选 {s.pick ?? '持平'}
                            </div>
                          ))}
                        </details>
                      )}
                    </>
                  )}
                  <p>
                    {v.assigned} 人分流 · 未退支付率 {pct(v.open_rate)}
                  </p>
                  <details>
                    <summary>查看收支明细</summary>
                    {Object.entries(v.components).map(([k, n]) => (
                      <div className="r-flex" key={k}>
                        {terms[k]}
                        <span>{money(n)}</span>
                      </div>
                    ))}
                  </details>
                  {v.findings.length > 0 && <h4>待验证的流失原因 · 每次只改一项</h4>}
                  {v.findings.map((f, i) => (
                    <section key={i}>
                      <strong>{f.evidence ?? f.text}</strong>
                      <p>{f.suggested_fix}</p>
                      {f.metric && <small>对照观察 · {f.metric}</small>}
                      {f.source_refs && <small>来源 · {f.source_refs.join(' / ')}</small>}
                    </section>
                  ))}
                </article>
              ))}
            </div>
          )}
          {result && (
            <div aria-live="polite">
              <p>
                {result.synthetic || result.experiment_id === 'demo-install'
                  ? '模拟活动 · 仅演示计算'
                  : result.experiment_id}{' '}
                · 预测 {result.pick ?? '不可计算'} · 基线 {result.baseline}
              </p>
              <a download="TrueIntent-settlement.json" href={download(result)}>
                保存结算报告
              </a>
              {result.adjustments && <p>窗口后调整 {result.adjustments.length} 笔，未计入当期。</p>}
              {result.gain !== null ? (
                <>
                  <h3>
                    相对基线{result.gain < 0 ? '多损失' : '少损失'} ¥{money(Math.abs(result.gain))} / 千人
                  </h3>
                  <p>
                    模型错选损失 {money(result.regret)}，基线错选损失 {money(result.baseline_regret)} 元 /
                    千人。仅比较本次活动。
                  </p>
                </>
              ) : (
                <p>预测或结算成本不全，暂不比较错选损失。</p>
              )}
              {Object.entries(result.observed).map(([key, v]) => (
                <article key={key}>
                  <h3>
                    {key} · {v.assigned} 人 · 结算 ¥{money(v.yuan_per_1000)} / 千名分配用户
                  </h3>
                  {v.customer_net_fen != null && (
                    <p>
                      顾客净付 ¥{money(v.customer_net_fen / 100)} · 商家净收 ¥
                      {money((v.merchant_received_fen ?? 0) / 100)} · 退款 ¥{money((v.refund_fen ?? 0) / 100)}{' '}
                      · 价保 ¥{money((v.price_protection_fen ?? 0) / 100)} · 未决 {v.pending_users} 人 ·
                      缺成本 {v.incomplete_costs} 人
                    </p>
                  )}
                  <p>
                    {Object.entries(v.rates)
                      .map(([k, n]) => terms[k] + ' ' + pct(n))
                      .join(' · ')}
                  </p>
                </article>
              ))}
            </div>
          )}
        </form>
      </dialog>
    </>
  )
}
