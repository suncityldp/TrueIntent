import { useEffect, useRef, useState } from 'react'
import type { ProviderConfig } from './types'
import { metrics as metricLabels, type Draft, type Metric } from './creatorApi'
import CoverReview from './CoverReview'
import './preflight.css'

type Evidence = {
  unmatched: string[]
  late: string[]
  audiences: { audience: string; signals: string[]; supported: string[]; early: string[] }[]
}
type Metrics = Record<
  string,
  {
    train: number
    test: number
    pick: string | null
    check?: { accuracy: number; ties: number; lower?: number }
  }
>
export type Check = {
  a: Evidence
  b: Evidence
  drafts: { audience: string; title: string }[]
  ranking: null | {
    scope: string[]
    metrics: Metrics
    segments?: Record<string, Metrics>
  }
}

const demoScript =
  '16GB 显存跑 35B 模型，量化怎么选。\n我用两种量化在同一台机器上测试，依次展示显存占用和生成速度。\n编程实测如何复现。\n最后把两版生成的代码放回同一套测试里运行。'
const demoTitles = ['16GB 显存跑 35B 模型，量化怎么选', '35B 模型提速 3 倍？编程实测']
const demoCovers = ['16GB 显存', '提速 3 倍？']

function Cover({
  caption,
  photo,
  vertical,
  version,
}: {
  caption: string
  photo: ImageBitmap | null
  vertical: boolean
  version: string
}) {
  const ref = useRef<HTMLCanvasElement>(null)
  const [size, setSize] = useState(0)
  useEffect(() => {
    const canvas = ref.current!,
      ctx = canvas.getContext('2d')!
    const w = (canvas.width = vertical ? 1080 : 1600),
      h = (canvas.height = vertical ? 1440 : 900)
    if (photo) {
      const scale = Math.max(w / photo.width, h / photo.height)
      ctx.drawImage(
        photo,
        (w - photo.width * scale) / 2,
        (h - photo.height * scale) / 2,
        photo.width * scale,
        photo.height * scale,
      )
    } else {
      const g = ctx.createLinearGradient(0, 0, w, h)
      g.addColorStop(0, '#10152d')
      g.addColorStop(0.54, '#383084')
      g.addColorStop(1, '#0c787a')
      ctx.fillStyle = g
      ctx.fillRect(0, 0, w, h)
      ctx.strokeStyle = '#9bceff44'
      ctx.lineWidth = 4
      for (let i = 0; i < 22; i++) {
        ctx.beginPath()
        ctx.ellipse(w * 0.78, h * 0.32, w * (0.17 + i * 0.016), h * 0.29, -0.62 + i * 0.026, 0, 2 * Math.PI)
        ctx.stroke()
      }
    }
    if (!caption.trim()) {
      setSize(0)
      return
    }
    const lines = caption.trim().split('\n')
    let font = Math.min(w * 0.14, h * 0.24, (h * 0.7) / (lines.length * 1.24))
    ctx.font = '900 ' + font + 'px "Microsoft YaHei",sans-serif'
    font = Math.min(font, (font * w * 0.8) / Math.max(...lines.map((line) => ctx.measureText(line).width)))
    setSize(Math.floor((font * 240) / w))
    ctx.font = '900 ' + font + 'px "Microsoft YaHei",sans-serif'
    ctx.textAlign = 'center'
    ctx.textBaseline = 'middle'
    const height = font * (lines.length * 1.24 + 0.55)
    ctx.fillStyle = 'rgba(6,10,29,.76)'
    ctx.fillRect(0, (h - height) / 2, w, height)
    lines.forEach((line, i) => {
      ctx.fillStyle = i === lines.length - 1 ? '#9effde' : 'white'
      ctx.fillText(line, w / 2, h / 2 + (i - (lines.length - 1) / 2) * font * 1.24)
    })
  }, [caption, photo, vertical])
  return (
    <>
      <canvas ref={ref} aria-label={'封面 ' + version} />
      <div className="r-flex">
        <small>
          {size === 0
            ? '原图预览'
            : size < 14
              ? '缩略图文字偏小，建议删字或换行'
              : '240px 宽预览 · 字号约 ' + size + 'px'}
        </small>
        <button
          type="button"
          onClick={() => {
            const a = document.createElement('a')
            a.href = ref.current!.toDataURL()
            a.download = 'TrueIntent-' + version + (vertical ? '-3x4' : '-16x9') + '.png'
            a.click()
          }}
        >
          下载 PNG
        </button>
      </div>
    </>
  )
}

export default function Preflight({
  provider,
  prepare,
}: {
  provider: ProviderConfig
  prepare: (draft: Draft) => void
}) {
  const fromSidebar = location.hash === '#creator/draft'
  const [titles, setTitles] = useState(fromSidebar ? ['', ''] : demoTitles)
  const [covers, setCovers] = useState(fromSidebar ? ['', ''] : demoCovers)
  const [script, setScript] = useState(fromSidebar ? '' : demoScript)
  useEffect(() => {
    if (!fromSidebar) return
    function receive(event: Event) {
      const { a, b, script, cover_a, cover_b } = (event as CustomEvent).detail
      setTitles([a, b])
      setCovers([cover_a, cover_b])
      setScript(script)
      event.preventDefault()
    }
    document.addEventListener('trueintent-draft', receive, { once: true })
    document.dispatchEvent(new Event('trueintent-ready'))
    return () => document.removeEventListener('trueintent-draft', receive)
  }, [fromSidebar])
  const [photo, setPhoto] = useState<ImageBitmap | null>(null)
  const [revision, setRevision] = useState(0)
  const [vertical, setVertical] = useState(false)
  const [result, setResult] = useState<Check>()
  const [error, setError] = useState('')
  const [busy, setBusy] = useState(false)
  const form = useRef<HTMLFormElement>(null)
  const sample = titles === demoTitles && covers === demoCovers && script === demoScript && !photo
  useEffect(() => () => photo?.close(), [photo])
  function reset(demo: boolean) {
    setResult(undefined)
    setError('')
    setPhoto(null)
    setRevision((r) => r + 1)
    form.current!.reset()
    setTitles(demo ? demoTitles : ['', ''])
    setCovers(demo ? demoCovers : ['', ''])
    setScript(demo ? demoScript : '')
  }
  async function upload(file?: File) {
    setPhoto(null)
    setError('')
    if (!file) return
    setBusy(true)
    try {
      setPhoto(await createImageBitmap(file))
    } catch {
      setError('无法读取这张图片，请换用 PNG 或 JPEG')
    } finally {
      setBusy(false)
    }
  }
  async function run() {
    setBusy(true)
    setError('')
    setResult(undefined)
    const data = new FormData(form.current!)
    if (!(data.get('history') as File).size) data.delete('history')
    try {
      const r = await fetch('/api/review/creator/preflight', { method: 'POST', body: data })
      const d = await r.json()
      if (!r.ok) throw new Error(typeof d.detail === 'string' ? d.detail : '请核对输入字段')
      setResult(d)
    } catch (e) {
      setError((e as Error).message)
    } finally {
      setBusy(false)
    }
  }
  return (
    <form
      ref={form}
      className="pf r-panel"
      onChange={(e) => {
        if (e.target instanceof HTMLInputElement && !e.target.name) return
        setResult(undefined)
        setError('')
      }}
      onSubmit={(e) => {
        e.preventDefault()
        void run()
      }}
    >
      <fieldset disabled={busy}>
        <div className="r-flex">
          <h2>发布前评估 {sample && <small className="demo">模拟示例</small>}</h2>
          <div className="r-buttons">
            <button type="button" onClick={() => reset(!sample)}>
              {sample ? '清空示例' : '恢复示例'}
            </button>
            <button type="button" aria-pressed={vertical} onClick={() => setVertical(!vertical)}>
              {vertical ? '3:4 → 16:9' : '16:9 → 3:4'}
            </button>
          </div>
        </div>
        <p>
          同一份脚本，两版包装。先核对承诺，再选择要实测的标题。常规检查只向当前站点提交脚本、文案和所选历史
          CSV。
        </p>
        <div className="pf-source">
          <label>
            视频脚本 · 第一段放实际开头
            <textarea
              required
              rows={5}
              maxLength={30000}
              name="script"
              value={script}
              onChange={(e) => setScript(e.target.value)}
            />
          </label>
          <div>
            <label>
              共用封面底图 · 可选
              <input
                type="file"
                accept="image/jpeg,image/png,image/webp"
                onChange={(e) => void upload(e.target.files?.[0])}
              />
            </label>
            <label>
              同账号成熟历史 · 可选{' '}
              <a href="/preflight.csv" download>
                下载 CSV 表头
              </a>
              <a href="/audience-history.csv" download>
                下载分受众留存表头
              </a>
              <small>分组历史适用于超过 10 秒的视频，每行记录一个作品在一个受众组的表现。</small>
              <input name="history" type="file" accept=".csv" />
            </label>
          </div>
        </div>
        <div className="r-buttons">
          <button
            type="button"
            disabled={covers[0] === covers[1] || !covers[0].trim()}
            onClick={() => {
              setCovers([covers[0], covers[0]])
              setResult(undefined)
            }}
          >
            B 沿用 A 封面 · 测标题
          </button>
          <button
            type="button"
            disabled={titles[0] === titles[1] || !titles[0].trim()}
            onClick={() => {
              setTitles([titles[0], titles[0]])
              setResult(undefined)
            }}
          >
            B 沿用 A 标题 · 测封面
          </button>
        </div>
        <div className="pf-options">
          {(['a', 'b'] as const).map((v, i) => (
            <div key={v}>
              <label>
                {v.toUpperCase()} · 标题
                <input
                  required
                  name={v}
                  maxLength={180}
                  value={titles[i]}
                  onChange={(e) => setTitles(titles.map((t, j) => (i === j ? e.target.value : t)))}
                />
              </label>
              <label>
                封面大字 · 可换行
                <textarea
                  name={'cover_' + v}
                  rows={2}
                  maxLength={100}
                  value={covers[i]}
                  onChange={(e) => setCovers(covers.map((t, j) => (i === j ? e.target.value : t)))}
                />
              </label>
              <Cover version={v.toUpperCase()} photo={photo} caption={covers[i]} vertical={vertical} />
            </div>
          ))}
        </div>
        <div className="r-buttons">
          <button className="r-primary">检查两版并生成改稿</button>
          <small>{busy ? '处理中…' : '不调用模型。无历史时只做文案核对。'}</small>
        </div>
        {error && (
          <div role="alert" className="error">
            {error}
          </div>
        )}
        {result && (
          <section aria-live="polite">
            <h2>标题倾向 · 历史回测</h2>
            {!result.ranking ? (
              <p>尚未导入账号历史，暂不选版。受众线索仅用于检查内容匹配。</p>
            ) : (
              <>
                <p>
                  {result.ranking.scope.join(' · ')} ·
                  各项均以曝光人数为分母，仅使用历史标题词组。验证命中率按预测平分计半分，95% 下限排除平分。
                </p>
                {Object.entries(result.ranking.segments ?? { 全部受众: result.ranking.metrics }).map(
                  ([group, metrics]) => (
                    <article key={group}>
                      <h3>{group}</h3>
                      {Object.entries(metrics).map(([k, v]) => (
                        <p key={k}>
                          <b>
                            {k} · {v.pick ? '优先测试 ' + v.pick : '暂不选版'}
                          </b>
                          　训练 {v.train} 对，验证 {v.test} 对。
                          {v.check
                            ? '验证命中率 ' +
                              (v.check.accuracy * 100).toFixed(1) +
                              '%（平分 ' +
                              v.check.ties +
                              ' 对）' +
                              (v.check.lower === undefined
                                ? ''
                                : ' · 95% 下限 ' + (100 * v.check.lower).toFixed(1) + '%')
                            : v.train < 20 || v.test < 10
                              ? '至少需要 20 对训练、10 对验证。'
                              : '标题缺少可用的历史词组。'}{' '}
                          <button
                            type="button"
                            onClick={() =>
                              prepare({
                                factor: 'title',
                                metric: (Object.keys(metricLabels) as Metric[]).find(
                                  (m) => metricLabels[m] === k,
                                )!,
                                a: titles[0],
                                b: titles[1],
                                pick: v.pick,
                                scope: result.ranking!.scope,
                                audience: group,
                                method: '历史标题词组',
                              })
                            }
                          >
                            带入复盘
                          </button>
                        </p>
                      ))}
                    </article>
                  ),
                )}
              </>
            )}
            <div className="pf-options">
              {(['a', 'b'] as const).map((v) => {
                const r = result[v]
                return (
                  <div key={v}>
                    <h3>{v.toUpperCase()} · 承诺与受众</h3>
                    <p className="cr-tip">
                      {r.unmatched.length
                        ? '脚本未找到 ' + r.unmatched.join('、') + '，核实或删除。'
                        : '未发现缺失的数字。请另核对单位、条件和语义。'}
                      {r.late.length > 0 && '前 120 字未出现 ' + r.late.join('、') + '。'}
                    </p>
                    {r.audiences.map((x) => (
                      <article key={x.audience}>
                        <b>{x.audience}</b>
                        <p>
                          {x.signals.length ? '标题或封面提到 ' + x.signals.join('、') : '未找到明确线索'}
                        </p>
                        {x.signals.length > 0 && (
                          <small>
                            开头出现 {x.early.join('、') || '无'} · 全文出现 {x.supported.join('、') || '无'}
                          </small>
                        )}
                      </article>
                    ))}
                  </div>
                )
              })}
            </div>
            <h2>从脚本提取备选标题</h2>
            <p>一次只替换 B 版的一项，再对照检查。封面沿用原句，请核对缩小后是否清晰。</p>
            {result.drafts.map((d) => (
              <article className="r-flex" key={d.title}>
                <strong>
                  {d.audience} · {d.title}
                </strong>
                <button
                  type="button"
                  onClick={() => {
                    setTitles([titles[0], d.title])
                    setResult(undefined)
                    form.current?.querySelector<HTMLInputElement>('input[name=b]')?.focus()
                  }}
                >
                  改 B 标题
                </button>
                <button
                  type="button"
                  onClick={() => {
                    setCovers([covers[0], d.title])
                    setResult(undefined)
                    form.current?.querySelector<HTMLTextAreaElement>('textarea[name=cover_b]')?.focus()
                  }}
                >
                  改 B 封面
                </button>
              </article>
            ))}
            {!result.drafts.length && (
              <small>未找到带受众线索的短句，请补充脚本中的实测条件或使用场景。</small>
            )}
          </section>
        )}
        <CoverReview
          key={JSON.stringify([revision, provider.enable_vision, provider.base_url, provider.chat_model])}
          provider={provider}
          prepare={prepare}
          ranking={result?.ranking}
          setBusy={setBusy}
          titles={titles}
          covers={covers}
          script={script}
          vertical={vertical}
          photo={photo}
        />
      </fieldset>
    </form>
  )
}
