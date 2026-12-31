import type { ProviderConfig } from './types'
import { lazy, Suspense, useState } from 'react'
import './creator.css'
import Preflight from './Preflight'
import { metrics, request, type Draft, type Metric } from './creatorApi'

const Ledger = lazy(() => import('./CreatorLedger'))
const Xhs = lazy(() => import('./Xhs'))
const keys = Object.keys(metrics) as Metric[]
type Contrast = { a: number; b: number; interval: number[]; delta: number }
type Trial = { pick: string | null; metrics: Partial<Record<Metric, Contrast>>; opposite: Metric[] }
type Group = {
  platform: string
  account: string
  format: string
  pending: {
    post: string
    title: string
    early: number
    reached: boolean
    history: number
    typical: number | null
    pooled: number | null
    bounds: number[] | null
    pick: boolean | null
  }[]
  backtest: {
    n: number
    baseline_mae: number
    typical_mae: number
    total_error: number
    baseline_total_error: number
    covered: number
    reached: number
    decided: number
    correct: number
  } | null
}
const num = (n: number) => Math.round(n).toLocaleString('zh-CN')
const pct = (n: number) => (100 * n).toFixed(2) + '%'
const demo = {
  impressions: [30000, 30000],
  clicks: [2400, 3150],
  held_5s: [2010, 1850],
  midpoint: [1830, 1520],
  completed: [1520, 1160],
  follows: [95, 64],
}
function Experiment() {
  const [metric, setMetric] = useState<Metric>('completed')
  const [result, show] = useState<Trial>()
  const [error, fail] = useState('')
  const [busy, setBusy] = useState(false)
  const [example, setExample] = useState(true)
  function clear() {
    show(undefined)
    fail('')
  }
  async function compare(form: HTMLFormElement) {
    clear()
    setBusy(true)
    const data = new FormData(form)
    const arm = (id: string) =>
      Object.fromEntries(
        Object.keys(demo).map((k) => [k, data.get(id + k) === '' ? null : Number(data.get(id + k))]),
      )
    try {
      show(await request('compare', JSON.stringify({ a: arm('a'), b: arm('b'), metric })))
    } catch (e) {
      fail((e as Error).message)
    } finally {
      setBusy(false)
    }
  }
  return (
    <div className="cr-grid">
      <form
        className="r-panel"
        onSubmit={(e) => {
          e.preventDefault()
          void compare(e.currentTarget)
        }}
        onChange={clear}
      >
        <div className="r-flex">
          <h2>同一作品 · 两版素材</h2>
          {example && <small className="demo">模拟示例</small>}
        </div>
        <p>同一平台随机分组，固定观察期，只换标题或封面。各行按同一批用户去重，未采集的两栏都留空。</p>
        <fieldset disabled={busy}>
          <label>
            预先选定主指标
            <select value={metric} onChange={(e) => setMetric(e.target.value as Metric)}>
              {keys.map((k) => (
                <option key={k} value={k}>
                  {metrics[k]}人数 / 曝光人数
                </option>
              ))}
            </select>
          </label>
          <div className="cr-input">
            <span>人数</span>
            <strong>A · 原版</strong>
            <strong>B · 新版</strong>
            {(['impressions', ...keys] as const).map((k) => (
              <div className="cr-row" key={k}>
                <span>{k === 'impressions' ? '曝光' : metrics[k]}</span>
                {['a', 'b'].map((id, i) => (
                  <input
                    key={id}
                    type="number"
                    min={k === 'impressions' ? 1 : 0}
                    required={k === 'impressions' || k === 'clicks' || k === metric}
                    name={id + k}
                    aria-label={id + ' ' + k}
                    defaultValue={demo[k][i]}
                    readOnly={example}
                  />
                ))}
              </div>
            ))}
          </div>
          <div className="r-buttons">
            <button className="r-primary">比较两版</button>
            <button
              type="button"
              onClick={(e) => {
                for (const el of e.currentTarget.form!.querySelectorAll('input')) el.value = ''
                setExample(false)
                clear()
              }}
            >
              {example ? '换用我的数据' : '清空人数'}
            </button>
          </div>
        </fieldset>
        {error && (
          <div role="alert" className="error">
            {error}
          </div>
        )}
      </form>
      <section className="r-panel" aria-live="polite">
        <h2>
          {result ? (result.pick ? '优先采用 ' + result.pick : '暂不选版') : '每千名曝光用户能带来多少转化？'}
        </h2>
        {!result ? (
          <>
            <p>先确定要提升的是点击、持续观看还是关注，再比较两版。短于 5 秒的内容请留空 5 秒留存。</p>
            <div className="cr-tip">
              {example
                ? '试试模拟示例。新版获得更多点击，能带来更多完播吗？'
                : '如果两版的差值区间包含零，系统会暂缓选版。'}
            </div>
          </>
        ) : (
          <>
            <p>
              主指标为每千名曝光用户中的{metrics[metric]}人数。B 比 A 相差{' '}
              {(result.metrics[metric]!.delta * 1000).toFixed(1)} 人，95% 差值区间为{' '}
              {result.metrics[metric]!.interval.map((x) => (x * 1000).toFixed(1)).join(' 至 ')} 人。
            </p>
            {keys.map((k) => {
              const d = result.metrics[k]
              return (
                d && (
                  <div className="cr-stat" key={k}>
                    <strong>
                      {metrics[k]} {k === metric ? ' · 主指标' : ''}
                    </strong>
                    {(['a', 'b'] as const).map((id) => (
                      <div key={id}>
                        <span>{id.toUpperCase()}</span>
                        <i>
                          <b style={{ width: (100 * d[id]) / (Math.max(d.a, d.b) || 1) + '%' }} />
                        </i>
                        <span>{pct(d[id])}</span>
                      </div>
                    ))}
                  </div>
                )
              )
            })}
            <small>各项均以曝光为分母，条形长度仅在同一指标内比较。</small>
            {result.opposite.length > 0 && (
              <p className="cr-tip">
                点击与{result.opposite.map((k) => metrics[k]).join('、')}
                走势相反。复查标题承诺在开头是否兑现，下一轮只改开头并复测。
              </p>
            )}
            {!result.pick && <p>区间包含零。保留原版，下次按预定样本量重新比较。</p>}
          </>
        )}
      </section>
    </div>
  )
}
function Forecast() {
  const [groups, show] = useState<Group[]>()
  const [error, fail] = useState('')
  const [busy, setBusy] = useState(false)
  function clear() {
    show(undefined)
    fail('')
  }
  async function run(form: HTMLFormElement) {
    clear()
    const data = new FormData(form)
    setBusy(true)
    try {
      show(await request('forecast', data))
    } catch (e) {
      fail((e as Error).message)
    } finally {
      setBusy(false)
    }
  }
  return (
    <>
      <form
        className="r-panel"
        onChange={clear}
        onSubmit={(e) => {
          e.preventDefault()
          void run(e.currentTarget)
        }}
      >
        <div className="r-flex">
          <h2>首日播放 → 长尾播放</h2>
          <a download href="/creator-demo.csv">
            下载模拟 CSV
          </a>
        </div>
        <p>
          同平台、账号和内容形式分开估计。填写发布后满 24 小时的累计播放量，未到期的 7 天或 30
          天数据留空。文件交由当前站点计算。
        </p>
        <fieldset disabled={busy} className="cr-load">
          <label>
            历史与待预测作品
            <input name="file" type="file" accept=".csv" required />
          </label>
          <label>
            观察期
            <select name="days">
              <option value={7}>7 天</option>
              <option value={30}>30 天</option>
            </select>
          </label>
          <label>
            目标播放量
            <input name="target" type="number" min="1" defaultValue={10000} required />
          </label>
          <div className="r-buttons">
            <button className="r-primary">回测并预测</button>
          </div>
        </fieldset>
        {error && (
          <div role="alert" className="error">
            {error}
          </div>
        )}
      </form>
      {groups?.map((g) => {
        const t = g.backtest
        return (
          <section className="r-panel" key={JSON.stringify([g.platform, g.account, g.format])}>
            <h2>
              {g.platform} · {g.account} · {g.format}
            </h2>
            {t ? (
              <>
                <p>
                  时间回测 {t.n} 条 · 预测范围覆盖 {t.covered} 条 · 首日已达标 {t.reached} 条 · 其余明确判断{' '}
                  {t.decided} 条，其中 {t.correct} 条正确。
                </p>
                <p>
                  单条平均绝对误差从首日基线的 {num(t.baseline_mae)} 变为 {num(t.typical_mae)}{' '}
                  次。合计播放绝对误差从 {num(t.baseline_total_error)} 变为 {num(t.total_error)} 次。
                </p>
              </>
            ) : (
              <p>尚无足够的成熟作品做时间回测。</p>
            )}
            {g.pending.length > 1 && g.pending.every((v) => v.pooled !== null) && (
              <p className="cr-tip">
                待预测的 {g.pending.length} 条作品合计预计播放{' '}
                <b>{num(g.pending.reduce((total, v) => total + v.pooled!, 0))}</b> 次
              </p>
            )}
            {g.pending.map((v) => (
              <article key={v.post}>
                <div className="r-flex">
                  <strong>{v.title}</strong>
                  <em>
                    {v.reached
                      ? '首日已达标'
                      : v.pick === null
                        ? '暂不判断'
                        : v.pick
                          ? '预计达标'
                          : '预计未达标'}
                  </em>
                </div>
                <p>
                  首日 {num(v.early)} 次 · 可用历史 {v.history} 条
                </p>
                {v.bounds ? (
                  <div>
                    单条估计 <b>{num(v.typical!)}</b> 次 · 参考范围 {v.bounds.map(num).join(' – ')}
                  </div>
                ) : (
                  <small>至少需要 19 条发布前已到期的同组历史。</small>
                )}
              </article>
            ))}
            {!g.pending.length && <p>该组没有待预测作品。</p>}
            <small>
              单条取历史增长中位数，合计用汇总增长率。参考范围跨过目标时暂不判断。数值来自历史分布，平台流量变化可能影响覆盖率。
            </small>
          </section>
        )
      })}
    </>
  )
}
export default function Creator({ provider }: { provider: ProviderConfig }) {
  const [tab, setTab] = useState(() => {
    switch (location.hash) {
      case '#creator/forecast': return 1
      case '#creator/draft':
      case '#creator/preflight': return 2
      case '#creator/ledger': return 3
      case '#creator/xhs': return 4
      default: return 0
    }
  })
  const [draft, setDraft] = useState<Draft>()
  const [opened, setOpened] = useState(tab===4)
  function prepare(next: Draft) {
    setDraft(next)
    setTab(3)
  }
  return (
    <div className="review cr">
      <div className="r-buttons">
        <button aria-pressed={tab===4} className={tab===4?'r-primary':''} onClick={()=>{setOpened(true);setTab(4)}}>小红书笔记</button>
        {['标题与封面 A/B', '播放预测与回测', '发布前评估', '预测与复盘'].map((v, i) => (
          <button
            key={v}
            aria-pressed={tab === i}
            className={tab === i ? 'r-primary' : ''}
            onClick={() => setTab(i)}
          >
            {v}
          </button>
        ))}
      </div>
      {opened && <div hidden={tab!==4}><Suspense fallback={<p>载入笔记诊断…</p>}><Xhs provider={provider}/></Suspense></div>}
      <div hidden={tab !== 0}>
        <Experiment />
      </div>
      <div hidden={tab !== 1}>
        <Forecast />
      </div>
      <div hidden={tab !== 2}>
        <Preflight provider={provider} prepare={prepare} />
      </div>
      {tab === 3 && (
        <Suspense fallback={<p role="status">正在打开复盘记录…</p>}>
          <Ledger provider={provider} prepare={prepare} draft={draft} clear={() => setDraft(undefined)} />
        </Suspense>
      )}
    </div>
  )
}
