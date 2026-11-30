import { useState } from 'react'
import { api, type DiscoveredEndpoint, type ProviderConfig } from './types'

type Props = {
  open: boolean
  onClose: () => void
  provider: ProviderConfig
  onChange: (next: ProviderConfig) => void
  seed: number
  onSeedChange: (seed: number) => void
  anchorVersion: 'zh-v0.1' | 'zh-v0.2'
  onAnchorVersionChange: (version: 'zh-v0.1' | 'zh-v0.2') => void
  plannedCalls: number
}

export default function ModelDrawer({
  open,
  onClose,
  provider,
  onChange,
  seed,
  onSeedChange,
  anchorVersion,
  onAnchorVersionChange,
  plannedCalls,
}: Props) {
  const [discovering, setDiscovering] = useState(false)
  const [discovered, setDiscovered] = useState<DiscoveredEndpoint[]>([])
  const [probeError, setProbeError] = useState('')
  const [showAdvanced, setShowAdvanced] = useState(false)

  if (!open) return null

  const embedWarning =
    provider.embedding_model &&
    (provider.embedding_model.toLowerCase().includes('nomic') ||
      provider.embedding_model.toLowerCase().includes('-en'))
      ? '当前向量模型偏重英文，中文 SSR 易发生极性塌缩，建议优先选用 BGE-M3 或 Qwen3-Embedding。'
      : ''

  async function detectLocal(customUrl?: string) {
    setDiscovering(true)
    setProbeError('')
    try {
      const query = customUrl
        ? `?base_url=${encodeURIComponent(customUrl)}${provider.api_key ? `&api_key=${encodeURIComponent(provider.api_key)}` : ''}`
        : ''
      const res = await api<{ endpoints: DiscoveredEndpoint[]; reachable_count: number }>(
        `/api/provider/discover${query}`,
      )
      setDiscovered(res.endpoints)
      const first = res.endpoints.find(item => item.reachable)
      if (first) {
        onChange({
          ...provider,
          base_url: first.base_url,
          chat_model: first.suggested_chat_model || provider.chat_model,
          embedding_model: first.suggested_embedding_model || provider.embedding_model,
          embedding_prefix: first.suggested_embedding_prefix ?? provider.embedding_prefix,
        })
      } else {
        setProbeError('未检测到运行中的本地模型服务（已探测 1234 / 1235 / 11434 / 8080）。可手动填写云端或本地 OpenAI 兼容接口地址。')
      }
    } catch (cause) {
      setProbeError(String(cause))
    } finally {
      setDiscovering(false)
    }
  }

  function applyEndpoint(ep: DiscoveredEndpoint) {
    onChange({
      ...provider,
      base_url: ep.base_url,
      chat_model: ep.suggested_chat_model || provider.chat_model,
      embedding_model: ep.suggested_embedding_model || provider.embedding_model,
      embedding_prefix: ep.suggested_embedding_prefix ?? '',
    })
  }

  const reachableEndpoints = discovered.filter(item => item.reachable)
  const activeModels = reachableEndpoints.find(item => item.base_url === provider.base_url.replace(/\/$/, ''))

  return (
    <div className="drawer-backdrop" onClick={onClose}>
      <div className="drawer" onClick={event => event.stopPropagation()} role="dialog" aria-label="模型连接设置">
        <div className="drawer-head">
          <div>
            <h2>模型连接设置</h2>
            <p className="muted-inline">仅需填写接口地址、聊天模型和向量模型；其余参数均已设好默认值。API Key 仅用于当次请求，不写入数据库。</p>
          </div>
          <button className="icon-close" onClick={onClose} aria-label="关闭">×</button>
        </div>

        <div className="quick-detect-bar">
          <button className="subtle-button" disabled={discovering} onClick={() => void detectLocal()}>
            {discovering ? '正在探测本地服务…' : '自动检测本地模型（LM Studio / Ollama）'}
          </button>
          <button
            className="text-button"
            disabled={discovering || !provider.base_url.trim()}
            onClick={() => void detectLocal(provider.base_url.trim())}
          >
            拉取当前地址模型列表
          </button>
        </div>

        {probeError && <div className="notice warn">{probeError}</div>}

        {reachableEndpoints.length > 0 && (
          <div className="discovered-list">
            {reachableEndpoints.map(ep => (
              <div className="discovered-item" key={ep.base_url}>
                <div>
                  <strong>{ep.label}</strong>
                  <span className="muted-inline">{ep.base_url} · {ep.models.length} 个模型</span>
                </div>
                <button className="subtle-button" onClick={() => applyEndpoint(ep)}>一键填入</button>
              </div>
            ))}
          </div>
        )}

        <div className="form-stack">
          <label>
            模型接口地址（OpenAI 兼容 `/v1`）
            <input
              value={provider.base_url}
              onChange={e => onChange({ ...provider, base_url: e.target.value })}
              placeholder="http://127.0.0.1:1234/v1 或 https://api.openai.com/v1"
            />
          </label>

          <div className="grid two">
            <label>
              消费者聊天模型
              {activeModels && activeModels.models.length > 0 ? (
                <select
                  value={provider.chat_model}
                  onChange={e => onChange({ ...provider, chat_model: e.target.value })}
                >
                  <option value="">选择聊天模型</option>
                  {activeModels.models.map(id => <option key={id} value={id}>{id}</option>)}
                </select>
              ) : (
                <input
                  value={provider.chat_model}
                  onChange={e => onChange({ ...provider, chat_model: e.target.value })}
                  placeholder="例如 qwen3-14b / gpt-4o-mini"
                />
              )}
            </label>

            <label>
              语义向量模型（SSR 计分）
              {activeModels && activeModels.models.length > 0 ? (
                <select
                  value={provider.embedding_model}
                  onChange={e => onChange({ ...provider, embedding_model: e.target.value })}
                >
                  <option value="">选择向量模型</option>
                  {activeModels.models.map(id => <option key={id} value={id}>{id}</option>)}
                </select>
              ) : (
                <input
                  value={provider.embedding_model}
                  onChange={e => onChange({ ...provider, embedding_model: e.target.value })}
                  placeholder="推荐 bge-m3 / qwen3-embedding"
                />
              )}
            </label>
          </div>

          <label>
            API Key（本地服务可留空）
            <input
              type="password"
              value={provider.api_key}
              onChange={e => onChange({ ...provider, api_key: e.target.value })}
              placeholder="留空适用于 LM Studio / Ollama"
            />
          </label>

          {embedWarning && <div className="notice warn">{embedWarning}</div>}
        </div>

        <div className="divider" />

        <button className="collapse-toggle" onClick={() => setShowAdvanced(prev => !prev)}>
          <span>{showAdvanced ? '收起高级运行参数' : '展开高级运行参数（并发、锚点、独立向量地址、种子与预算）'}</span>
          <span>{showAdvanced ? '−' : '+'}</span>
        </button>

        {showAdvanced && (
          <div className="advanced-box">
            <div className="grid two">
              <label>
                中文 SSR 锚点版本
                <select
                  value={anchorVersion}
                  onChange={e => onAnchorVersionChange(e.target.value as 'zh-v0.1' | 'zh-v0.2')}
                >
                  <option value="zh-v0.1">zh-v0.1（标准 2 组锚点）</option>
                  <option value="zh-v0.2">zh-v0.2（候选 4 组降偏锚点）</option>
                </select>
              </label>
              <label>
                向量任务前缀（选填）
                <input
                  value={provider.embedding_prefix}
                  onChange={e => onChange({ ...provider, embedding_prefix: e.target.value })}
                  placeholder="如 Nomic 需填 classification: "
                />
              </label>
              <label>
                独立 Embedding 地址（留空复用上方）
                <input
                  value={provider.embedding_base_url}
                  onChange={e => onChange({ ...provider, embedding_base_url: e.target.value })}
                  placeholder="留空则与聊天地址一致"
                />
              </label>
              <label>
                独立 Embedding API Key
                <input
                  type="password"
                  value={provider.embedding_api_key}
                  onChange={e => onChange({ ...provider, embedding_api_key: e.target.value })}
                  placeholder="同地址留空自动复用"
                />
              </label>
            </div>
            <div className="grid four">
              <label>
                采样温度
                <input
                  type="number"
                  min="0"
                  max="2"
                  step="0.1"
                  value={provider.temperature}
                  onChange={e => onChange({ ...provider, temperature: Number(e.target.value) })}
                />
              </label>
              <label>
                随机种子
                <input
                  type="number"
                  value={seed}
                  onChange={e => onSeedChange(Number(e.target.value))}
                />
              </label>
              <label>
                并发数（1–8）
                <input
                  type="number"
                  min="1"
                  max="8"
                  value={provider.max_concurrency}
                  onChange={e => onChange({ ...provider, max_concurrency: Number(e.target.value) })}
                />
              </label>
              <label>
                单次超时（秒）
                <input
                  type="number"
                  min="1"
                  max="600"
                  value={provider.request_timeout_seconds}
                  onChange={e => onChange({ ...provider, request_timeout_seconds: Number(e.target.value) })}
                />
              </label>
            </div>
            <label>
              聊天调用次数预算上限（留空不限制；当前预计 {plannedCalls} 次）
              <input
                type="number"
                min="1"
                value={provider.call_budget ?? ''}
                placeholder={`预计 ${plannedCalls} 次`}
                onChange={e =>
                  onChange({ ...provider, call_budget: e.target.value === '' ? null : Number(e.target.value) })
                }
              />
            </label>
          </div>
        )}

        <div className="drawer-foot">
          <span className="muted-inline">非密钥配置已自动保存在浏览器本地</span>
          <button className="primary" onClick={onClose}>完成配置</button>
        </div>
      </div>
    </div>
  )
}
