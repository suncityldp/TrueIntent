import type { ProviderConfig } from './types'
import { useEffect, useState } from 'react'
import { metrics, request, type Draft, type Metric } from './creatorApi'

const factors = { title: '标题', cover: '封面', opening: '开头' }
const statuses = {
  hits: '命中',
  misses: '预测失误',
  invalid: '分流异常',
  uncertain: '未分胜负',
  abstain: '未选版',
}
type Scope = Pick<Draft, 'factor' | 'method' | 'metric'> & {
  platform: string
  account: string
  format: string
  audience: string
}
type Counts = { hits: number; misses: number; probability: number }
type Item = Scope &
  Draft & {
    lock_id: string
    locked_at: number
    trial_id: string
    prior: Counts
    outcome: null | {
      status: keyof typeof statuses
      winner: string | null
      post_id: string
      opposite: Metric[]
      primary: { a: number; b: number; delta: number; interval: number[] }
    }
  }
type Group = Scope &
  Counts & {
    pending: number
    invalid: number
    uncertain: number
    abstain: number
    brier: number | null
    advantage: number | null
    paired: Record<string, { n: number; different: number; gain: number }>
  }
type Report = { items: Item[]; groups: Group[] }
const base = '/api/review/creator/ledger'
const pct = (v: number) => (v * 100).toFixed(1) + '%'
const pp = (v: number) => (v * 100).toFixed(2)
const scope = (x: Scope) =>
  [x.platform, x.account, x.format, x.audience, factors[x.factor], metrics[x.metric], x.method].join(' · ')

type Actions = { provider: ProviderConfig; prepare: (d: Draft) => void }
type Revision = {
  original: string
  revision: { text: string; quote: string; reason: string }
  pick: string | null
  votes: { pick: string | null; reason: string }[]
}
function Revise({ item, provider, prepare }: Actions & { item: Item }) {
  const [data, setData] = useState<Revision>()
  const [error, setError] = useState('')
  const [busy, setBusy] = useState(false)
  const { base_url, chat_model, api_key, temperature, call_budget, request_timeout_seconds } = provider
  async function send(form: HTMLFormElement) {
    setData(undefined)
    setError('')
    setBusy(true)
    try {
      setData(
        await request(
          'ledger/' + item.lock_id + '/revise',
          JSON.stringify({
            script: new FormData(form).get('script'),
            provider: { base_url, chat_model, api_key, temperature, call_budget, request_timeout_seconds },
          }),
        ),
      )
    } catch (e) {
      setError((e as Error).message)
    } finally {
      setBusy(false)
    }
  }
  return (
    <details>
      <summary>针对失误改稿并复测</summary>
      {!chat_model.trim() || !base_url.trim() ? (
        <p>请先配置聊天模型。</p>
      ) : (
        <>
          <p>
            向 {chat_model}（{base_url}
            ）发送两版文案、变量、主指标、胜负及反向指标和下方脚本。生成一版改稿，再交换顺序复测，共 3
            次调用。仅比较文案，使用原文而非素材编号。
          </p>
          <form
            onSubmit={(e) => {
              e.preventDefault()
              void send(e.currentTarget)
            }}
          >
            <fieldset disabled={busy}>
              <label>
                视频脚本
                <textarea
                  name="script"
                  rows={4}
                  required
                  maxLength={30000}
                  onChange={() => {
                    setData(undefined)
                    setError('')
                  }}
                />
              </label>
              <div className="r-buttons">
                <button>{busy ? '正在改稿和复测…' : '发送并改稿复测'}</button>
              </div>
            </fieldset>
          </form>
          {error && (
            <div role="alert" className="error">
              {error}
            </div>
          )}
          {data && (
            <div aria-live="polite">
              <p>A · 原稿　{data.original}</p>
              <strong>B · 改稿　{data.revision.text}</strong>
              <p>脚本依据　{data.revision.quote}</p>
              <p>{data.revision.reason}</p>
              {data.votes.map((v, i) => (
                <p key={i}>
                  第 {i + 1} 轮 · {v.pick ?? '未选版'}　{v.reason}
                </p>
              ))}
              <b>{data.pick ? '建议实测 ' + data.pick : '暂不选版'}</b>
              <div className="r-buttons">
                <button
                  onClick={() => {
                    prepare({
                      a: data.original,
                      b: data.revision.text,
                      method: '改稿复测 · ' + chat_model,
                      metric: item.metric,
                      scope: [item.platform, item.account, item.format],
                      audience: item.audience,
                      factor: item.factor,
                      pick: data.pick,
                    })
                    document.querySelector('.lg')?.scrollIntoView({ block: 'start' })
                  }}
                >
                  建立新实验
                </button>
              </div>
            </div>
          )}
        </>
      )}
    </details>
  )
}
function Receipt({ item: r, provider, prepare }: { item: Item } & Actions) {
  const o = r.outcome
  return (
    <article>
      <div className="r-flex">
        <strong>
          {r.trial_id} · {factors[r.factor]} · {metrics[r.metric]}
        </strong>
        <b className={'lg-status ' + (o?.status ?? '')}>{o ? statuses[o.status] : '待回填'}</b>
      </div>
      <p>
        {r.platform} · {r.account} · {r.format} · {r.audience}　{r.pick ? '预测 ' + r.pick : '未选版'}
        {o?.winner && ' → 实测 ' + o.winner}
      </p>
      {r.comparator && (
        <p>
          同场对照 · {r.comparator.method} · {r.comparator.pick ?? '未选版'}
        </p>
      )}
      {o && o.status !== 'invalid' && (
        <>
          <b>
            A {pct(o.primary.a)}　B {pct(o.primary.b)}
          </b>
          <p>
            B − A 为 {pp(o.primary.delta)} 个百分点，95% 区间为 {o.primary.interval.map(pp).join(' 至 ')}{' '}
            个百分点。
          </p>
          {o.opposite.length > 0 && (
            <p className="cr-tip">
              点击与{o.opposite.map((v) => metrics[v]).join('、')}方向相反，请检查开场是否兑现标题承诺。
            </p>
          )}
        </>
      )}
      {o?.status === 'invalid' && <p>曝光人数明显偏离 1∶1，已排除。请核对分流和去重口径。</p>}
      {!o && (
        <a href={base + '/template?lock_id=' + r.lock_id} download>
          下载本次回填表
        </a>
      )}
      {o?.status === 'misses' && (
        <Revise
          item={r}
          provider={provider}
          prepare={prepare}
          key={JSON.stringify([provider.base_url, provider.chat_model])}
        />
      )}
      <details>
        <summary>两版内容与锁定凭证</summary>
        <p>
          A · {r.a}
          <br />B · {r.b}
        </p>
        <p>
          {r.method} · 锁定时已有 {r.prior.hits + r.prior.misses} 场分出胜负
          {r.pick && ' · 当时平滑命中率 ' + pct(r.prior.probability)}
        </p>
        <small>
          {new Date(r.locked_at * 1000).toLocaleString()} {o && ' · 作品 ' + o.post_id}
          <br />
          {r.lock_id}
        </small>
      </details>
    </article>
  )
}

export default function Ledger({
  draft,
  clear,
  provider,
  prepare,
}: { draft?: Draft; clear: () => void } & Actions) {
  const [data, setData] = useState<Report>()
  const [note, setNote] = useState('')
  const [error, setError] = useState('')
  const [busy, setBusy] = useState(false)
  const [missOnly, setMissOnly] = useState(false)
  useEffect(() => {
    let current = true
    request('ledger')
      .then((d) => {
        if (current) setData(d)
      })
      .catch((e) => {
        if (current) setError(e.message)
      })
    return () => {
      current = false
    }
  }, [])
  async function submit(form: HTMLFormElement, upload: boolean) {
    setBusy(true)
    setNote('')
    setError('')
    const fields = new FormData(form)
    try {
      if (upload) {
        const { added, unchanged } = await request('ledger/import', fields)
        setNote('已回填 ' + added + ' 场，跳过 ' + unchanged + ' 条相同记录。')
        form.reset()
      } else {
        const receipt = await request(
          'ledger',
          JSON.stringify({
            ...Object.fromEntries(fields),
            comparator: draft?.comparator,
            pick: fields.get('pick') || null,
            randomized_single_change: fields.has('randomized_single_change'),
          }),
        )
        setNote(
          '已锁定 ' + receipt.trial_id + ' · ' + receipt.lock_id.slice(0, 12) + '。请在下方下载回填表。',
        )
        form.reset()
        clear()
      }
      setMissOnly(false)
      setData(await request('ledger'))
    } catch (e) {
      setError((e as Error).message)
    } finally {
      setBusy(false)
    }
  }
  const misses = data?.items.filter((r) => r.outcome?.status === 'misses') ?? []
  const pending = data?.items.filter((r) => !r.outcome).length ?? 0
  return (
    <div className="lg">
      <div className="cr-grid">
        <form
          className="r-panel"
          key={JSON.stringify(draft)}
          onSubmit={(e) => {
            e.preventDefault()
            void submit(e.currentTarget, false)
          }}
        >
          <div className="r-flex">
            <h2>发布前 · 锁定预测</h2>
            {draft && (
              <button type="button" onClick={clear}>
                改为手动填写
              </button>
            )}
          </div>
          <p>保留同一作品的其他内容，只测试一个变化。锁定后无法改写。记录保存在当前服务。</p>
          <fieldset disabled={busy || !data}>
            <div className="lg-fields">
              <label>
                平台
                <input
                  name="platform"
                  list="lg-platforms"
                  required
                  maxLength={120}
                  defaultValue={draft?.scope?.[0]}
                  readOnly={!!draft?.scope}
                  placeholder="B站"
                />
              </label>
              <datalist id="lg-platforms">
                {['B站', '抖音', '小红书'].map((v) => (
                  <option key={v}>{v}</option>
                ))}
              </datalist>
              <label>
                账号代号
                <input
                  name="account"
                  required
                  maxLength={120}
                  defaultValue={draft?.scope?.[1]}
                  readOnly={!!draft?.scope}
                />
              </label>
              <label>
                内容形式
                <input
                  name="format"
                  required
                  maxLength={120}
                  defaultValue={draft?.scope?.[2] ?? '视频'}
                  readOnly={!!draft?.scope}
                />
              </label>
              <label>
                受众
                <input
                  name="audience"
                  required
                  maxLength={120}
                  defaultValue={draft?.audience ?? '全部受众'}
                  readOnly={!!draft?.audience}
                />
              </label>
              <label>
                实验编号
                <input name="trial_id" required maxLength={120} placeholder="视频 001" />
              </label>
              <label>
                预测来源
                <input
                  name="method"
                  required
                  maxLength={120}
                  defaultValue={draft?.method ?? '人工'}
                  readOnly={!!draft}
                />
              </label>
              <label>
                唯一变量
                <select name="factor" defaultValue={draft?.factor}>
                  {Object.entries(factors)
                    .filter(([k]) => !draft || draft.factor === k)
                    .map(([k, v]) => (
                      <option key={k} value={k}>
                        {v}
                      </option>
                    ))}
                </select>
              </label>
              <label>
                主指标
                <select name="metric" defaultValue={draft?.metric ?? 'completed'}>
                  {Object.entries(metrics)
                    .filter(([k]) => !draft || draft.metric === k)
                    .map(([k, v]) => (
                      <option key={k} value={k}>
                        {v}
                      </option>
                    ))}
                </select>
              </label>
              {(['a', 'b'] as const).map((k) => (
                <label className="lg-content" key={k}>
                  {k.toUpperCase()} · 内容或素材编号
                  <input
                    name={k}
                    maxLength={500}
                    required
                    defaultValue={draft?.[k]}
                    readOnly={!!draft?.[k]}
                  />
                </label>
              ))}
              <label>
                发布前判断
                <select name="pick" defaultValue={draft?.pick ?? ''}>
                  {['', 'A', 'B']
                    .filter((k) => !draft || (draft.pick ?? '') === k)
                    .map((k) => (
                      <option key={k} value={k}>
                        {k ? '优先 ' + k : '暂不选版'}
                      </option>
                    ))}
                </select>
              </label>
            </div>
            {draft?.comparator && (
              <p className="cr-tip">
                同步锁定对照　{draft.comparator.method} · {draft.comparator.pick ?? '未选版'}
              </p>
            )}
            <label className="lg-confirm">
              <input type="checkbox" required name="randomized_single_change" />
              按用户 1∶1 随机分流，只改所选变量，观察 7 天。
            </label>
            <div className="r-buttons">
              <button className="r-primary">锁定本次预测</button>
            </div>
          </fieldset>
        </form>
        <section className="r-panel">
          <div className="r-flex">
            <h2>发布后 · 回填实测</h2>
            <b>{pending} 场待回填</b>
          </div>
          <p>
            从实验记录下载表格。保留锁定编号，填写作品 ID、发布时间和 7 天截止时间（Unix
            秒）。两版都填去重曝光人数、点击人数和主指标人数，未采集的列留空。
          </p>
          <form
            onSubmit={(e) => {
              e.preventDefault()
              void submit(e.currentTarget, true)
            }}
          >
            <fieldset disabled={busy || !data}>
              <label>
                7 天结果 · 支持多行 CSV
                <input type="file" required accept=".csv" name="file" />
              </label>
              <div className="r-buttons">
                <button>按锁定编号回填</button>
              </div>
            </fieldset>
          </form>
          <div aria-live="polite">
            {busy && <p>正在核对记录…</p>}
            {note && <p className="cr-tip">{note}</p>}
            {error && (
              <div role="alert" className="error">
                {error}
              </div>
            )}
          </div>
          <h3>同类实验的预测表现</h3>
          {!data?.groups.length && (
            <p>首场从 50% 开始。回填后按平台、账号、形式、受众、变量、主指标和预测来源分别更新。</p>
          )}
          {data?.groups.map((g, i) => (
            <article key={i}>
              <strong>{scope(g)}</strong>
              <p>
                命中 {g.hits} · 失误 {g.misses} · 未分胜负 {g.uncertain} · 未选版 {g.abstain} · 异常{' '}
                {g.invalid} · 待回填 {g.pending}
              </p>
              {g.advantage !== null && <b>预测版 − 另一版 · 平均 {pp(g.advantage)} 个百分点</b>}
              {Object.entries(g.paired).map(([name, x]) => (
                <p key={name}>
                  与{name}共同选版 {x.n} 场，其中 {x.different} 场不同。主方法减对照平均 {pp(x.gain)}{' '}
                  个百分点。
                </p>
              ))}
              {g.brier !== null && (
                <p>
                  平滑命中率 {pct(g.probability)} · Brier {g.brier.toFixed(3)}
                </p>
              )}
            </article>
          ))}
          {!!data?.groups.length && (
            <small>
              平均差按场次等权，包含未分胜负的选版。平滑命中率与 Brier 只用分出胜负的选版，Brier
              越低越好，始终预测 50% 得 0.25。
            </small>
          )}
        </section>
      </div>
      <section className="r-panel">
        <div className="r-flex">
          <h2>实验记录 · {data?.items.length ?? 0}</h2>
          {!!misses.length && (
            <div className="r-buttons">
              <button aria-pressed={missOnly} onClick={() => setMissOnly(!missOnly)}>
                {missOnly ? '查看全部' : '只看失误 · ' + misses.length}
              </button>
              <a href={base + '/failures'} download="creator-failures.json">
                下载失误回放 JSON
              </a>
            </div>
          )}
        </div>
        {!data?.items.length && <p>可先从发布前评估带入标题或封面判断，也可以在这里手动登记开头实验。</p>}
        {(missOnly ? misses : data?.items)?.map((r) => (
          <Receipt key={r.lock_id} item={r} provider={provider} prepare={prepare} />
        ))}
      </section>
    </div>
  )
}
