import { useEffect, useRef, useState, type FormEvent } from 'react'
import { request, creatorUrl } from './creatorApi'
import { entries, goals } from './xhsNote'
import './xhs-outcomes.css'

const path = 'xhs/outcomes/'
const trafficNames = { organic: '自然流量', paid: '付费投放', mixed: '混合来源', unknown: '未知' }
const factorNames = { title: '标题', cover: '封面', body: '正文及配图', bundle: '整篇' }
const baseNames = {
  readers: '阅读',
  exposed: '曝光',
  eligible: '符合条件',
  participants: '参与测试',
  assigned: '随机分配',
}
const statusNames = {
  observation: '自然观察',
  incomplete: '待补全',
  invalid: '不可比较',
  unresolved: '暂未分清',
  hit: '预测命中',
  miss: '预测未中',
  abstained: '未预测方向',
}
type Base = keyof typeof baseNames
type Factor = keyof typeof factorNames
type Version = { title: string; cover_text: string; body: string; assetHashes: string[] }
type Props = {
  draft: Version & {
    goal: string
    entry: string
    audience: string
    guard?: string
    method?: string
    prediction?: 'A' | 'B' | null
    reason?: string
  }
  alternative?: Version
}
type Plan = {
  account: string
  audience: string
  mode: 'observation' | 'random'
  goal: string
  entry: string
  denominator: Base
  unit: 'people' | 'events'
  traffic: keyof typeof trafficNames
  window_days: number
  definition: string
  guard: string
  max_loss_pp: number
  min_gain_pp: number
  min_per_arm: number
  factor: Factor
  method: string
  prediction: 'A' | 'B' | null
  reason: string
  parent_id: string | null
  rule_version: string
  a: { title: string; hash: string; asset_hashes: string[] }
  b: { title: string; hash: string; asset_hashes: string[] } | null
}
type Counts = { base: number | null; actions: number | null; guard: number | null }
type Summary = {
  rate_a: number | null
  rate_b: number | null
  delta: number | null
  low: number | null
  high: number | null
}
type Outcome = {
  status: keyof typeof statusNames
  winner: 'A' | 'B' | null
  reason: string
  recorded_at: number
  csv_sha256: string | null
  record: {
    post_id: string
    source: string
    published_at: number
    window_end: number
    b_post_id?: string | null
    b_published_at?: number | null
    b_window_end?: number | null
    complete: boolean
    disjoint: boolean
    a: Counts
    b: Counts | null
  }
  primary: Summary
  guard: Summary | null
}
type Item = {
  id: string
  locked_at: number
  digest: string
  plan: Plan
  outcome: Outcome | null
  prior: Group | null
  revision: number
}
type Group = Omit<Plan, 'a' | 'b' | 'parent_id' | 'prediction' | 'reason'> & {
  total: number
  settled: number
  decided: number
  hits: number
  misses: number
  abstained: number
  unresolved: number
  invalid: number
  pending: number
  median_per_thousand: number | null
  observations: number
  hit_rate: number | null
  no_pick_rate: number | null
  advice: string
}
type Dashboard = { items: Item[]; groups: Group[] }
type Submit = (endpoint: 'lock' | 'import' | 'record', payload: object) => void
const label = (key: string) => goals[key as keyof typeof goals] ?? key
const channel = (key: string) => entries[key as keyof typeof entries] ?? key
const actual = (count: number | null | undefined) => (count == null ? '未提供' : count.toLocaleString('zh-CN'))
const perThousand = (v: number | null | undefined) => (v == null ? '暂无' : v.toFixed(2))
const dateText = (value: number) => new Date(value * 1000).toLocaleString('zh-CN', { hour12: false })
function localTime(seconds?: number) {
  if (!seconds) return ''
  const date = new Date(seconds * 1000)
  return new Date(date.getTime() - date.getTimezoneOffset() * 60000).toISOString().slice(0, 19)
}
function denominators(goal: string): Base[] {
  if (goal === 'open') return ['exposed']
  if (goal === 'follow') return ['eligible']
  if (goal === 'reach') return ['eligible', 'exposed']
  if (goal === 'understand' || goal === 'awareness') return ['participants']
  return ['readers', 'exposed', 'eligible']
}
function versionPayload({ title, body, cover_text, assetHashes }: Version) {
  return { title, body, cover_text, asset_hashes: assetHashes }
}
function differences(a: Version, b: Version): Factor[] {
  const changed: Factor[] = []
  if (a.title.trim() !== b.title.trim()) changed.push('title')
  if (a.cover_text.trim() !== b.cover_text.trim() || (a.assetHashes[0] || '') !== (b.assetHashes[0] || ''))
    changed.push('cover')
  if (a.body.trim() !== b.body.trim() || a.assetHashes.slice(1).join() !== b.assetHashes.slice(1).join())
    changed.push('body')
  return changed
}

function VersionFields({ name, value, set }: { name: string; value: Version; set: (v: Version) => void }) {
  return (
    <div className="xo-version">
      <label>
        {name} 标题
        <input
          value={value.title}
          maxLength={180}
          required
          onChange={e => set({ ...value, title: e.target.value })}
        />
      </label>
      <label>
        {name} 封面大字
        <textarea
          aria-label={name + ' 封面大字'}
          rows={2}
          value={value.cover_text}
          maxLength={1500}
          onChange={e => set({ ...value, cover_text: e.target.value })}
        />
      </label>
      <label>
        {name} 正文
        <textarea
          aria-label={name + ' 正文'}
          rows={3}
          maxLength={20000}
          required
          value={value.body}
          onChange={e => set({ ...value, body: e.target.value })}
        />
      </label>
      {value.assetHashes.length > 0 && (
        <details>
          <summary>已带入 {value.assetHashes.filter(Boolean).length} 份封面及内页摘要</summary>
          {value.assetHashes.map(
            (hash, i) =>
              hash && (
                <small key={i}>
                  {i ? '内页 ' + i : '封面'}　{hash}
                </small>
              )
          )}
          <button type="button" onClick={() => set({ ...value, assetHashes: [] })}>
            去掉封面与内页摘要
          </button>
        </details>
      )}
    </div>
  )
}

function LockForm({
  draft,
  alternative,
  retest,
  submit,
  reload,
}: Props & { retest?: Item; submit: Submit; reload: () => void }) {
  const plan = retest?.plan
  const [random, setRandom] = useState(plan?.mode === 'random')
  const [compare, setCompare] = useState(Boolean(plan?.b || alternative))
  const [basis] = useState(() => JSON.stringify({ draft, alternative }))
  const changed = basis !== JSON.stringify({ draft, alternative })
  const [a, setA] = useState<Version>(draft)
  const [b, setB] = useState<Version>(alternative ?? draft)
  const [goal, setGoal] = useState(
    plan?.goal ?? (draft.goal in goals && draft.goal !== 'general' ? draft.goal : '')
  )
  const [guard, setGuard] = useState(plan?.guard ?? draft.guard ?? '')
  const imported = !retest && !!(draft.method || draft.prediction || draft.reason)
  const [judgment, setJudgment] = useState({
    method: imported && draft.method ? draft.method : '编辑判断',
    prediction: imported && alternative ? (draft.prediction ?? '') : '',
    reason: imported ? (draft.reason ?? '') : '',
    linked: imported,
  })
  const [confirmed, setConfirmed] = useState(false)
  const [randomized, setRandomized] = useState(false)
  const both = random || compare
  const changes = both ? differences(a, b) : []
  const factor = changes.length === 1 ? changes[0] : 'bundle'
  const invalid = both && (changes.length === 0 || (random && changes.length !== 1))
  const validBases = denominators(goal)
  const promptTitle = both ? '选择或暂缓理由' : '希望验证的问题'

  function invalidate() {
    setConfirmed(false)
    setRandomized(false)
    setJudgment({ method: '编辑判断', prediction: '', reason: '', linked: false })
  }

  function lock(e: FormEvent<HTMLFormElement>) {
    e.preventDefault()
    if (changed || invalid || !confirmed || (random && !randomized)) return
    const form = new FormData(e.currentTarget)
    const field = (key: string) => String(form.get(key) ?? '').trim()
    submit('lock', {
      mode: random ? 'random' : 'observation',
      account: field('account'),
      audience: field('audience'),
      goal,
      entry: field('entry'),
      traffic: field('traffic'),
      denominator: random ? 'assigned' : field('denominator'),
      unit: random ? 'people' : field('unit'),
      method: field('method'),
      reason: field('reason'),
      definition: field('definition'),
      window_days: Number(field('window')),
      guard: guard.trim(),
      max_loss_pp: Number(field('loss')),
      min_gain_pp: Number(field('gain')),
      min_per_arm: random ? Number(field('min')) : 1,
      factor,
      prediction: both ? field('prediction') || null : null,
      parent_id: retest?.id ?? null,
      confirmed,
      randomized: random && randomized,
      a: versionPayload(a),
      b: both ? versionPayload(b) : null,
    })
  }

  return (
    <form
      className="xn-input"
      onSubmit={lock}
      onChange={e => {
        const name = e.target.getAttribute('name')
        if (name !== 'confirm') setConfirmed(false)
        if (name === 'audience' || name === 'entry') invalidate()
      }}
    >
      <h3>{retest ? '建立复测记录' : '新建图文记录'}</h3>
      {retest && (
        <div className="xo-callout">
          沿用 {retest.id.slice(0, 10)} 的条件。请核对本次稿件，原稿仅保留摘要，不会自动还原。
        </div>
      )}
      {changed && (
        <div className="xo-callout">
          笔记或试读结果有更新，旧表已暂停保存。
          <button type="button" onClick={reload}>
            重新带入诊断稿
          </button>
          <small>会重填本表，覆盖尚未保存的修改。</small>
        </div>
      )}
      <div className="xn-goals">
        <button
          type="button"
          aria-pressed={!random}
          onClick={() => {
            setRandom(false)
            setConfirmed(false)
            setRandomized(false)
          }}
        >
          日常观察
        </button>
        <button
          type="button"
          aria-pressed={random}
          onClick={() => {
            setRandom(true)
            setConfirmed(false)
          }}
        >
          随机 A/B
        </button>
      </div>
      <p>
        {random
          ? '同一作品等量随机分流。先锁定差异与判断，再开始实验。'
          : '支持单篇和两篇自然发布的图文。用于查找线索，不能认定改稿带来了增长。'}
      </p>
      <div className="xn-fields">
        <label>
          账号代号
          <input
            name="account"
            defaultValue={plan?.account}
            readOnly={!!plan}
            placeholder="如 门店一号"
            maxLength={120}
            required
          />
        </label>
        <label>
          目标读者
          <input
            name="audience"
            defaultValue={plan?.audience ?? draft.audience}
            maxLength={160}
            required
            placeholder="如 周末找活动的情侣"
          />
        </label>
        <label>
          复盘主目标
          <select
            aria-label="复盘主目标"
            required
            disabled={!!plan}
            value={goal}
            onChange={e => {
              setGoal(e.target.value)
              invalidate()
            }}
          >
            <option value="" disabled>
              选择一项行动
            </option>
            {Object.entries(goals)
              .filter(([key]) => key !== 'general')
              .map(([key, name]) => (
                <option key={key} value={key}>
                  {name}
                </option>
              ))}
          </select>
        </label>
        <label>
          流量入口
          <select aria-label="流量入口" name="entry" defaultValue={plan?.entry ?? (draft.entry || 'unknown')}>
            {Object.entries(entries).map(([key, name]) => (
              <option key={key} value={key}>
                {name}
              </option>
            ))}
          </select>
        </label>
      </div>
      <label>
        主指标口径
        <input
          name="definition"
          defaultValue={plan?.definition}
          required
          maxLength={300}
          placeholder="例如，同一人主动询问可约日期只计一次"
        />
      </label>
      <div className="xn-fields">
        <label>
          流量来源
          <select aria-label="流量来源" name="traffic" defaultValue={plan?.traffic ?? 'unknown'}>
            {Object.entries(trafficNames).map(([key, name]) => (
              <option key={key} value={key}>
                {name}
              </option>
            ))}
          </select>
        </label>
        <label>
          观察天数
          <input type="number" name="window" min={1} max={365} required defaultValue={plan?.window_days ?? 7} />
        </label>
        {random ? (
          <label>
            每组最少分流人数
            <input
              type="number"
              name="min"
              min={1}
              required
              placeholder="按实验设计填写"
              defaultValue={plan?.mode === 'random' ? plan.min_per_arm : undefined}
            />
          </label>
        ) : (
          <label>
            统计单位
            <select aria-label="统计单位" name="unit" defaultValue={plan?.unit ?? 'people'}>
              <option value="people">去重人数</option>
              <option value="events">次数</option>
            </select>
          </label>
        )}
        {!random && (
          <label>
            统计分母
            <select
              aria-label="统计分母"
              key={goal}
              name="denominator"
              defaultValue={plan && validBases.includes(plan.denominator) ? plan.denominator : validBases[0]}
            >
              {validBases.map(key => (
                <option key={key} value={key}>
                  {baseNames[key]}
                </option>
              ))}
            </select>
          </label>
        )}
        {random && (
          <label>
            最低收益（百分点）
            <input
              type="number"
              name="gain"
              min={0}
              max={100}
              step="any"
              required
              defaultValue={plan?.min_gain_pp ?? 0}
            />
          </label>
        )}
      </div>
      {random && <small>分母为该组全部随机分配的用户，含未点开的人。请按实验设计填写每组样本量与最低收益。</small>}
      {!random && goal === 'follow' && (
        <small>符合条件指此前未关注的阅读者。缺少这项人数时只能记录新增关注，分母留空。</small>
      )}
      <label>
        保护指标（选填）
        <input
          maxLength={160}
          value={guard}
          onChange={e => setGuard(e.target.value)}
          placeholder="填入越高越好的行动，例如正确理解价格"
        />
      </label>
      {random && !!guard.trim() && (
        <label>
          保护指标最大可接受下降（百分点）
          <input
            type="number"
            name="loss"
            min={0}
            max={100}
            step="any"
            required
            defaultValue={plan?.max_loss_pp ?? 0}
          />
        </label>
      )}
      <h3>核对图文版本</h3>
      <VersionFields
        name="A"
        value={a}
        set={v => {
          setA(v)
          invalidate()
        }}
      />
      {!random && (
        <label className="xn-check">
          <input
            type="checkbox"
            checked={compare}
            onChange={e => {
              setCompare(e.target.checked)
              invalidate()
              if (e.target.checked && !b.title && !b.body) setB(a)
            }}
          />
          再加入一篇作观察对照
        </label>
      )}
      {both && (
        <>
          <div className="r-buttons">
            <button
              type="button"
              onClick={() => {
                setB(a)
                invalidate()
              }}
            >
              将 A 复制到 B
            </button>
            <small>
              {changes.length ? '变化项　' + changes.map(k => factorNames[k]).join('、') : '两篇内容相同'}
            </small>
          </div>
          <VersionFields
            name="B"
            value={b}
            set={v => {
              setB(v)
              invalidate()
            }}
          />
          {invalid && (
            <p className="xo-caution">
              {changes.length ? '随机实验只允许改动一项，请保留其他内容。' : '请修改 B 稿，确保两版可区分。'}
            </p>
          )}
        </>
      )}
      {imported && (
        <small>
          {judgment.linked
            ? '已带入试读判断。请核对版本、结论和理由，锁定后仅作事前记录。'
            : '内容或读者条件已变，已解除试读关联。请重新判断。'}
        </small>
      )}
      <div className="xn-fields">
        <label>
          判断方法或模型版本
          <input
            name="method"
            required
            value={judgment.method}
            onChange={e => setJudgment({ ...judgment, method: e.target.value })}
            maxLength={160}
          />
        </label>
        {both && (
          <label>
            预期方向
            <select
              aria-label="预期方向"
              name="prediction"
              value={judgment.prediction}
              onChange={e => setJudgment({ ...judgment, prediction: e.target.value })}
            >
              <option value="">暂不选版</option>
              <option>A</option>
              <option>B</option>
            </select>
          </label>
        )}
      </div>
      <label>
        {promptTitle}
        <textarea
          name="reason"
          aria-label={promptTitle}
          rows={2}
          value={judgment.reason}
          onChange={e => setJudgment({ ...judgment, reason: e.target.value })}
          required
          maxLength={300}
          placeholder="例如，首屏写清双人总价能否减少误解"
        />
      </label>
      {random && (
        <label className="xn-check">
          <input type="checkbox" checked={randomized} onChange={e => setRandomized(e.target.checked)} required />
          确认按用户 1∶1 随机分流，只改一项，同一人固定看同一版。
        </label>
      )}
      <label className="xn-check">
        <input
          name="confirm"
          type="checkbox"
          required
          checked={confirmed}
          onChange={e => setConfirmed(e.target.checked)}
        />
        我已核对内容与统计口径，同意保存标题摘录、稿件摘要和计划。仅填脱敏信息。
      </label>
      <div className="r-buttons">
        <button className="r-primary" disabled={changed || !confirmed || invalid || (random && !randomized)}>
          {random ? '锁定随机实验' : '保存观察记录'}
        </button>
      </div>
    </form>
  )
}

function FillForm({ item, submit }: { item: Item; submit: Submit }) {
  const { plan, outcome } = item
  const old = outcome?.record
  const [start, setStart] = useState(localTime(old?.published_at))
  const [separate, setSeparate] = useState(old ? !!old.b_post_id : !!plan.b && plan.mode === 'observation')
  const [startB, setStartB] = useState(localTime(old?.b_published_at ?? undefined))
  const [complete, setComplete] = useState(true)
  const [file, setFile] = useState<File>()
  const [consent, setConsent] = useState(false)
  const [manual, setManual] = useState(true)
  const published_at = new Date(start).getTime() / 1000
  const window_end = published_at + plan.window_days * 86400
  const unit = plan.unit === 'people' ? '人数' : '次数'
  const random = plan.mode === 'random'
  const validStart = !random || published_at >= item.locked_at
  const b_published_at = new Date(startB).getTime() / 1000
  const b_window_end = b_published_at + plan.window_days * 86400
  const expired = window_end <= Date.now() / 1000
  const expiredB = !separate || b_window_end <= Date.now() / 1000
  const confirmation = (
    <label className="xn-check">
      <input
        type="checkbox"
        name="consent"
        required
        checked={consent}
        onChange={e => setConsent(e.target.checked)}
      />
      已核对来源、作品和时间窗。填入的数值不能覆盖，未采集的项请留空。
    </label>
  )

  function fill(e: FormEvent<HTMLFormElement>) {
    e.preventDefault()
    if (!consent) return
    if (!manual) {
      if (!file) return
      const payload = new FormData()
      payload.append('id', item.id)
      payload.append('file', file)
      submit('import', payload)
      return
    }
    const data = new FormData(e.currentTarget)
    function count(key: string) {
      const s = data.get(key)
      return s == null || s === '' ? null : Number(s)
    }
    function values(key: string) {
      return { base: count(key + '_base'), actions: count(key + '_actions'), guard: count(key + '_guard') }
    }
    submit('record', {
      id: item.id,
      post_id: data.get('post_id'),
      source: data.get('source'),
      published_at,
      window_end,
      ...(separate ? { b_post_id: data.get('b_post_id'), b_published_at, b_window_end } : {}),
      a: values('a'),
      b: plan.b ? values('b') : null,
      complete,
      disjoint: random && data.has('disjoint'),
    })
  }
  function row(key: 'a' | 'b') {
    const version = key.toUpperCase()
    const prior = old?.[key]
    const countInput = (name: keyof Counts, title: string) => (
      <label>
        {version} {title}
        <input
          type="number"
          min={0}
          name={key + '_' + name}
          required={complete}
          readOnly={prior?.[name] != null}
          defaultValue={prior?.[name] ?? ''}
        />
      </label>
    )
    return (
      <div className={'xo-counts' + (plan.guard ? ' guarded' : '')}>
        {countInput('base', baseNames[plan.denominator] + unit)}
        {countInput('actions', '目标' + unit)}
        {!!plan.guard && countInput('guard', '保护指标' + unit)}
      </div>
    )
  }

  return (
    <form
      className="xo-form"
      onSubmit={fill}
      onChange={e => {
        if (e.target.getAttribute('name') !== 'consent') setConsent(false)
      }}
    >
      <div className="xo-bar">
        <h3>{old ? '补齐已知数据' : '回填实际数据'}</h3>
        <a href={creatorUrl(path + 'template/' + encodeURIComponent(item.id))} download>
          下载本次 CSV 模板
        </a>
      </div>
      <div className="xn-goals">
        <button
          type="button"
          aria-pressed={manual}
          onClick={() => {
            setManual(true)
            setFile(undefined)
            setConsent(false)
          }}
        >
          手动回填
        </button>
        <button
          type="button"
          aria-pressed={!manual}
          onClick={() => {
            setManual(false)
            setConsent(false)
          }}
        >
          导入 CSV
        </button>
      </div>
      <fieldset className="xo-form" disabled={!manual} hidden={!manual}>
        <label>
          作品代号
          <input
            name="post_id"
            defaultValue={old?.post_id}
            readOnly={!!old}
            required
            maxLength={120}
            placeholder="用脱敏编号标记作品"
          />
        </label>
        <label>
          数据来源
          <input
            name="source"
            defaultValue={old?.source}
            readOnly={!!old}
            required
            maxLength={300}
            placeholder="例如，运营后台同一自然流量报表"
          />
        </label>
        <label>
          发布时间（本地）
          <input
            type="datetime-local"
            required
            step={1}
            value={start}
            readOnly={!!old}
            onChange={e => setStart(e.target.value)}
          />
        </label>
        {start && Number.isFinite(published_at) && (
          <small className={validStart && expired ? '' : 'xo-caution'}>
            统计截止 {dateText(window_end)}。
            {!validStart ? '随机实验需先锁定，再分流发布。' : !expired ? '观察窗口未满，请到期后回填。' : ''}
          </small>
        )}
        {!random && plan.b && (
          <>
            <label className="xn-check">
              <input
                type="checkbox"
                disabled={!!old}
                checked={separate}
                onChange={e => setSeparate(e.target.checked)}
              />
              B 是另一篇笔记。仅同一批次且窗口完全一致时，共用上方代号与时间。
            </label>
            {separate && (
              <>
                <label>
                  B 作品代号
                  <input
                    name="b_post_id"
                    defaultValue={old?.b_post_id ?? ''}
                    readOnly={!!old}
                    required
                    maxLength={120}
                  />
                </label>
                <label>
                  B 发布时间（本地）
                  <input
                    type="datetime-local"
                    required
                    step={1}
                    value={startB}
                    readOnly={!!old}
                    onChange={e => setStartB(e.target.value)}
                  />
                </label>
                {startB && Number.isFinite(b_published_at) && (
                  <small className={expiredB ? '' : 'xo-caution'}>
                    B 统计截止 {dateText(b_window_end)}。{!expiredB && '观察窗口未满。'}
                  </small>
                )}
              </>
            )}
          </>
        )}
        <p>
          {plan.definition}
          {plan.guard ? '　保护指标为“' + plan.guard + '”。' : ''}
        </p>
        {row('a')}
        {plan.b && row('b')}
        {random && (
          <label className="xn-check">
            <input name="disjoint" type="checkbox" defaultChecked={old?.disjoint} required />
            已按用户去重，A、B 两组没有重叠用户。
          </label>
        )}
        <label className="xn-check">
          <input type="checkbox" checked={complete} onChange={e => setComplete(e.target.checked)} />
          数据已齐，归因或退款观察期已结束。缺少数据时取消勾选，保留待补全记录。
        </label>
      </fieldset>
      {!manual && (
        <div className="xo-form">
          <p>本次模板只填一组。时间用 Unix 秒，布尔值用 1 或 0，数字留空表示未知。只上传已脱敏的记录。</p>
          <label>
            选择回填文件
            <input type="file" accept=".csv,text/csv" required onChange={e => setFile(e.target.files?.[0])} />
          </label>
        </div>
      )}
      {confirmation}
      <div className="r-buttons">
        <button
          className="r-primary"
          disabled={!consent || (manual ? !expired || !expiredB || !validStart : !file)}
        >
          {manual ? (complete ? '确认回填' : '保存待补数据') : '导入并核对'}
        </button>
      </div>
    </form>
  )
}

function Rates({ item, guard = false }: { item: Item; guard?: boolean }) {
  const { plan, outcome } = item
  if (!outcome) return null
  const summary = guard ? outcome.guard : outcome.primary
  const key = guard ? 'guard' : 'actions'
  const unit = plan.unit === 'people' ? '人' : '次'
  function rate(version: 'a' | 'b', value?: number | null) {
    const data = outcome!.record[version]
    if (!data) return null
    return (
      <div>
        <span>
          {version.toUpperCase()}　{actual(data[key])} / {actual(data.base)}
        </span>
        <strong>{perThousand(value)}</strong>
      </div>
    )
  }
  return (
    <div className="xo-rate">
      <small>{guard ? '保护指标 · ' + plan.guard : '主指标 · ' + plan.definition}</small>
      <div>
        <span>
          动作 / {baseNames[plan.denominator]}
          {plan.unit === 'people' ? '人数' : '次数'}
        </span>
        <span>每千{unit}</span>
      </div>
      {rate('a', summary?.rate_a)}
      {rate('b', summary?.rate_b)}
      {summary?.delta != null && (
        <p>
          B − A　{summary.delta > 0 ? '+' : ''}
          {perThousand(summary.delta)} / 千{unit}
          {summary.low != null && summary.high != null && (
            <>
              　95% 区间为 {perThousand(summary.low)} 至 {perThousand(summary.high)}
            </>
          )}
        </p>
      )}
    </div>
  )
}

function Status({ item }: { item: Item }) {
  const value = item.outcome?.status
  return <span className={'xo-status ' + (value ?? 'waiting')}>{value ? statusNames[value] : '待回填'}</span>
}

function Revisions({ item }: { item: Item }) {
  const [events, setEvents] = useState<{ outcome: Outcome; digest: string }[]>([])
  const [error, setError] = useState('')
  const [loading, setLoading] = useState(false)
  async function load() {
    if (loading || events.length) return
    setLoading(true)
    setError('')
    try {
      const data = await request(path + 'history/' + encodeURIComponent(item.id))
      setEvents(data.events)
    } catch (e) {
      setError(e instanceof Error ? e.message : '无法读取回填历史。')
    } finally {
      setLoading(false)
    }
  }
  return (
    <details
      onToggle={e => {
        if (e.currentTarget.open) void load()
      }}
    >
      <summary>回填凭证 · {item.revision} 次</summary>
      {error && <p role="alert">{error}</p>}
      {loading && <small>正在读取…</small>}
      {events.map(({ outcome: o, digest }, i) => (
        <div key={digest} className="xo-callout">
          <strong>
            第 {i + 1} 次 · {statusNames[o.status]} · {dateText(o.recorded_at)}
          </strong>
          <small>
            {o.record.source} · {o.csv_sha256 ? 'CSV 导入' : '手动回填'}
          </small>
          {[o.record.a, o.record.b].map(
            (counts, j) =>
              counts && (
                <small key={j}>
                  {j ? 'B' : 'A'}　目标 {actual(counts.actions)} / 分母 {actual(counts.base)}
                  {item.plan.guard && ' · 保护指标 ' + actual(counts.guard)}
                </small>
              )
          )}
          {o.csv_sha256 && <small>CSV 摘要　{o.csv_sha256}</small>}
          <small>记录摘要　{digest}</small>
        </div>
      ))}
    </details>
  )
}

function Receipt({ item, submit, retest }: { item: Item; submit: Submit; retest: () => void }) {
  const { plan: p, outcome: o } = item
  const observation = p.mode === 'observation'
  return (
    <section className="xn-input">
      <div className="xo-bar">
        <h3>
          {p.account} · {label(p.goal)}
        </h3>
        <Status item={item} />
      </div>
      <p>
        {observation ? '日常观察' : '随机 A/B'}　{channel(p.entry)} · {trafficNames[p.traffic]} · {p.audience} ·{' '}
        {p.window_days} 天
      </p>
      <div className="xo-callout">
        <strong>A　{p.a.title}</strong>
        {p.b && <strong>B　{p.b.title}</strong>}
        <p>
          {p.b &&
            '比较' + factorNames[p.factor] + ' · ' + (p.prediction ? '预期 ' + p.prediction : '暂不选版') + '　'}
          {p.reason}
        </p>
      </div>
      <details>
        <summary>统计口径与锁定凭证</summary>
        <p>
          {p.definition}　按{baseNames[p.denominator]}
          {p.unit === 'events' ? '次数' : '人数'}计算。
        </p>
        {p.guard && (
          <p>
            保护指标　{p.guard}
            {!observation && '，最多下降 ' + p.max_loss_pp + ' 个百分点'}
          </p>
        )}
        {!observation && (
          <p>
            每组至少 {p.min_per_arm} 人。差值至少达到 {p.min_gain_pp} 个百分点。
          </p>
        )}
        <small>
          方法　{p.method} · {dateText(item.locked_at)}
        </small>
        {p.rule_version && <small>规则版本　{p.rule_version}</small>}
        {item.prior ? (
          <small>
            锁定前同口径已结算 {item.prior.settled} 条。
            {observation
              ? '单篇观察中位数 ' +
                perThousand(item.prior.median_per_thousand) +
                ' / 千' +
                (p.unit === 'people' ? '人' : '次')
              : '可判断 ' + item.prior.decided + ' 场，命中 ' + item.prior.hits + ' 场。'}
          </small>
        ) : (
          <small>锁定时暂无可比历史。</small>
        )}
        <small>编号　{item.id}</small>
        {p.parent_id && <small>上轮　{p.parent_id}</small>}
        <small>计划摘要　{item.digest}</small>
        <small>A 稿　{p.a.hash}</small>
        {p.b && <small>B 稿　{p.b.hash}</small>}
        {[p.a, p.b].map((v, i) =>
          v?.asset_hashes.map(
            (hash, j) =>
              hash && (
                <small key={i + '-' + j}>
                  {i ? 'B' : 'A'} · {j ? '内页 ' + j : '封面'}　{hash}
                </small>
              )
          )
        )}
      </details>
      {o && (
        <>
          <div className="xo-callout">
            <strong>
              {observation ? '仅作观察，不能推断改稿效果' : o.winner ? '实测占优　' + o.winner : '暂不选版'}
            </strong>
            <p>{o.reason}</p>
          </div>
          <Rates item={item} />
          {p.guard && <Rates item={item} guard />}
          <small>
            作品　{o.record.post_id} · {o.record.source}
            <br />
            {dateText(o.record.published_at)} 至 {dateText(o.record.window_end)}
          </small>
          {o.record.b_post_id && o.record.b_published_at && o.record.b_window_end && (
            <small>
              B 作品　{o.record.b_post_id}
              <br />
              {dateText(o.record.b_published_at)} 至 {dateText(o.record.b_window_end)}
            </small>
          )}
          <Revisions key={item.id + ':' + item.revision} item={item} />
          {o.status === 'miss' && (
            <p className="xo-caution">预测与实测方向相反。先核对人群、入口、素材和交易条件，再选一项复测。</p>
          )}
        </>
      )}
      {!o || o.status === 'incomplete' ? (
        <FillForm key={item.id + JSON.stringify(o?.record)} item={item} submit={submit} />
      ) : (
        <div className="r-buttons">
          <button type="button" onClick={retest}>
            按这组条件复测
          </button>
          <small>另存新记录，保留原判断。</small>
        </div>
      )}
    </section>
  )
}

function Calibration({ groups }: { groups: Group[] }) {
  return (
    <section className="xn-input">
      <h3>账号校准</h3>
      <p>只按可比口径核对发布前判断。预测命中率反映过去选版方向，不代表用户转化概率。</p>
      {groups.length === 0 && <p>尚无可用分组，回填结果后再查看。</p>}
      {groups.map((g, index) => (
        <div className="xo-rate" key={index}>
          <b>
            {g.account} · {label(g.goal)} · {channel(g.entry)}
          </b>
          <small>
            {g.mode === 'random' ? '随机 A/B' : '日常观察'} · {g.window_days} 天 · {trafficNames[g.traffic]} ·{' '}
            {g.audience}
          </small>
          <small>
            {g.definition} · 按{baseNames[g.denominator]}
            {g.unit === 'people' ? '人数' : '次数'} · {factorNames[g.factor]} · {g.method}
          </small>
          <div>
            <span>已结算 / 总数</span>
            <strong>
              {g.settled} / {g.total}
            </strong>
          </div>
          {g.mode === 'observation' && g.observations > 0 && (
            <div>
              <span>单篇中位数 · {g.observations} 篇</span>
              <strong>
                {perThousand(g.median_per_thousand)} / 千{g.unit === 'people' ? '人' : '次'}
              </strong>
            </div>
          )}
          {g.mode === 'random' && (
            <>
              <small>
                每组至少 {g.min_per_arm} 人 · 最低收益 {g.min_gain_pp} 个百分点
                {g.guard && ' · ' + g.guard + ' 最多下降 ' + g.max_loss_pp + ' 个百分点'}
              </small>
              <div>
                <span>可核对预测　{g.decided}</span>
                <span>未决　{g.unresolved}</span>
              </div>
              <small>
                未决中待回填或补全 {g.pending} 条，不可比较 {g.invalid} 条。
              </small>
              <div>
                <span>
                  命中　{g.hits}　未中　{g.misses}
                </span>
                <span>有结论但未预测　{g.abstained}</span>
              </div>
              <div>
                <span>事前弃权率</span>
                <strong>{g.no_pick_rate == null ? '暂无' : (g.no_pick_rate * 100).toFixed(1) + '%'}</strong>
              </div>
              <div>
                <span>历史命中率</span>
                <strong>{g.hit_rate == null ? '暂无' : (g.hit_rate * 100).toFixed(1) + '%'}</strong>
              </div>
            </>
          )}
          <p>{g.advice}</p>
        </div>
      ))}
    </section>
  )
}

function History({ items, current, open }: { items: Item[]; current?: string; open: (item: Item) => void }) {
  const [query, setQuery] = useState('')
  const [filter, setFilter] = useState('all')
  const pending = (x: Item) => !x.outcome || x.outcome.status === 'incomplete'
  const visible = items.filter(x => {
    if (filter === 'pending' && !pending(x)) return false
    if (filter === 'miss' && x.outcome?.status !== 'miss') return false
    const p = x.plan
    return [p.account, p.a.title, p.b?.title, label(p.goal), x.id, x.outcome?.record.post_id].some(s =>
      s?.toLowerCase().includes(query.trim().toLowerCase())
    )
  })
  return (
    <section className="xn-input">
      <h3>图文记录</h3>
      <div className="xo-totals">
        <span>
          <strong>{items.length}</strong>全部
        </span>
        <span>
          <strong>{items.filter(pending).length}</strong>待回填或补全
        </span>
        <span>
          <strong>{items.filter(x => x.outcome?.status === 'miss').length}</strong>预测未中
        </span>
      </div>
      {items.length > 0 ? (
        <div className="xn-fields">
          <input
            aria-label="搜索图文记录"
            value={query}
            onChange={e => setQuery(e.target.value)}
            placeholder="账号、标题或编号"
          />
          <select aria-label="筛选图文记录" value={filter} onChange={e => setFilter(e.target.value)}>
            <option value="all">全部记录</option>
            <option value="pending">待回填或补全</option>
            <option value="miss">预测未中</option>
          </select>
        </div>
      ) : (
        <div className="xo-callout">
          <strong>第一次复盘</strong>
          <p>已有运营报表时，先选日常观察。若准备做随机实验，请在分流前锁定两版。保存后可下载专用模板或手填。</p>
        </div>
      )}
      {items.length > 0 && !visible.length && <p>没有匹配的记录。</p>}
      <div className="xo-history">
        {visible.map(x => (
          <button
            type="button"
            key={x.id}
            aria-current={x.id === current ? 'true' : undefined}
            onClick={() => open(x)}
          >
            <span className="xo-bar">
              <b>
                {x.plan.account} · {label(x.plan.goal)}
              </b>
              <Status item={x} />
            </span>
            <span>{x.plan.a.title}</span>
            <small>
              {x.plan.mode === 'random' ? '随机 A/B' : '日常观察'} · {x.plan.window_days} 天 ·{' '}
              {dateText(x.locked_at)}
            </small>
          </button>
        ))}
      </div>
    </section>
  )
}

export default function XhsOutcomes(props: Props) {
  const [board, setBoard] = useState<Dashboard>({ items: [], groups: [] })
  const [selected, setSelected] = useState<Item>()
  const [retest, setRetest] = useState<Item>()
  const [calibration, setCalibration] = useState(false)
  const [generation, setGeneration] = useState(0)
  const [busy, setBusy] = useState(false)
  const [error, setError] = useState('')
  const [notice, setNotice] = useState('')
  const root = useRef<HTMLDivElement>(null)
  const history = useRef<HTMLDivElement>(null)
  const seq = useRef(0)
  const active = board.items.find(x => x.id === selected?.id) ?? selected
  const jump = () => requestAnimationFrame(() => root.current?.scrollIntoView({ block: 'start' }))
  function show(mode: 'plan' | 'record' | 'retest' | 'summary', item?: Item) {
    setSelected(mode === 'record' ? item : undefined)
    setRetest(mode === 'retest' ? item : undefined)
    setCalibration(mode === 'summary')
    setNotice('')
    setError('')
    jump()
  }

  async function refresh() {
    const id = ++seq.current
    setBusy(true)
    setError('')
    try {
      const dashboard: Dashboard = await request(path + 'dashboard')
      if (seq.current === id) setBoard(dashboard)
    } catch (e) {
      if (seq.current === id) setError('读取记录失败。' + (e instanceof Error ? e.message : '请检查工作台连接。'))
    } finally {
      if (seq.current === id) setBusy(false)
    }
  }
  useEffect(() => {
    void refresh()
    return () => {
      seq.current++
    }
  }, [])

  async function submit(endpoint: 'lock' | 'import' | 'record', payload: object) {
    if (busy) return
    const id = ++seq.current
    setBusy(true)
    setNotice('')
    setError('')
    try {
      const item: Item = await request(
        path + endpoint,
        payload instanceof FormData ? payload : JSON.stringify(payload)
      )
      if (seq.current !== id) return
      setBoard(prev => ({ items: [item, ...prev.items.filter(x => x.id !== item.id)], groups: [] }))
      show('record', item)
      const reused = board.items.some(x => x.id === item.id)
      setNotice(
        endpoint === 'lock'
          ? reused
            ? '已打开相同的计划，未重复建档。'
            : '已保存。请在同一记录回填实际数据。'
          : '已保存回填结果。'
      )
      await refresh()
    } catch (e) {
      if (seq.current === id) {
        setError(e instanceof Error ? e.message : '操作失败，请检查输入和连接。')
        setBusy(false)
        jump()
      }
    }
  }

  return (
    <div className="xo" ref={root}>
      <fieldset disabled={busy}>
        <div className="xn-top">
          <div>
            <h2>图文发布复盘</h2>
            <p>对照事前判断和实际结果，保留原始版本记录。</p>
          </div>
          <div className="r-buttons">
            {(active || calibration || retest) && (
              <button type="button" onClick={() => show('plan')}>
                新建记录
              </button>
            )}
            <button type="button" onClick={() => show('summary')}>
              账号校准
            </button>
            <button
              type="button"
              className="xo-jump"
              onClick={() => history.current?.scrollIntoView({ block: 'start' })}
            >
              查找记录
            </button>
            <button type="button" onClick={() => void refresh()}>
              刷新记录
            </button>
          </div>
        </div>
        {error && (
          <div role="alert" className="xn-error">
            {error}
          </div>
        )}
        {(busy || notice) && (
          <p className="xo-notice" role="status">
            {busy ? '正在更新记录…' : notice}
          </p>
        )}
        <div className="xo-layout">
          <div>
            {calibration ? (
              <Calibration groups={board.groups} />
            ) : active ? (
              <Receipt key={active.id} item={active} submit={submit} retest={() => show('retest', active)} />
            ) : (
              <LockForm
                {...props}
                key={(retest?.id ?? 'new') + generation}
                retest={retest}
                submit={submit}
                reload={() => setGeneration(n => n + 1)}
              />
            )}
          </div>
          <div ref={history}>
            <History items={board.items} open={item => show('record', item)} current={active?.id} />
          </div>
        </div>
      </fieldset>
    </div>
  )
}
