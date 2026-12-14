import { useEffect, useRef, useState } from 'react'
import { Icon } from './Navigation'

type Forecast = {
  pick: string
  baseline: string
  experiment_id: string
  sha256: string
  versions: Record<
    string,
    {
      assigned: number
      open_rate: number
      yuan_per_1000: number
      components: Record<string, number>
      findings: { evidence: string; suggested_fix: string; metric: string }[]
    }
  >
}
type Result = {
  experiment_id: string
  pick: string
  baseline: string
  gain: number
  regret: number
  baseline_regret: number
  observed: Record<string, { assigned: number; yuan_per_1000: number; rates: Record<string, number> }>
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
}
const money = (n: number) => n.toLocaleString('zh-CN', { maximumFractionDigits: 2, minimumFractionDigits: 2 })
const pct = (n: number) => (100 * n).toFixed(2) + '%'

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
  function clear() {
    setError('')
    setLock(undefined)
    setResult(undefined)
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
      }
      const response = await fetch('/api/review/' + (reveal ? 'settle' : 'freeze'), {
        method: 'POST',
        headers: { 'Content-Type': 'application/json' },
        body: JSON.stringify(payload),
      })
      const data = await response.json()
      if (!response.ok) {
        const d = data.detail
        throw new Error(Array.isArray(d) ? d[0].loc.slice(1).join('.') + ' · ' + d[0].msg : d)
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
            <a href="/campaign-demo.json" download>
              下载模拟快照
            </a>
            <input name="campaign" type="file" accept=".json" required disabled={busy} />
          </label>
          {reveal && (
            <>
              <label>
                已保存的预测报告
                <input name="saved" type="file" accept=".json" required disabled={busy} />
              </label>
              <label>
                全员结算 · JSON　
                <a href="/settlement-demo.json" download>
                  下载模拟结算
                </a>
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
              <h3>
                {lock.experiment_id === 'demo-install' ? '模拟活动' : lock.experiment_id} · 预计净贡献优先选{' '}
                {lock.pick}
              </h3>
              <p>第 3 天未退支付率优先选 {lock.baseline}。金额单位为元 / 千人，平局保留对照组。</p>
              <a
                download="TrueIntent-lock.json"
                href={
                  'data:application/json;charset=utf-8,' + encodeURIComponent(JSON.stringify(lock, null, 2))
                }
              >
                保存预测报告
              </a>
              <small>SHA-256 · {lock.sha256}</small>
              {Object.entries(lock.versions).map(([key, v]) => (
                <article key={key}>
                  <h3>
                    {key} · ¥{money(v.yuan_per_1000)}
                  </h3>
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
                      <strong>{f.evidence}</strong>
                      <p>{f.suggested_fix}</p>
                      <small>对照观察 · {f.metric}</small>
                    </section>
                  ))}
                </article>
              ))}
            </div>
          )}
          {result && (
            <div aria-live="polite">
              <p>
                {result.experiment_id === 'demo-install' ? '模拟活动 · 仅演示计算' : result.experiment_id} ·
                预测 {result.pick} · 基线 {result.baseline}
              </p>
              <h3>
                相对基线{result.gain < 0 ? '多损失' : '少损失'} ¥{money(Math.abs(result.gain))} / 千人
              </h3>
              <p>
                模型错选损失 {money(result.regret)}，基线错选损失 {money(result.baseline_regret)} 元 /
                千人。仅比较本次活动。
              </p>
              {Object.entries(result.observed).map(([key, v]) => (
                <article key={key}>
                  <h3>
                    {key} · {v.assigned} 人 · 结算 ¥{money(v.yuan_per_1000)} / 千人
                  </h3>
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
