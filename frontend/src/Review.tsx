import { useEffect, useRef, useState } from 'react'
import CampaignDialog from './CampaignDialog'
import { Icon } from './Navigation'

type PickRow = { arm: string; coverage: number; cumulative_hit: number }
type Group = {
  name: string
  counts: Record<string, { clicks: number; paid: number; refunded: number }>
  net_rates: Record<string, number>
  shortlist: {
    win_or_tie: Record<string, number>
    outside_top_two_risk: number
    picks: PickRow[]
    mean_top_two: string[]
  }
  break_even_cost_pp: number
  expected_regret_pp: number
  pairs: { a: string; b: string; win: number; tie: number; loss: number }[]
}
type Report = {
  demo: boolean
  hours: number
  groups: Group[]
  calibration: { days: number; observations: number }
}
type Plan = Record<string, number>
const pct = (v: number) => (100 * v).toFixed(1) + '%'
const fmt = (v: number) => v.toLocaleString('zh-CN')
const windows = ['24 小时', '72 小时', '7 天']
const fields = [
  ['history', '成熟历史', 'start,group,arm,clicked,paid,refunded'],
  ['snapshot', '当前快照', 'start,as_of,group,arm,clicks,paid_clicks,refunded_clicks'],
]

function download(content: string, name: string) {
  const url = URL.createObjectURL(
    new Blob([content], { type: name.endsWith('.csv') ? 'text/csv' : 'application/json' }),
  )
  const a = document.createElement('a')
  a.href = url
  a.download = name
  a.click()
  setTimeout(() => URL.revokeObjectURL(url), 5000)
}
async function post<T>(path: string, body: FormData | string, signal: AbortSignal): Promise<T> {
  const response = await fetch('/api/review/' + path, {
    method: 'POST',
    body,
    signal,
    headers: typeof body === 'string' ? { 'Content-Type': 'application/json' } : undefined,
  })
  if (!response.ok) {
    const error = await response.json().catch(() => null)
    throw new Error(typeof error?.detail === 'string' ? error.detail : '服务返回异常，请检查接口和输入文件。')
  }
  return response.json()
}

function Coverage({
  picks,
  n,
  target,
  calibrated,
}: {
  picks: PickRow[]
  n: number
  target: number
  calibrated: boolean
}) {
  const [hover, setHover] = useState<number | null>(null)
  const active = hover ?? n - 1
  const x = (i: number) => 46 + (i * 412) / (picks.length - 1)
  const y = (v: number) => 148 - 122 * v
  const points = picks.map((p, i) => x(i) + ',' + y(p.coverage)).join(' ')
  return (
    <div className="coverage">
      <div className="r-flex">
        <strong>名单覆盖率</strong>
        <span className="r-secondary">{calibrated ? '历史校准估计' : '模拟估计 · 未校准'}</span>
      </div>
      <div className="r-metric" aria-live="polite">
        <b>{pct(picks[active].coverage)}</b>
        <span>
          {active + 1} 个名额{active !== n - 1 ? ' · 预览' : ''}
        </span>
        <em className={picks[active].coverage >= target ? 'hit' : ''}>
          {picks[active].coverage >= target ? '达到目标' : '未达目标'}
        </em>
      </div>
      <svg
        viewBox="0 0 504 182"
        className="r-plot"
        role="img"
        aria-label={picks.map((p, i) => i + 1 + '个名额 ' + pct(p.coverage)).join('，')}
      >
        <defs>
          <linearGradient id="plotFill" x1="0" y1="0" x2="0" y2="1">
            <stop stopColor="#6755EF" stopOpacity=".22" />
            <stop offset="1" stopColor="#6755EF" stopOpacity=".015" />
          </linearGradient>
        </defs>
        {[0, 0.5, 1].map((v) => (
          <g key={v}>
            <path d={'M46 ' + y(v) + 'H458'} stroke="#e4e6ef" />
            <text x="0" y={y(v) + 4}>
              {v * 100}%
            </text>
          </g>
        ))}
        <polygon fill="url(#plotFill)" points={'46,148 ' + points + ' 458,148'} />
        <path d={'M46 ' + y(target) + 'H458'} stroke="#008678" strokeDasharray="5 4" />
        <text x="493" textAnchor="end" y={y(target) + 4} style={{ fill: '#007568' }}>
          {Math.round(target * 100)}%
        </text>
        <polyline fill="none" stroke="#6046ed" strokeWidth="3" strokeLinejoin="round" points={points} />
        {picks.map((p, i) => (
          <g key={p.arm} onMouseEnter={() => setHover(i)} onMouseLeave={() => setHover(null)}>
            {i === active && <circle cx={x(i)} cy={y(p.coverage)} r="12" fill="#6155ED" opacity=".16" />}
            <circle
              cx={x(i)}
              cy={y(p.coverage)}
              r="5"
              fill={i === active ? '#6046ed' : 'white'}
              stroke="#6046ed"
              strokeWidth="2.5"
            />
            <text x={x(i)} y="173" textAnchor="middle">
              {i + 1} 个
            </text>
            <rect fill="transparent" x={x(i) - 35} y="4" width="70" height="172">
              <title>
                {p.arm} · {pct(p.coverage)}
              </title>
            </rect>
          </g>
        ))}
      </svg>
      <div className="r-steps" aria-label="不同名额的模拟覆盖率">
        {picks.map((p, i) => (
          <button
            type="button"
            key={p.arm}
            className={active === i ? 'on' : ''}
            onFocus={() => setHover(i)}
            onBlur={() => setHover(null)}
            onMouseEnter={() => setHover(i)}
            onMouseLeave={() => setHover(null)}
            onClick={() => setHover(i)}
          >
            {i + 1} 个名额<b>{pct(p.coverage)}</b>
          </button>
        ))}
      </div>
    </div>
  )
}

function Details({ group, n }: { group: Group; n: number }) {
  const [selected, select] = useState('')
  const s = group.shortlist
  const order = s.picks.map((p) => p.arm)
  const names = [
    ...order,
    ...Object.keys(group.counts)
      .filter((k) => !order.includes(k))
      .sort((a, b) => s.win_or_tie[b] - s.win_or_tie[a]),
  ]
  const arm = selected || names[0]
  const [cost, setCost] = useState('0.10')
  return (
    <>
      <section className="r-panel r-table">
        <div className="r-flex">
          <h2>
            候选方案 <small>{names.length}</small>
          </h2>
          <span className="r-secondary">预计 14 天净率 · 点击口径</span>
        </div>
        <div className="r-scroll">
          <table>
            <thead>
              <tr>
                <th>方案名称</th>
                <th>首日点击</th>
                <th>已支付 / 已退</th>
                <th>预计净率</th>
                <th>成为第一的概率</th>
                <th>复核名单</th>
              </tr>
            </thead>
            <tbody>
              {names.map((k, i) => {
                const c = group.counts[k]
                return (
                  <tr key={k}>
                    <td>
                      <span className={'r-index ' + (i < n ? 'in' : '')}>{i + 1}</span>
                      {k}
                      <small className="r-mobile-data">
                        {fmt(c.clicks)} 点击 · {pct(group.net_rates[k])} 净率
                      </small>
                    </td>
                    <td>{fmt(c.clicks)}</td>
                    <td>
                      {fmt(c.paid)} / {fmt(c.refunded)}
                    </td>
                    <td>{pct(group.net_rates[k])}</td>
                    <td>
                      <div className="r-prob">
                        <i>
                          <b style={{ width: pct(s.win_or_tie[k]) }} />
                        </i>
                        {pct(s.win_or_tie[k])}
                      </div>
                    </td>
                    <td>
                      {i < n ? (
                        <span className="r-picked">
                          <Icon name="check" />
                          入围
                        </span>
                      ) : (
                        <span className="r-secondary">候补</span>
                      )}
                    </td>
                  </tr>
                )
              })}
            </tbody>
          </table>
        </div>
        <p className="r-note">第一名包含并列。名单优先保留能覆盖不同获胜结果的方案，顺序可能与净率排名不同。</p>
      </section>
      <section className="r-panel r-inspect">
        <details>
          <summary>成对胜率与等待成本</summary>
          <div className="r-comparison">
            <div>
              <label>
                对比基准
                <select value={arm} onChange={(e) => select(e.target.value)}>
                  {names.map((k) => (
                    <option key={k}>{k}</option>
                  ))}
                </select>
              </label>
              <div className="r-pair">
                <span>对手</span>
                <span>胜</span>
                <span>平</span>
                <span>负</span>
              </div>
              {group.pairs
                .filter((p) => p.a === arm || p.b === arm)
                .map((p) => (
                  <div className="r-pair" key={p.a === arm ? p.b : p.a}>
                    <span>{p.a === arm ? p.b : p.a}</span>
                    <span>{pct(p.a === arm ? p.win : p.loss)}</span>
                    <span>{pct(p.tie)}</span>
                    <span>{pct(p.a === arm ? p.loss : p.win)}</span>
                  </div>
                ))}
            </div>
            <div>
              <label>
                等待一天的成本（净率百分点）
                <input type="number" min="0" step="0.01" value={cost} onChange={(e) => setCost(e.target.value)} />
              </label>
              <p>
                估计等待价值 <b>{group.break_even_cost_pp.toFixed(3)}</b> 个百分点
              </p>
              <p>
                {cost === '' || Number(cost) < 0
                  ? '请填写非负成本'
                  : Number(cost) < group.break_even_cost_pp
                    ? '等待价值高于假设成本，可在 24 小时后复核。'
                    : '假设成本不低于等待价值，可现在复核。'}
              </p>
              <p>按净率立即单选，预计错选损失 {group.expected_regret_pp.toFixed(3)} 个百分点。</p>
            </div>
          </div>
        </details>
      </section>
    </>
  )
}

export default function Review({ active }: { active: boolean }) {
  const [report, setReport] = useState<Report>()
  const [index, setIndex] = useState(0)
  const [slots, setSlots] = useState(0)
  const [target, setTarget] = useState(0.9)
  const [adaptive, setAdaptive] = useState(false)
  const [fixed, setFixed] = useState(2)
  const [plan, setPlan] = useState<Plan>()
  const [error, setError] = useState('')
  const [loading, setLoading] = useState(false)
  const [fileError, setFileError] = useState('')
  const dialog = useRef<HTMLDialogElement>(null)
  const request = useRef<AbortController | null>(null)
  const pristine = useRef(true)
  async function load(hours: number, files?: FormData) {
    request.current?.abort()
    const ctrl = new AbortController()
    request.current = ctrl
    setLoading(true)
    setFileError('')
    setError('')
    const form = files ?? new FormData()
    if (!files) form.set('demo_hours', String(hours))
    try {
      const data = await post<Report>('analyze', form, ctrl.signal)
      if (ctrl.signal.aborted) return
      setReport(data)
      setIndex((previous) => (data.demo && report?.demo ? previous : 0))
      if (!data.demo || !report?.demo) {
        setFixed(2)
        setSlots(data.groups.length * 2)
        setAdaptive(false)
      }
      setPlan(undefined)
      dialog.current?.close()
    } catch (e) {
      if (ctrl.signal.aborted) return
      const msg =
        e instanceof TypeError ? '无法连接分析服务，请检查后端并重试。' : String(e).replace(/^Error: /, '')
      if (files && dialog.current?.open) setFileError(msg)
      else setError(msg)
    } finally {
      if (!ctrl.signal.aborted) setLoading(false)
    }
  }
  useEffect(() => {
    if (active && pristine.current) {
      pristine.current = false
      void load(72)
    }
  }, [active])
  useEffect(() => {
    if (!adaptive || !report) return
    const ctrl = new AbortController()
    const curves = Object.fromEntries(report.groups.map((g) => [g.name, g.shortlist.picks.map((p) => p.coverage)]))
    setPlan(undefined)
    setError('')
    post<Plan>('allocate', JSON.stringify({ curves, slots, target }), ctrl.signal)
      .then((v) => {
        if (!ctrl.signal.aborted) setPlan(v)
      })
      .catch(() => {
        if (!ctrl.signal.aborted) {
          setAdaptive(false)
          setFixed(2)
          setSlots(report.groups.length * 2)
          setError('名额分配失败，已恢复固定名额。请检查本地服务。')
        }
      })
    return () => ctrl.abort()
  }, [report, adaptive, slots, target])
  const groups = report?.groups ?? []
  const g = groups[index]
  const nFor = (group: Group) =>
    adaptive ? (plan?.[group.name] ?? 0) : Math.min(fixed, group.shortlist.picks.length)
  const n = g ? nFor(g) : 0
  const busy = loading || (adaptive && !plan)
  const used = groups.reduce((sum, r) => sum + nFor(r), 0)
  const limit = groups.reduce((sum, r) => sum + r.shortlist.picks.length, 0)
  const calibrated = !!report?.calibration.observations
  const reached = groups.filter((r) => (r.shortlist.picks[nFor(r) - 1]?.coverage ?? 0) >= target).length
  const open = () => {
    setFileError('')
    dialog.current?.showModal()
  }
  return (
    <div className="review">
      <div className="r-heading">
        <div>
          <h1>
            方案决策台{' '}
            {report && (
              <small className={report.demo ? 'demo' : 'real'}>{report.demo ? '模拟示例' : '已导入 CSV'}</small>
            )}
          </h1>
          <p>根据早期支付与退款，筛选值得继续测试的方案。</p>
        </div>
        <div className="r-buttons">
          <CampaignDialog />
          {report && !report.demo && (
            <button onClick={() => void load(72)} disabled={loading}>
              返回示例
            </button>
          )}
          <button
            disabled={!n || busy}
            onClick={() =>
              download(
                JSON.stringify(
                  {
                    ...report,
                    strategy: adaptive ? 'adaptive' : 'fixed',
                    target,
                    slots: adaptive ? slots : used,
                    selected: groups.map((r) => ({
                      group: r.name,
                      arms: r.shortlist.picks.slice(0, nFor(r)).map((p) => p.arm),
                    })),
                  },
                  null,
                  2,
                ),
                'TrueIntent-' + (report?.demo ? 'demo-' : '') + report?.hours + 'h.json',
              )
            }
          >
            <Icon name="download" />
            导出报告
          </button>
          <button className="r-primary" onClick={open} disabled={loading}>
            <Icon name="upload" />
            导入数据
          </button>
        </div>
      </div>
      {error && (
        <div className="error" role="alert">
          {error} {!report && <button onClick={() => void load(72)}>重试</button>}
        </div>
      )}
      {loading && (
        <div role="status" className="r-status">
          正在计算方案排名与覆盖率…
        </div>
      )}
      {report && g && (
        <div aria-busy={busy}>
          <fieldset aria-label="模拟窗口与名额策略" disabled={loading} className="r-controls r-panel">
            <div className="r-control">
              <span>
                <Icon name="clock" />
                观察窗口
              </span>
              {report.demo ? (
                <div className="r-segment">
                  {[24, 72, 168].map((h, i) => (
                    <button
                      key={h}
                      aria-pressed={report.hours === h}
                      disabled={loading}
                      onClick={() => {
                        if (h !== report.hours) void load(h)
                      }}
                    >
                      {windows[i]}
                    </button>
                  ))}
                </div>
              ) : (
                <b>{report.hours} 小时</b>
              )}
            </div>
            <label>
              名额策略
              <select
                value={adaptive ? 'auto' : String(fixed)}
                onChange={(e) => {
                  setError('')
                  setPlan(undefined)
                  setAdaptive(e.target.value === 'auto')
                  if (e.target.value === 'auto') setSlots(used || groups.length * 2)
                  else setFixed(Number(e.target.value))
                }}
              >
                <option value="1">固定每组 1 个</option>
                <option value="2">固定每组 2 个</option>
                <option value="3">每组至多 3 个</option>
                <option value="auto">自适应分配</option>
              </select>
            </label>
            {adaptive && (
              <label>
                总名额上限
                <select value={slots} onChange={(e) => setSlots(+e.target.value)}>
                  {Array.from({ length: limit - groups.length + 1 }, (_, i) => i + groups.length).map((v) => (
                    <option key={v}>{v}</option>
                  ))}
                </select>
              </label>
            )}
            <label>
              覆盖目标
              <select value={target} onChange={(e) => setTarget(+e.target.value)}>
                {[0.7, 0.8, 0.85, 0.9, 0.95, 0.99].map((v) => (
                  <option key={v} value={v}>
                    {Math.round(v * 100)}%
                  </option>
                ))}
              </select>
            </label>
          </fieldset>
          {adaptive && (
            <p className="r-note" role="status">
              每组 1–3 个名额，优先补足覆盖目标。历史回放中，72 小时自适应分配的损失高于固定方案。
            </p>
          )}
          {n > 0 && (
            <>
              <section className="r-layout">
                <div className="r-panel r-groups">
                  <div className="r-flex">
                    <h2>实验分组</h2>
                    <span className="r-secondary">{adaptive ? used + ' / ' + slots : used} 个复核名额</span>
                  </div>
                  <div className="group-list">
                    {groups.map((row, i) => {
                      const count = nFor(row)
                      const value = row.shortlist.picks[count - 1].coverage
                      return (
                        <button key={row.name} onClick={() => setIndex(i)} aria-pressed={i === index}>
                          <svg className="r-ring" width="40" height="40" viewBox="0 0 40 40" aria-hidden>
                            <circle cx="20" cy="20" r="16" stroke="#e4e6f0" strokeWidth="4" fill="none" />
                            <circle
                              cx="20"
                              cy="20"
                              r="16"
                              pathLength="100"
                              stroke={value >= target ? '#12997f' : '#6753ee'}
                              strokeDasharray={100 * value + ' 100'}
                              strokeLinecap="round"
                              strokeWidth="4"
                              fill="none"
                              transform="rotate(-90 20 20)"
                            />
                            <text x="20" y="25" textAnchor="middle">
                              {count}
                            </text>
                          </svg>
                          <span>
                            <strong>{row.name}</strong>
                            <small>
                              {Object.keys(row.counts).length} 个方案 · 入围 {count} 个
                            </small>
                          </span>
                          <b>{pct(value)}</b>
                          <Icon name="arrow" />
                        </button>
                      )
                    })}
                  </div>
                  <div className="r-footer">
                    <Icon name="layers" />
                    {reached} / {groups.length} 组达到覆盖目标
                  </div>
                </div>
                <div className="r-panel">
                  <Coverage
                    key={g.name + report.hours + n}
                    picks={g.shortlist.picks}
                    n={n}
                    target={target}
                    calibrated={calibrated}
                  />
                </div>
              </section>
              <div className="r-context">
                <h2>{g.name}</h2>
                <span>
                  净率前两名均被反超的模拟风险 <b>{pct(g.shortlist.outside_top_two_risk)}</b>
                </span>
              </div>
              <Details key={g.name + report.hours} group={g} n={n} />
              <details className="r-explain">
                <summary>数据口径与模型校准</summary>
                <p>
                  {report.demo ? '使用合成历史与示例快照演示流程。' : '使用本次导入的历史与快照。'}目标为首日点击后
                  14 天内已支付且无退款。名单覆盖率指入围名单包含至少一名最终赢家的估计概率。
                </p>
                <p>
                  {calibrated
                    ? '使用 ' +
                      report.calibration.days +
                      ' 天历史逐日留一，依据 ' +
                      report.calibration.observations +
                      ' 条名单记录校准，校准前为 ' +
                      pct(g.shortlist.picks[n - 1].cumulative_hit) +
                      '。'
                    : '缺少可留出的合格历史，显示未校准的模拟频率。'}{' '}
                  所有结果仅供离线复核，不会更改线上流量。
                </p>
              </details>
            </>
          )}
        </div>
      )}
      <dialog
        ref={dialog}
        className="r-dialog"
        aria-labelledby="upload-title"
        onCancel={(e) => {
          if (loading) e.preventDefault()
        }}
      >
        <form
          onSubmit={(e) => {
            e.preventDefault()
            void load(0, new FormData(e.currentTarget))
          }}
        >
          <div className="r-flex">
            <h2 id="upload-title">导入决策数据</h2>
            <button type="button" disabled={loading} onClick={() => dialog.current?.close()} aria-label="关闭">
              <Icon name="close" />
            </button>
          </div>
          <p>上传两份 UTF-8 CSV。时间使用 Unix 秒，历史标签需在本次分组开始前满 14 天。仅在当前服务中计算。</p>
          {fields.map(([key, label, header]) => (
            <div key={key}>
              <div className="r-flex">
                <strong>{label}</strong>
                <button type="button" onClick={() => download(header + '\n', key + '.csv')}>
                  下载表头
                </button>
              </div>
              <input type="file" name={key} accept=".csv" required aria-label={label} />
              <small>
                {key === 'history'
                  ? '一行一次点击，未支付或未退款填空。'
                  : '每组至少两个方案，每方案至少 30 次点击。时点为 24、72 或 168 小时。'}
              </small>
            </div>
          ))}
          {fileError && (
            <div role="alert" className="error">
              {fileError}
            </div>
          )}
          <button className="r-primary" disabled={loading}>
            {loading ? '正在分析…' : '导入并分析'}
          </button>
        </form>
      </dialog>
    </div>
  )
}
