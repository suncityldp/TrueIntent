import { useState } from 'react'
import { api } from './types'
import type { ReviewReport } from './JourneyReport'

export default function JourneyBinding({ r }: { r: ReviewReport }) {
  const [plan, setPlan] = useState({
    campaign_id: '',
    experiment_id: '',
    variant_id: '',
    sku_id: r.steps[0].sku_id || '',
    audience_id: '',
    measurement_start: '',
    measurement_end: '',
    use_frozen_weights: false,
  })
  const [note, setNote] = useState('')
  const labels = {
    campaign_id: '活动',
    experiment_id: '实验',
    variant_id: '版本',
    sku_id: 'SKU',
    audience_id: '人群',
    measurement_start: '统计开始',
    measurement_end: '统计截止',
  }
  async function bind() {
    try {
      const b = await api('/api/journey/bind/' + r.id, {
        method: 'POST',
        headers: { 'Content-Type': 'application/json' },
        body: JSON.stringify({
          ...plan,
          measurement_start: new Date(plan.measurement_start).toISOString(),
          measurement_end: new Date(plan.measurement_end).toISOString(),
        }),
      })
      const url = URL.createObjectURL(new Blob([JSON.stringify(b, null, 2)], { type: 'application/json' }))
      const link = document.createElement('a')
      link.href = url
      link.download = 'journey-features.json'
      link.click()
      setTimeout(() => URL.revokeObjectURL(url), 10000)
      setNote('已冻结。导入时使用此文件中的业务 ID、绑定 ID 和快照 ID。')
    } catch (e) {
      setNote(String(e))
    }
  }
  async function reconcile(file: File) {
    try {
      const data = await api('/api/journey/reconcile', {
        method: 'POST',
        headers: { 'Content-Type': 'application/json' },
        body: await file.text(),
      })
      setNote(JSON.stringify(data, null, 2))
    } catch (e) {
      setNote(String(e))
    }
  }
  return (
    <details>
      <summary>关联待投方案与业务回流</summary>
      <p>仅导入脱敏汇总数据。缺失指标保留为空。合成演示仅供复算。</p>
      <div className="grid two">
        {Object.entries(labels).map(([k, label]) => (
          <label key={k}>
            {label}
            <input
              type={k.startsWith('measurement') ? 'datetime-local' : 'text'}
              value={String(plan[k as keyof typeof plan])}
              onChange={(e) => setPlan({ ...plan, [k]: e.target.value })}
            />
          </label>
        ))}
      </div>
      <label className="check-inline">
        <input
          type="checkbox"
          checked={plan.use_frozen_weights}
          onChange={(e) => setPlan({ ...plan, use_frozen_weights: e.target.checked })}
        />
        多情景使用原面板冻结权重
      </label>
      <button onClick={() => void bind()}>绑定并导出事前特征</button>
      <label>
        导入关联结果 JSON
        <input
          type="file"
          accept=".json"
          onChange={(e) => {
            const file = e.target.files?.[0]
            if (file) void reconcile(file)
          }}
        />
      </label>
      <pre>{note}</pre>
    </details>
  )
}
