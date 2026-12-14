import { useEffect, useRef, useState } from 'react'
import type { Draft } from './creatorApi'
import type { ProviderConfig } from './types'

type Frame = { seconds: number; image: string }
type Card = { text: string; subject: string; hierarchy: string }
type Review = {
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

async function sample(file: File) {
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
    if (!Number.isFinite(video.duration) || video.duration <= 10 || !video.videoWidth)
      throw new Error('请使用时长超过 10 秒的视频。')
    const frames: Frame[] = []
    for (const seconds of [1, 4.8, Math.round(video.duration * 50) / 100]) {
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
  prepare,
  setBusy,
  titles,
  covers,
  photo,
  script,
  vertical,
}: {
  provider: ProviderConfig
  prepare: (draft: Draft) => void
  setBusy: (v: boolean) => void
  titles: string[]
  covers: string[]
  photo: ImageBitmap | null
  script: string
  vertical: boolean
}) {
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
  async function select(input: HTMLInputElement) {
    setFrames([])
    setResult(undefined)
    setError('')
    const clip = input.files?.[0]
    if (!clip) return
    setBusy(true)
    setProgress('正在本机提取画面…')
    try {
      setFrames(await sample(clip))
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
      const options = Array.from(form.querySelectorAll('canvas'), (canvas, i) => ({
        title: titles[i],
        caption: covers[i],
        image: thumbnail(canvas, 768),
      }))
      const r = await fetch('/api/review/creator/vision', {
        method: 'POST',
        headers: { 'Content-Type': 'application/json' },
        signal: request.signal,
        body: JSON.stringify({
          options,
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
  return (
    <section className="pf-vision">
      <h2>
        封面盲评与脚本核对 <small>可选 · 3 次模型调用</small>
      </h2>
      {!ready ? (
        <p>在模型设置中选择支持图片的聊天模型并开启读图，再来检查缩略图、脚本和视频画面。</p>
      ) : (
        <>
          <p>
            点击盲评后，两张缩略图、两版文案、脚本和下方选定的画面将通过当前服务发往 <b>{chat_model}</b>（
            {base_url}）。不发送历史 CSV 和视频文件。
          </p>
          <div className="r-flex">
            <label>
              本机抽帧 · 可选，视频需超过 10 秒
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
                    {['开场', '前 5 秒', '中段'][i]} · {f.seconds} 秒
                  </figcaption>
                </figure>
              ))}
            </div>
          )}
          <div className="r-buttons">
            <button type="button" onClick={(e) => void run(e.currentTarget.form!)}>
              发送并盲评两版
            </button>
            <small role="status">{progress || '先交换左右顺序看图，再单独检查脚本证据。'}</small>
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
                {result.visual_pick ? '两轮看图都选 ' + result.visual_pick : '看图未分胜负'}
              </h3>
              {result.reason && <p>{result.reason}</p>}
              <div className="r-buttons">
                <button
                  type="button"
                  onClick={() =>
                    prepare({
                      factor: 'cover',
                      metric: 'clicks',
                      method: '封面盲评 · ' + chat_model,
                      a: covers[0],
                      b: covers[1],
                      pick: result.pick,
                    })
                  }
                >
                  带入复盘 · 固定标题测封面
                </button>
              </div>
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
