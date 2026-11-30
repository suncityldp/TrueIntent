import { useEffect, useState } from 'react'
import PromotionCalculator from './PromotionCalculator'
import { api, type MaterialRecord, type MaterialSummary, type Product, type ProviderConfig } from './types'

type Props = {
  tool: 'image' | 'pricing' | null
  onClose: () => void
  provider: ProviderConfig
  onApplyProduct: (patch: Partial<Product>) => void
}

export default function QuickToolsModal({ tool, onClose, provider, onApplyProduct }: Props) {
  const [visionBaseUrl, setVisionBaseUrl] = useState(provider.base_url)
  const [visionModel, setVisionModel] = useState(provider.chat_model)
  const [visionApiKey, setVisionApiKey] = useState(provider.api_key)
  const [imageFile, setImageFile] = useState<File | null>(null)
  const [material, setMaterial] = useState<MaterialRecord | null>(null)
  const [history, setHistory] = useState<MaterialSummary[]>([])
  const [busy, setBusy] = useState(false)
  const [error, setError] = useState('')

  useEffect(() => {
    setVisionBaseUrl(provider.base_url)
    if (provider.chat_model) setVisionModel(provider.chat_model)
    if (provider.api_key) setVisionApiKey(provider.api_key)
  }, [provider.base_url, provider.chat_model, provider.api_key])

  useEffect(() => {
    if (tool === 'image') {
      api<MaterialSummary[]>('/api/materials/images').then(setHistory).catch(() => {})
    }
  }, [tool])

  if (!tool) return null

  async function extractImage() {
    if (!imageFile || !visionModel) return
    setBusy(true)
    setError('')
    try {
      const form = new FormData()
      form.append('file', imageFile)
      form.append('base_url', visionBaseUrl)
      form.append('model', visionModel)
      form.append('api_key', visionApiKey)
      const saved = await api<MaterialRecord>('/api/materials/images', { method: 'POST', body: form })
      setMaterial(saved)
      setHistory(prev => [
        { id: saved.id, created_at: saved.created_at, filename: saved.filename, sha256: saved.sha256, model_id: saved.model_id },
        ...prev,
      ].slice(0, 30))
    } catch (cause) {
      setError(String(cause))
    } finally {
      setBusy(false)
    }
  }

  async function loadSaved(id: string) {
    setBusy(true)
    setError('')
    try {
      setMaterial(await api<MaterialRecord>(`/api/materials/images/${id}`))
    } catch (cause) {
      setError(String(cause))
    } finally {
      setBusy(false)
    }
  }

  function applyExtractionToProduct() {
    if (!material) return
    const items = material.extraction.items
    const pick = (names: string[]) =>
      items.filter(item => names.includes(item.field_name)).map(item => item.value).join('；')
    const patch: Partial<Product> = {}
    const title = pick(['product_title'])
    const brand = pick(['brand'])
    const desc = pick(['model', 'specification', 'trust'])
    const benefits = pick(['promotion', 'shipping', 'installation', 'after_sales'])
    if (title) patch.title = title
    if (brand) patch.brand = brand
    if (desc) patch.description = desc
    if (benefits) patch.benefits = benefits
    onApplyProduct(patch)
    onClose()
  }

  return (
    <div className="drawer-backdrop" onClick={onClose}>
      <div className="drawer wide-drawer" onClick={e => e.stopPropagation()} role="dialog" aria-label={tool === 'image' ? '商品图片识别' : '优惠到手价试算'}>
        <div className="drawer-head">
          <div>
            <h2>{tool === 'image' ? '从商品主图或海报识别商品信息' : '结构化优惠到手价试算'}</h2>
            <p className="muted-inline">
              {tool === 'image'
                ? '自动复用当前模型接口；识别结果标注来源，可一键回填到当前实验表单。'
                : '按确认资格和规则顺序计算到手价，试算完成后可直接填入当前实验。'}
            </p>
          </div>
          <button className="icon-close" onClick={onClose} aria-label="关闭">×</button>
        </div>

        {error && <div className="error">{error}</div>}

        {tool === 'pricing' ? (
          <PromotionCalculator
            onApplyQuote={(price, summary) => {
              onApplyProduct(summary ? { final_price: price, benefits: summary } : { final_price: price })
              onClose()
            }}
          />
        ) : (
          <div className="form-stack">
            <div className="grid three">
              <label>
                视觉模型接口
                <input value={visionBaseUrl} onChange={e => setVisionBaseUrl(e.target.value)} />
              </label>
              <label>
                视觉模型 ID
                <input value={visionModel} onChange={e => setVisionModel(e.target.value)} placeholder="支持图片的模型 ID" />
              </label>
              <label>
                API Key（可选）
                <input type="password" value={visionApiKey} onChange={e => setVisionApiKey(e.target.value)} placeholder="留空复用本地" />
              </label>
            </div>
            <div className="row-between">
              <label className="upload">
                {imageFile ? imageFile.name : '选择 PNG / JPEG / WebP 图片'}
                <input
                  type="file"
                  accept="image/png,image/jpeg,image/webp"
                  disabled={busy}
                  onChange={e => {
                    setImageFile(e.target.files?.[0] ?? null)
                    setMaterial(null)
                  }}
                />
              </label>
              <button className="primary" disabled={busy || !imageFile || !visionModel} onClick={() => void extractImage()}>
                {busy ? '识别中…' : '解析图片'}
              </button>
            </div>

            {material && (
              <div className="preview-box">
                <div className="row-between">
                  <strong>{material.filename}（{material.width} × {material.height}）</strong>
                  <button className="primary" onClick={applyExtractionToProduct}>
                    一键回填到商品信息
                  </button>
                </div>
                <div className="table-wrap">
                  <table>
                    <thead>
                      <tr><th>字段</th><th>提取内容</th><th>图片依据</th><th>类型</th></tr>
                    </thead>
                    <tbody>
                      {material.extraction.items.map((item, idx) => (
                        <tr key={`${item.field_name}-${idx}`}>
                          <td>{item.field_name}</td>
                          <td>{item.value}</td>
                          <td>{item.evidence_text || item.region}</td>
                          <td>{item.source_kind === 'visible_text' ? '可见文字' : '视觉推断'}</td>
                        </tr>
                      ))}
                    </tbody>
                  </table>
                </div>
                <p className="muted-inline">状态：模型生成，待人工核对；优惠价格与资格请以实际规则为准。</p>
              </div>
            )}

            {history.length > 0 && (
              <details>
                <summary className="collapse-summary">最近识别记录（{history.length} 条）</summary>
                <div className="compact-list">
                  {history.slice(0, 8).map(item => (
                    <div className="history-row" key={item.id}>
                      <div>
                        <strong>{item.filename}</strong>
                        <small>{new Date(item.created_at).toLocaleString('zh-CN')} · {item.model_id}</small>
                      </div>
                      <button className="subtle-button" disabled={busy} onClick={() => void loadSaved(item.id)}>查看</button>
                    </div>
                  ))}
                </div>
              </details>
            )}
          </div>
        )}
      </div>
    </div>
  )
}
