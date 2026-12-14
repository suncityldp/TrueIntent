import { useEffect, useRef, useState } from 'react'
import type { Check } from './Preflight'
import type { Draft } from './creatorApi'
import type { ProviderConfig } from './types'

type Frame = { seconds: number; image: string }
type Card = { text: string; subject: string; hierarchy: string }
type Review = {
  joint?: {
    factor: 'title' | 'cover' | null
    covers: (string | null)[]
    titles: (string | null)[]
    votes: { pick: string | null; reason: string }[]
  }
  timeline?: { seconds: number; observation: string; risk: string; edit: string }[]
  pick: string | null
  visual_pick: string | null
  reason: string
  votes: { pick: string | null; cards: Card[]; reason: string }[]
  checks: {
    status: 'supported' | 'conflict' | 'unknown'
    quote: string
    reason: string
    edit: string
    readback: boolean | null
  }[]
  frames: { seconds: number; note: string }[]
}

function thumbnail(src: HTMLVideoElement | HTMLCanvasElement, edge: number) {
  const [w, h] = src instanceof HTMLVideoElement ? [src.videoWidth, src.videoHeight] : [src.width, src.height]
  const scale = Math.min(1, edge / Math.max(w, h))
  const canvas = document.createElement('canvas')
  canvas.width = Math.max(1, Math.round(w * scale))
  canvas.height = Math.max(1, Math.round(h * scale))
  canvas.getContext('2d')!.drawImage(src, 0, 0, canvas.width, canvas.height)
  return canvas.toDataURL('image/jpeg', 0.9)
}

async function sample(file: File, joint: boolean) {
  const url = URL.createObjectURL(file)
  const video = document.createElement('video')
  video.muted = true
  const wait = (event: 'loadedmetadata' | 'seeked') =>
    new Promise<void>((resolve, reject) => {
      const fail = () => {
        cleanup()
        reject(new Error('无法读取视频，请换用浏览器可播放的 MP4 或 WebM。'))
      }
      const done = () => {
        cleanup()
        resolve()
      }
      const timer = setTimeout(fail, 15000)
      function cleanup() {
        clearTimeout(timer)
        video.removeEventListener('error', fail)
        video.removeEventListener(event, done)
      }
      video.addEventListener(event, done)
      video.addEventListener('error', fail)
    })
  try {
    const ready = wait('loadedmetadata')
    video.src = url
    await ready
    if (!Number.isFinite(video.duration) || video.duration <= 0 || !video.videoWidth)
      throw new Error('无法读取视频时长或画面。')
    if (!joint && video.duration <= 10) throw new Error('请使用时长超过 10 秒的视频。')
    const frames: Frame[] = []
    const times = joint
      ? Array.from(
          { length: Math.min(6, Math.ceil(video.duration / 5)) },
          (_, i) => Math.floor((i * 5 + Math.min((i + 1) * 5, video.duration)) * 500) / 1000,
        )
      : [1, 4.8, Math.round(video.duration * 50) / 100]
    for (const seconds of times) {
      const seek = wait('seeked')
      video.currentTime = seconds
      await seek
      frames.push({ seconds, image: thumbnail(video, 512) })
    }
    return frames
  } finally {
    video.removeAttribute('src')
    video.load()
    URL.revokeObjectURL(url)
  }
}

export default function CoverReview({
  provider,
  ranking,
  prepare,
  setBusy,
  titles,
  covers,
  photo,
  script,
  vertical,
}: {
  provider: ProviderConfig
  ranking?: Check['ranking']
  prepare: (draft: Draft) => void
  setBusy: (v: boolean) => void
  titles: string[]
  covers: string[]
  photo: ImageBitmap | null
  script: string
  vertical: boolean
}) {
  const [joint, setJoint] = useState(false)
  const [frames, setFrames] = useState<Frame[]>([])
  const [result, setResult] = useState<Review>()
  const [error, setError] = useState('')
  const [progress, setProgress] = useState('')
  const file = useRef<HTMLInputElement>(null)
  const active = useRef<AbortController | null>(null)
  useEffect(() => {
    setResult(undefined)
    setError('')
    return () => active.current?.abort()
  }, [provider, titles, covers, photo, script, vertical])
  async function select(input: HTMLInputElement, mode = joint) {
    setFrames([])
    setResult(undefined)
    setError('')
    const clip = input.files?.[0]
    if (!clip) return
    setBusy(true)
    setProgress('正在本机提取画面…')
    try {
      setFrames(await sample(clip, mode))
    } catch (e) {
      input.value = ''
      setError((e as Error).message)
    } finally {
      setBusy(false)
      setProgress('')
    }
  }
  const { base_url, chat_model, api_key, enable_vision, temperature, request_timeout_seconds, call_budget } =
    provider
  const ready = enable_vision && chat_model.trim() && base_url.trim()
  async function run(form: HTMLFormElement) {
    if (!form.reportValidity()) return
    setResult(undefined)
    setError('')
    setProgress('正在交换顺序看图并核对脚本…')
    setBusy(true)
    const request = new AbortController()
    active.current = request
    try {
      const canvases = form.querySelectorAll('canvas')
      // Both versions use the same background, crop and layout. Encode a shared cover once.
      const first = thumbnail(canvases[0], 768)
      const options = titles.map((title, i) => ({
        title,
        caption: covers[i],
        image: i === 0 || covers[0].trim() === covers[1].trim() ? first : thumbnail(canvases[i], 768),
      }))
      const r = await fetch('/api/review/creator/vision', {
        method: 'POST',
        headers: { 'Content-Type': 'application/json' },
        signal: request.signal,
        body: JSON.stringify({
          options,
          joint,
          frames,
          script,
          provider: {
            base_url,
            chat_model,
            api_key,
            enable_vision,
            temperature,
            request_timeout_seconds,
            call_budget,
          },
        }),
      })
      const d = await r.json()
      if (!r.ok) throw new Error(typeof d.detail === 'string' ? d.detail : '请核对标题、脚本和模型设置。')
      if (!request.signal.aborted) setResult(d)
    } catch (e) {
      if (!request.signal.aborted) setError((e as Error).message)
    } finally {
      setBusy(false)
      setProgress('')
      active.current = null
    }
  }
  const cross = result?.joint
  const groups = ranking?.segments ?? (ranking ? { 全部受众: ranking.metrics } : {})
  function transfer(group?: string) {
    if (!result) return
    const factor = cross?.factor ?? 'cover'
    const versions = factor === 'cover' ? covers : titles
    const comparator =
      cross && factor === 'cover'
        ? { method: '单看封面', pick: result.visual_pick }
        : group
          ? { method: '历史标题词组', pick: groups[group]['点击'].pick }
          : undefined
    prepare({
      factor,
      metric: 'clicks',
      method: (cross ? '图文联合 · ' : '封面盲评 · ') + chat_model,
      a: versions[0],
      b: versions[1],
      pick: result.pick,
      comparator,
      scope: group ? ranking?.scope : undefined,
      audience: group,
    })
  }
  return (
    <section className="pf-vision">
      <h2>
        封面盲评与脚本核对 <small>可选 · {joint ? 5 : 3} 次模型调用</small>
      </h2>
      {!ready ? (
        <p>在模型设置中选择支持图片的聊天模型并开启读图，再来检查缩略图、脚本和视频画面。</p>
      ) : (
        <>
          <div className="r-buttons">
            {[false, true].map((mode) => (
              <button
                key={String(mode)}
                type="button"
                aria-pressed={joint === mode}
                className={joint === mode ? 'r-primary' : ''}
                onClick={() => {
                  if (mode !== joint) {
                    setJoint(mode)
                    void select(file.current!, mode)
                  }
                }}
              >
                {mode ? '图文联合 · 前 30 秒' : '封面盲评'}
              </button>
            ))}
          </div>
          {joint && (
            <p>固定标题比较两张封面，再固定封面比较两个标题。视频前 30 秒每 5 秒取一帧，按实际片长截取。</p>
          )}
          <p>
            点击评估后，两张缩略图、两版文案、脚本和下方选定的画面将通过当前服务发往 <b>{chat_model}</b>（
            {base_url}）。不发送历史 CSV 和视频文件。
          </p>
          <div className="r-flex">
            <label>
              本机抽帧 · 可选{!joint && '，视频需超过 10 秒'}
              <input type="file" accept="video/*" ref={file} onChange={(e) => void select(e.currentTarget)} />
            </label>
            {frames.length > 0 && (
              <button
                type="button"
                onClick={() => {
                  file.current!.value = ''
                  void select(file.current!)
                }}
              >
                移除画面
              </button>
            )}
          </div>
          {frames.length > 0 && (
            <div className="pf-frames">
              {frames.map((f, i) => (
                <figure key={f.seconds}>
                  <img src={f.image} alt={'视频画面 ' + f.seconds + ' 秒'} />
                  <figcaption>
                    {joint ? '第 ' + (i + 1) + ' 段' : ['开场', '前 5 秒', '中段'][i]} · {f.seconds} 秒
                  </figcaption>
                </figure>
              ))}
            </div>
          )}
          <div className="r-buttons">
            <button type="button" onClick={(e) => void run(e.currentTarget.form!)}>
              {joint ? '发送并联合评估' : '发送并盲评两版'}
            </button>
            <small role="status">{progress || '先交换顺序看图，再检查脚本证据。'}</small>
          </div>
          {error && (
            <div className="error" role="alert">
              {error}
            </div>
          )}
          {result && (
            <div aria-live="polite" className="pf-verdict">
              <h3>
                {result.pick ? '建议优先实测 ' + result.pick : '暂不推荐'} ·{' '}
                {cross?.factor === 'title'
                  ? '两版共用封面'
                  : result.visual_pick
                    ? '两轮看图都选 ' + result.visual_pick
                    : '看图未分胜负'}
              </h3>
              {result.reason && <p>{result.reason}</p>}
              {cross && (
                <>
                  {!cross.factor && (
                    <div className="pf-cross">
                      {(['covers', 'titles'] as const).map((key) => (
                        <div key={key}>
                          {cross[key].map((v, i) => (
                            <p key={i}>
                              固定{key === 'covers' ? '标题' : '封面'} {'AB'[i]} →{' '}
                              {v ? (key === 'covers' ? '封面 ' : '标题 ') + v : '未稳定选出'}
                            </p>
                          ))}
                          {cross[key][0] && cross[key][1] && cross[key][0] !== cross[key][1] && (
                            <b>搭配变化后，模型偏好反转</b>
                          )}
                        </div>
                      ))}
                    </div>
                  )}
                  {cross.votes.map((v, i) => (
                    <p key={i}>
                      联合第 {i + 1} 轮 · {v.pick ?? '持平'}　{v.reason}
                    </p>
                  ))}
                  {!cross.factor && (
                    <p className="cr-tip">要锁定单变量实验，请只改变标题或封面，重新评估。</p>
                  )}
                </>
              )}
              <div className="r-buttons">
                {cross?.factor === 'title' && ranking
                  ? Object.keys(groups).map((group) => (
                      <button type="button" key={group} onClick={() => transfer(group)}>
                        同场复盘 · {group} · 历史选 {groups[group]['点击'].pick ?? '无'}
                      </button>
                    ))
                  : (!cross || cross.factor) && (
                      <button type="button" onClick={() => transfer()}>
                        {cross?.factor === 'cover'
                          ? '同场复盘 · 对比单看封面'
                          : cross
                            ? '带入复盘 · 固定封面测标题'
                            : '带入复盘 · 固定标题测封面'}
                      </button>
                    )}
              </div>
              {cross?.factor === 'title' && !ranking && (
                <small>导入同账号历史后点击常规检查，可同时锁定历史标题模型的判断。</small>
              )}
              {!!result.timeline?.length && (
                <>
                  <h3>前 30 秒 · 逐段检查</h3>
                  {result.timeline.map((t, i) => (
                    <article key={t.seconds} className="pf-segment">
                      <img src={frames[i].image} alt={t.seconds + ' 秒'} />
                      <div>
                        <b>
                          第 {i + 1} 段 · {t.seconds} 秒
                        </b>
                        <p>{t.observation}</p>
                        <p>流失假设　{t.risk}</p>
                        <p>建议试剪　{t.edit}</p>
                      </div>
                    </article>
                  ))}
                </>
              )}
              <div className="pf-options">
                {result.checks.map((c, i) => (
                  <div key={i}>
                    <h3>
                      {'AB'[i]} ·{' '}
                      {{ supported: '脚本有依据', conflict: '与脚本冲突', unknown: '待核实' }[c.status]}
                    </h3>
                    <p>
                      {c.readback === null ? '未填大字' : c.readback ? '两轮大字均读对' : '大字回读不一致'}
                    </p>
                    {c.quote && <blockquote>{c.quote}</blockquote>}
                    <p>{c.reason}</p>
                    <b>改稿建议</b>
                    <p>{c.edit}</p>
                    {result.votes.map((v, j) => (
                      <article key={j}>
                        <b>
                          第 {j + 1} 轮 · {v.cards[i].text || '未读出大字'}
                        </b>
                        <p>
                          {v.cards[i].subject} · {v.cards[i].hierarchy}
                        </p>
                      </article>
                    ))}
                  </div>
                ))}
              </div>
              {result.votes.map((v, i) => (
                <p key={i}>
                  {i ? '先 B 后 A' : '先 A 后 B'} · {v.pick ? '选 ' + v.pick : '持平'}　{v.reason}
                </p>
              ))}
              {result.frames.length > 0 && <h3>画面观察 · 待实测的流失原因</h3>}
              {result.frames.map((f) => (
                <p key={f.seconds}>
                  <b>{f.seconds} 秒</b>　{f.note}
                </p>
              ))}
            </div>
          )}
        </>
      )}
    </section>
  )
}
