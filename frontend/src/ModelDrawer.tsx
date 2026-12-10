import { useEffect, useState } from 'react'
import { api, type AnchorPack, type AnchorVersion, type DiscoveredEndpoint, type ProviderConfig } from './types'

type Props = {
  open: boolean
  onClose: () => void
  provider: ProviderConfig
  onChange: (next: ProviderConfig) => void
  seed: number
  onSeedChange: (seed: number) => void
  anchorVersion: AnchorVersion
  onAnchorVersionChange: (version: AnchorVersion) => void
  anchorPacks: AnchorPack[]
  ssrTemperature: number
  onSsrTemperatureChange: (temp: number) => void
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
  anchorPacks,
  ssrTemperature,
  onSsrTemperatureChange,
  plannedCalls,
}: Props) {
  const [discovering, setDiscovering] = useState(false)
  const [discovered, setDiscovered] = useState<DiscoveredEndpoint[]>([])
  const [probeError, setProbeError] = useState('')
  const [showAdvanced, setShowAdvanced] = useState(false)
  const [cacheStats, setCacheStats] = useState<{ total_entries: number; chat_entries: number; embedding_entries: number } | null>(null)
  const [clearingCache, setClearingCache] = useState(false)

  useEffect(() => {
    if (!open) return
    api<{ total_entries: number; chat_entries: number; embedding_entries: number }>('/api/cache/stats')
      .then(setCacheStats)
      .catch(() => {})
  }, [open])

  async function clearCache() {
    setClearingCache(true)
    try {
      await api<{ deleted: number }>('/api/cache/clear', { method: 'POST' })
      setCacheStats({ total_entries: 0, chat_entries: 0, embedding_entries: 0 })
    } finally {
      setClearingCache(false)
    }
  }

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
            <p className="muted-inline">只需要填聊天接口地址和模型名就能用（向量模型可留空跳过）；API Key 仅保存在当前页面内存，绝不写入数据库。</p>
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

        <div className="provider-pills">
          <span className="muted-inline">常用模型一键填入：</span>
          <button
            type="button"
            className="subtle-button"
            onClick={() => onChange({ ...provider, base_url: 'http://127.0.0.1:1234/v1' })}
          >
            本地 LM Studio
          </button>
          <button
            type="button"
            className="subtle-button"
            onClick={() => onChange({ ...provider, base_url: 'http://127.0.0.1:11434/v1' })}
          >
            本地 Ollama
          </button>
          <button
            type="button"
            className="subtle-button"
            onClick={() => onChange({ ...provider, base_url: 'https://api.deepseek.com/v1', chat_model: 'deepseek-chat', embedding_model: '' })}
          >
            DeepSeek
          </button>
          <button
            type="button"
            className="subtle-button"
            onClick={() => onChange({ ...provider, base_url: 'https://api.siliconflow.cn/v1', chat_model: 'Qwen/Qwen2.5-72B-Instruct', embedding_model: '' })}
          >
            硅基流动 SiliconFlow
          </button>
          <button
            type="button"
            className="subtle-button"
            onClick={() => onChange({ ...provider, base_url: 'https://api.openai.com/v1', chat_model: 'gpt-4o-mini', embedding_model: '' })}
          >
            OpenAI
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
              语义向量模型（选填；留空也能直接运行，无需额外配置）
              {activeModels && activeModels.models.length > 0 ? (
                <select
                  value={provider.embedding_model}
                  onChange={e => onChange({ ...provider, embedding_model: e.target.value })}
                >
                  <option value="">留空（免向量直打分，推荐新手）</option>
                  {activeModels.models.map(id => <option key={id} value={id}>{id}</option>)}
                </select>
              ) : (
                <input
                  value={provider.embedding_model}
                  onChange={e => onChange({ ...provider, embedding_model: e.target.value })}
                  placeholder="留空即可；进阶可填 bge-m3 / qwen3-embedding"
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
          <span>{showAdvanced ? '收起进阶运行参数' : '展开进阶参数（行业词典、请求缓存、多模型共同打分、并发与预算）'}</span>
          <span>{showAdvanced ? '−' : '+'}</span>
        </button>

        {showAdvanced && (
          <div className="advanced-box">
            <div className="grid two">
              <label>
                场景锚点包（中文 SSR）
                <select
                  value={anchorVersion}
                  onChange={e => onAnchorVersionChange(e.target.value as AnchorVersion)}
                >
                  {anchorPacks.length > 0 ? (
                    anchorPacks.map(pack => (
                      <option key={pack.id} value={pack.id}>{pack.name}</option>
                    ))
                  ) : (
                    <>
                      <option value="zh-v0.1">电商购买（标准 2 组锚点）</option>
                      <option value="zh-v0.2">电商购买（4 组降偏锚点）</option>
                      <option value="ecommerce_zh_v2">电商下单场景包（4 组）</option>
                      <option value="content_click_zh_v1">内容点击与阅读（小红书/公众号/视频）</option>
                      <option value="saas_trial_zh_v1">SaaS / 工具软件试用与付费</option>
                      <option value="event_signup_zh_v1">活动 / 课程报名意愿</option>
                      <option value="resume_interview_zh_v1">简历 / 合作邀约筛选</option>
                    </>
                  )}
                </select>
              </label>
              <label>
                SSR 温度参数（默认 1.0）
                <input
                  type="number"
                  min="0.1"
                  max="10"
                  step="0.1"
                  value={ssrTemperature}
                  onChange={e => onSsrTemperatureChange(Math.max(0.1, Number(e.target.value) || 1.0))}
                />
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
                打分模式（免向量降级开关）
                <select
                  value={provider.scoring_mode ?? 'auto'}
                  onChange={e => onChange({ ...provider, scoring_mode: e.target.value as 'auto' | 'ssr' | 'direct_likert' })}
                >
                  <option value="auto">自动（有向量走中文 SSR，留空自动切 Direct Likert）</option>
                  <option value="direct_likert">强制免向量 Direct Likert（1–5 级结构化直打分）</option>
                  <option value="ssr">强制中文 SSR（要求填写向量模型）</option>
                </select>
              </label>
              <label>
                多模型评委团 · 同接口额外模型（逗号分隔）
                <input
                  value={(provider.committee_chat_models ?? []).join(', ')}
                  onChange={e =>
                    onChange({
                      ...provider,
                      committee_chat_models: e.target.value
                        .split(',')
                        .map(item => item.trim())
                        .filter(Boolean)
                        .slice(0, 4),
                    })
                  }
                  placeholder="例如 deepseek-chat, qwen3-32b"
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

            <div className="form-stack" style={{ marginTop: 10, marginBottom: 10 }}>
              <div className="row-between">
                <strong style={{ fontSize: 13 }}>跨接口/跨厂商评委团（支持本地 LM Studio + 云端 API 混搭）</strong>
                <button
                  type="button"
                  className="text-button"
                  disabled={(provider.committee_endpoints?.length ?? 0) >= 4}
                  onClick={() =>
                    onChange({
                      ...provider,
                      committee_endpoints: [
                        ...(provider.committee_endpoints ?? []),
                        { base_url: 'https://api.deepseek.com/v1', chat_model: '', api_key: '', label: '' },
                      ],
                    })
                  }
                >
                  + 添加跨接口评委
                </button>
              </div>
              {(provider.committee_endpoints ?? []).map((ep, idx) => (
                <div className="grid four" key={idx} style={{ alignItems: 'end' }}>
                  <label>
                    名称标签
                    <input
                      value={ep.label ?? ''}
                      placeholder="如 云端 DeepSeek"
                      onChange={e =>
                        onChange({
                          ...provider,
                          committee_endpoints: (provider.committee_endpoints ?? []).map((item, j) =>
                            j === idx ? { ...item, label: e.target.value } : item,
                          ),
                        })
                      }
                    />
                  </label>
                  <label>
                    Base URL
                    <input
                      value={ep.base_url}
                      placeholder="https://.../v1"
                      onChange={e =>
                        onChange({
                          ...provider,
                          committee_endpoints: (provider.committee_endpoints ?? []).map((item, j) =>
                            j === idx ? { ...item, base_url: e.target.value } : item,
                          ),
                        })
                      }
                    />
                  </label>
                  <label>
                    模型名
                    <input
                      value={ep.chat_model}
                      placeholder="deepseek-chat"
                      onChange={e =>
                        onChange({
                          ...provider,
                          committee_endpoints: (provider.committee_endpoints ?? []).map((item, j) =>
                            j === idx ? { ...item, chat_model: e.target.value } : item,
                          ),
                        })
                      }
                    />
                  </label>
                  <div style={{ display: 'flex', gap: 6, alignItems: 'end' }}>
                    <label style={{ flex: 1 }}>
                      API Key
                      <input
                        type="password"
                        value={ep.api_key}
                        placeholder="不落库"
                        onChange={e =>
                          onChange({
                            ...provider,
                            committee_endpoints: (provider.committee_endpoints ?? []).map((item, j) =>
                              j === idx ? { ...item, api_key: e.target.value } : item,
                            ),
                          })
                        }
                      />
                    </label>
                    <button
                      type="button"
                      className="text-button"
                      onClick={() =>
                        onChange({
                          ...provider,
                          committee_endpoints: (provider.committee_endpoints ?? []).filter((_, j) => j !== idx),
                        })
                      }
                    >
                      删
                    </button>
                  </div>
                </div>
              ))}
            </div>

            <label style={{ display: 'flex', alignItems: 'center', gap: 8, cursor: 'pointer', marginBottom: 8 }}>
              <input
                type="checkbox"
                checked={Boolean(provider.enable_vision)}
                onChange={e => onChange({ ...provider, enable_vision: e.target.checked })}
              />
              <span>启用多模态 VLM 直读原图（将方案附带的商品海报直接传给视觉聊天模型评估排版与视觉信任感）</span>
            </label>
            <div className="row-between" style={{ marginTop: 8, marginBottom: 8 }}>
              <label style={{ display: 'flex', alignItems: 'center', gap: 8, cursor: 'pointer' }}>
                <input
                  type="checkbox"
                  checked={provider.use_cache !== false}
                  onChange={e => onChange({ ...provider, use_cache: e.target.checked })}
                />
                <span>
                  启用请求级内容哈希缓存（改方案 B 时方案 A 与锚点向量秒级命中）
                  {cacheStats ? ` · 已缓存 ${cacheStats.chat_entries} 条聊天 / ${cacheStats.embedding_entries} 条向量` : ''}
                </span>
              </label>
              {cacheStats && cacheStats.total_entries > 0 && (
                <button className="text-button" disabled={clearingCache} onClick={() => void clearCache()}>
                  {clearingCache ? '清理中…' : '清空缓存'}
                </button>
              )}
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
