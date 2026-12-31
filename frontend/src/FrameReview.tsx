import { useState } from 'react'
import OcrReview from './OcrReview'
import { api, type JourneyStep, type Region } from './types'

export default function FrameReview({
  step,
  change,
  fail,
}: {
  step: JourneyStep
  change: (v: Partial<JourneyStep>) => void
  fail: (s: string) => void
}) {
  const [box, setBox] = useState([0.1, 0.1, 0.8, 0.2])
  const [label, setLabel] = useState('价格')
  const [text, setText] = useState('')
  const [start, setStart] = useState<number[]>()
  const region: Region = { bbox_norm: box, role: label, text }
  function coords(e: React.PointerEvent) {
    const r = e.currentTarget.getBoundingClientRect()
    return [
      Math.min(1, Math.max(0, (e.clientX - r.left) / r.width)),
      Math.min(1, Math.max(0, (e.clientY - r.top) / r.height)),
    ]
  }
  async function mask() {
    try {
      const result = await api<{ material_id: string }>('/api/materials/redact', {
        method: 'POST',
        headers: { 'Content-Type': 'application/json' },
        body: JSON.stringify({ material_id: step.material_id, regions: [region] }),
      })
      change({
        material_id: result.material_id,
        visible_summary: '',
        visible_price_text: '',
        regions: [],
        text_source: 'manual',
        reviewed: false,
        locked: false,
        expected_image_hash: null,
        user_action_taken: '浏览当前页',
      })
      setText('')
    } catch (e) {
      fail(String(e))
    }
  }
  async function replace(file: File) {
    const form = new FormData()
    form.append('files', file)
    try {
      const data = await api<{ steps: JourneyStep[] }>('/api/materials/dedup-sequence', {
        method: 'POST',
        body: form,
      })
      const { material_id, frame_id, source_id } = data.steps[0]
      change({
        material_id,
        frame_id,
        source_id,
        source_type: 'image',
        reviewed: false,
        visible_price_text: '',
        visible_summary: '',
        regions: [],
        expected_image_hash: null,
      })
    } catch (e) {
      fail(String(e))
    }
  }
  return (
    <details className="j-frame">
      <summary>{step.material_id ? '查看大图、遮挡与证据框' : '补图'}</summary>
      <label>
        上传修订图
        <input
          type="file"
          accept="image/*"
          onChange={(e) => {
            const file = e.target.files?.[0]
            if (file) void replace(file)
          }}
        />
      </label>
      {step.material_id && (
        <>
          <p>在图上拖出选区，或输入左、上、宽、高的比例。遮挡会清空本屏旧文字和标注，请重新核对。</p>
          <div
            className="j-photo"
            style={{ touchAction: 'none' }}
            onPointerDown={(e) => {
              e.currentTarget.setPointerCapture(e.pointerId)
              setStart(coords(e))
            }}
            onPointerMove={(e) => {
              if (start) {
                const [x, y] = coords(e)
                setBox([
                  Math.min(start[0], x),
                  Math.min(start[1], y),
                  Math.abs(x - start[0]),
                  Math.abs(y - start[1]),
                ])
              }
            }}
            onPointerUp={() => setStart(undefined)}
          >
            <img draggable={false} alt="待发送画面" src={'/api/materials/images/' + step.material_id + '/raw'} />
            <i
              style={{
                left: box[0] * 100 + '%',
                top: box[1] * 100 + '%',
                width: box[2] * 100 + '%',
                height: box[3] * 100 + '%',
              }}
            />
          </div>
          <div className="grid two">
            {box.map((v, i) => (
              <label key={i}>
                {['左', '上', '宽', '高'][i]}
                <input
                  type="number"
                  step=".01"
                  min="0"
                  max="1"
                  value={v}
                  onChange={(e) => setBox(box.map((n, j) => (i === j ? +e.target.value : n)))}
                />
              </label>
            ))}
          </div>
          <button type="button" onClick={mask}>
            遮挡并预览（原图将失效）
          </button>
          <OcrReview key={step.material_id} step={step} remove={()=>change({material_id:null,visible_price_text:'',visible_summary:'',regions:[],reviewed:false,expected_image_hash:null})}/>
          <label>
            区域类型
            <select value={label} onChange={(e) => setLabel(e.target.value)}>
              {['价格', '资格', '规格', '费用', '动画'].map((s) => (
                <option key={s}>{s}</option>
              ))}
            </select>
          </label>
          {label === '动画' && (
            <p>可框选倒计时、播放控件或键盘。去抖时仅略过此区域内的动画，已标记的价格和资格区优先保留。</p>
          )}
          <label>
            区域原文
            <input value={text} onChange={(e) => setText(e.target.value)} />
          </label>
          <button type="button" onClick={() => change({ regions: [...(step.regions || []), region] })}>
            标记关注区
          </button>
          {step.regions?.map((r, i) => (
            <button
              key={i}
              type="button"
              onClick={() => change({ regions: step.regions?.filter((_, n) => n !== i) })}
            >
              移除 {r.role} {r.text}
            </button>
          ))}
          <label className="check-inline">
            <input
              type="checkbox"
              checked={step.reviewed !== false}
              onChange={(e) => change({ reviewed: e.target.checked })}
            />
            画面与文字已脱敏，允许送模
          </label>
        </>
      )}
    </details>
  )
}
