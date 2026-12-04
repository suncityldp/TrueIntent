import { useState } from 'react'
import BusinessEvaluation from './BusinessEvaluation'
import BusinessForecasts from './BusinessForecasts'
import BusinessModels from './BusinessModels'
import { api, type BusinessImport } from './types'

type BusinessInspection = {
  sha256: string
  source_rows: number
  valid_rows: number
  problems: { line: number; error: string }[]
  quality: {
    campaign_count: number
    sku_count: number
    material_version_count: number
    segment_count: number
    groups_with_multiple_variants: number
    assigned_rows: number
    row_count_totals: { exposure_count: number; click_count: number; unique_visitors: number; paid_users: number }
    aggregation_note: string
  }
}

type Props = {
  imports: BusinessImport[]
  onRefreshImports: () => void
}

export default function DataModelsHub({ imports, onRefreshImports }: Props) {
  const [step, setStep] = useState<'import' | 'train' | 'forecast'>('import')
  const [file, setFile] = useState<File | null>(null)
  const [inspection, setInspection] = useState<BusinessInspection | null>(null)
  const [busy, setBusy] = useState(false)
  const [error, setError] = useState('')

  async function inspect(selected: File) {
    setFile(selected)
    setInspection(null)
    setBusy(true)
    setError('')
    try {
      const form = new FormData()
      form.append('file', selected)
      setInspection(await api<BusinessInspection>('/api/business-data/inspect', { method: 'POST', body: form }))
    } catch (cause) {
      setError(String(cause))
    } finally {
      setBusy(false)
    }
  }

  async function commitImport() {
    if (!file || !inspection || inspection.problems.length) return
    setBusy(true)
    setError('')
    try {
      const form = new FormData()
      form.append('file', file)
      await api<BusinessImport>('/api/business-data/imports', { method: 'POST', body: form })
      onRefreshImports()
      setFile(null)
      setInspection(null)
    } catch (cause) {
      setError(String(cause))
    } finally {
      setBusy(false)
    }
  }

  return (
    <div className="form-stack">
      <details className="section-block">
        <summary><strong>下载业务建模示例</strong> · 三份配套 CSV</summary>
        <ol>
          <li>导入<a href="/api/demo/business/training" download>训练数据</a>，按实验分组训练，选 Logistic。</li>
          <li>上传<a href="/api/demo/business/prediction" download>事前输入</a>并冻结该模型的预测。</li>
          <li>上传<a href="/api/demo/business/outcomes" download>模拟回流结果</a>，复算转化与贡献利润。</li>
        </ol>
        <p className="muted-inline">合成数据 · 既有日期用于历史回放</p>
      </details>
      <div className="segmented" role="tablist" aria-label="业务建模流程">
        <button className={step === 'import' ? 'active' : ''} onClick={() => setStep('import')}>
          数据导入与复算（{imports.length} 批）
        </button>
        <button className={step === 'train' ? 'active' : ''} onClick={() => setStep('train')}>
          模型训练与消融
        </button>
        <button className={step === 'forecast' ? 'active' : ''} onClick={() => setStep('forecast')}>
          预测冻结与结果回流
        </button>
      </div>

      {error && <div className="error">{error}</div>}

      {step === 'import' && (
        <div className="form-stack">
          <section className="section-block">
            <div className="section-head">
              <div>
                <h2>导入业务素材与结果数据</h2>
                <p className="muted-inline">支持 CSV、XLSX、JSON、Parquet，可选带 brand / category / list_price / competitor_context 事前扩展列。整批校验无误后入库。</p>
              </div>
              <label className="upload">
                {file ? file.name : '选择业务文件'}
                <input type="file" accept=".csv,.xlsx,.json,.parquet" disabled={busy} onChange={e => e.target.files?.[0] && void inspect(e.target.files[0])} />
              </label>
            </div>

            {inspection && (
              <div className="preview-box">
                <p>
                  共 <strong>{inspection.source_rows}</strong> 行 · 有效 <strong>{inspection.valid_rows}</strong> 行 ·
                  异常 <strong>{inspection.problems.length}</strong> 行 ·
                  {inspection.quality.campaign_count} 案例 / {inspection.quality.sku_count} SKU / {inspection.quality.groups_with_multiple_variants} 多方案组
                </p>
                {inspection.problems.slice(0, 10).map(p => (
                  <p className="error" key={p.line}>第 {p.line} 行：{p.error}</p>
                ))}
                <button className="primary" disabled={busy || inspection.problems.length > 0} onClick={() => void commitImport()}>
                  确认保存 {inspection.valid_rows} 行
                </button>
              </div>
            )}

            {imports.length > 0 ? (
              <div className="compact-list">
                {imports.map(item => (
                  <div className="history-row" key={item.sha256}>
                    <div>
                      <strong>{item.filename}</strong>
                      <small>{item.row_count} 行 · {new Date(item.imported_at).toLocaleString('zh-CN')} · {item.sha256.slice(0, 14)}…</small>
                    </div>
                  </div>
                ))}
              </div>
            ) : (
              <p className="muted-inline">尚未导入真实业务批次。取得同源商品素材与转化计数后可在此导入。</p>
            )}
          </section>
          <BusinessEvaluation imports={imports} />
        </div>
      )}

      {step === 'train' && <BusinessModels imports={imports} />}
      {step === 'forecast' && <BusinessForecasts onBusinessImport={onRefreshImports} />}
    </div>
  )
}
