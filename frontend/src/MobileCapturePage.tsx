import { useEffect, useState } from 'react'
import { api, type MobileCaptureSession } from './types'

export async function extractVideoFramesInBrowser(
  file: File,
  options?: { maxFrames?: number; maxWidth?: number; onProgress?: (text: string) => void },
): Promise<{ files: File[]; timestamps: number[] }> {
  const maxFrames = options?.maxFrames ?? 18
  const maxWidth = options?.maxWidth ?? 720
  const objectUrl = URL.createObjectURL(file)
  const video = document.createElement('video')
  video.muted = true
  video.playsInline = true
  video.preload = 'auto'

  try {
    await new Promise<void>((resolve, reject) => {
      const timer = window.setTimeout(() => reject(new Error('视频加载超时')), 12000)
      video.onloadedmetadata = () => {
        window.clearTimeout(timer)
        resolve()
      }
      video.onerror = () => {
        window.clearTimeout(timer)
        reject(new Error('当前浏览器无法解码该视频格式'))
      }
      video.src = objectUrl
    })

    if (!Number.isFinite(video.duration) || video.duration <= 0) throw new Error("无法获取视频时长")
    const duration = video.duration
    const count = Math.max(2, Math.min(maxFrames, Math.ceil(duration)))
    const canvas = document.createElement('canvas')
    const scale = video.videoWidth > maxWidth ? maxWidth / video.videoWidth : 1
    canvas.width = Math.max(64, Math.round((video.videoWidth || 360) * scale))
    canvas.height = Math.max(64, Math.round((video.videoHeight || 640) * scale))
    const ctx = canvas.getContext('2d')
    if (!ctx) throw new Error('浏览器画布初始化失败')

    const files: File[] = []
    const timestamps: number[] = []
    for (let i = 0; i < count; i++) {
      const ts = count === 1 ? 0 : Math.min(Math.max(0, duration - 0.05), count >= duration ? i : (i * duration) / (count - 1))
      options?.onProgress?.(`正在本地提取关键帧 ${i + 1}/${count}...`)
      await new Promise<void>((resolve, reject) => {
        const timer = window.setTimeout(() => reject(new Error('视频跳帧超时')), 5000)
        video.onseeked = () => {
          window.clearTimeout(timer)
          resolve()
        }
        video.currentTime = ts
      })
      ctx.drawImage(video, 0, 0, canvas.width, canvas.height)
      const blob = await new Promise<Blob>((resolve, reject) => {
        canvas.toBlob(
          b => (b ? resolve(b) : reject(new Error('视频帧编码失败'))),
          'image/jpeg',
          0.96,
        )
      })
      files.push(new File([blob], `frame_${String(i + 1).padStart(3, '0')}.jpg`, { type: 'image/jpeg' }))
      timestamps.push(Number(ts.toFixed(2)))
    }
    return { files, timestamps }
  } finally {
    URL.revokeObjectURL(objectUrl)
  }
}

export default function MobileCapturePage() {
  const params = new URLSearchParams(window.location.hash.slice(1) || window.location.search)
  const sessionId = (params.get('s') || '').trim()
  const token = (params.get('t') || '').trim()

  const [session, setSession] = useState<MobileCaptureSession | null>(null)
  const [busy, setBusy] = useState(false)
  const [statusText, setStatusText] = useState('')
  const [error, setError] = useState('')
  const [replaceMode, setReplaceMode] = useState(false)

  useEffect(() => {
    if (!sessionId || !token) {
      setError('缺少会话编号或访问口令，请回到电脑端 TrueIntent 重新扫描二维码。')
      return
    }
    api<MobileCaptureSession>(`/api/mobile-capture/sessions/${encodeURIComponent(sessionId)}`, { headers: { "X-Capture-Token": token } })
      .then(setSession)
      .catch(cause => setError(String(cause)))
  }, [sessionId, token])

  async function uploadLongScreenshot(file: File | undefined) {
    if (!file) return
    setBusy(true)
    setError('')
    setStatusText('正在上传滚动长截图并自动按屏切分...')
    try {
      const form = new FormData()
      form.append('mode', 'long_screenshot')
      form.append('token', token)
      form.append('replace', String(replaceMode))
      form.append('files', file)
      const updated = await api<MobileCaptureSession>(`/api/mobile-capture/sessions/${encodeURIComponent(sessionId)}/upload`, {
        method: 'POST',
        body: form,
      })
      setSession(updated)
      setStatusText(`已自动切片并同步到电脑端，当前共 ${updated.items.length} 步。`)
    } catch (cause) {
      setError(String(cause))
      setStatusText('')
    } finally {
      setBusy(false)
    }
  }

  async function uploadScreenshots(fileList: FileList | null) {
    if (!fileList || fileList.length === 0) return
    setBusy(true)
    setError('')
    setStatusText(`正在上传 ${fileList.length} 张手机截图并去重排序...`)
    try {
      const form = new FormData()
      form.append('mode', 'screenshots')
      form.append('token', token)
      form.append('replace', String(replaceMode))
      Array.from(fileList).forEach(f => form.append('files', f))
      const updated = await api<MobileCaptureSession>(`/api/mobile-capture/sessions/${encodeURIComponent(sessionId)}/upload`, {
        method: 'POST',
        body: form,
      })
      setSession(updated)
      setStatusText(`已同步到电脑端，当前共 ${updated.items.length} 步。`)
    } catch (cause) {
      setError(String(cause))
      setStatusText('')
    } finally {
      setBusy(false)
    }
  }

  async function uploadVideo(file: File | undefined) {
    if (!file) return
    setBusy(true)
    setError('')
    try {
      let form = new FormData()
      form.append('token', token)
      form.append('replace', String(replaceMode))
      try {
        const { files, timestamps } = await extractVideoFramesInBrowser(file, {
          maxFrames: 90,
          maxWidth: 1080,
          onProgress: setStatusText,
        })
        setStatusText(`已提取 ${files.length} 帧，正在上传并智能去除静止重复帧...`)
        form.append('mode', 'screenshots')
        form.append('timestamps_json', JSON.stringify(timestamps))
        files.forEach(f => form.append('files', f))
      } catch {
        setStatusText('浏览器端抽帧受限，正在直接传回电脑端尝试拆帧...')
        form = new FormData()
        form.append('mode', 'video')
        form.append('token', token)
        form.append('replace', String(replaceMode))
        form.append('files', file)
      }
      const updated = await api<MobileCaptureSession>(`/api/mobile-capture/sessions/${encodeURIComponent(sessionId)}/upload`, {
        method: 'POST',
        body: form,
      })
      setSession(updated)
      setStatusText(`录屏已自动拆解关键步骤并同步到电脑端，当前共 ${updated.items.length} 步。`)
    } catch (cause) {
      setError(String(cause))
      setStatusText('')
    } finally {
      setBusy(false)
    }
  }

  return (
    <div className="mobile-capture-shell">
      <div className="mobile-capture-card">
        <div className="brand-badge">TrueIntent · 手机扫码快传</div>
        <h1>上传 App 购物流录屏或截图</h1>
        {session && (
          <p className="muted-inline">
            目标链路：{session.journey_name}（平台：{session.app_platform}）· 上传后将自动同步回电脑端工作台。
          </p>
        )}

        {error && <div className="error" role="alert">{error}</div>}
        {statusText && <div className="notice">{statusText}</div>}

        {session && (
          <>
            <label className="check-inline">
              <input type="checkbox" checked={replaceMode} onChange={e => setReplaceMode(e.target.checked)} />
              <span>上传前清空已有步骤（默认追加在后方）</span>
            </label>

            <div className="mobile-upload-actions">
              <label className="mobile-upload-btn primary">
                <strong>1. 上传 App 操作录屏（推荐 · 自动抽关键帧）</strong>
                <span>选择 15–60 秒下单链路录屏，自动剔除重复静止帧</span>
                <input
                  type="file"
                  accept="video/*"
                  disabled={busy}
                  hidden
                  onChange={e => {
                    void uploadVideo(e.target.files?.[0])
                    e.target.value = ''
                  }}
                />
              </label>

              <label className="mobile-upload-btn">
                <strong>2. 上传多张关键截图（按点选顺序）</strong>
                <span>例如依次选首屏、领券弹窗、选SKU、结算页截图</span>
                <input
                  type="file"
                  accept="image/*"
                  multiple
                  disabled={busy}
                  hidden
                  onChange={e => {
                    void uploadScreenshots(e.target.files)
                    e.target.value = ''
                  }}
                />
              </label>

              <label className="mobile-upload-btn">
                <strong>3. 上传滚动长截图（自动按屏切分）</strong>
                <span>手机截取整页长图，后端按 12% 重叠自动切成多屏</span>
                <input
                  type="file"
                  accept="image/*"
                  disabled={busy}
                  hidden
                  onChange={e => {
                    void uploadLongScreenshot(e.target.files?.[0])
                    e.target.value = ''
                  }}
                />
              </label>
            </div>

            <div className="mobile-synced-list">
              <strong>已同步到电脑端的关键步骤（{session.items.length}）</strong>
              {session.items.length === 0 ? (
                <p className="muted-inline">暂未上传，点击上方任意按钮从手机相册选择即可。</p>
              ) : (
                <div className="mobile-thumb-grid">
                  {session.items.map(item => (
                    <div key={item.step_index} className="mobile-thumb-item">
                      <img src={item.raw_url} alt={`步骤 ${item.step_index}`} />
                      <span>第 {item.step_index} 步 · {item.user_action_taken}</span>
                    </div>
                  ))}
                </div>
              )}
            </div>
          </>
        )}
      </div>
    </div>
  )
}
