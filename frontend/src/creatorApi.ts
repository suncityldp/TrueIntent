export const metrics = {
  clicks: '点击',
  held_5s: '5 秒留存',
  midpoint: '中段留存',
  completed: '完播',
  follows: '关注',
}
export type Metric = keyof typeof metrics
export type Draft = {
  factor: 'title' | 'cover' | 'opening'
  method: string
  metric: Metric
  pick: string | null
  a: string
  b: string
  scope?: string[]
  audience?: string
  comparator?: { method: string; pick: string | null }
}

// The packaged extension has its own origin. Pin one loopback workbench per frame.
let origin = ''
export function bindSidebar(server: string) {
  if (location.protocol !== 'chrome-extension:' || !/^http:\/\/(?:127\.0\.0\.1|localhost)(?::\d+)?$/.test(server) || origin) {
    throw Error('小红书侧栏仅支持本机工作台')
  }
  origin = new URL(server).origin
}
export const creatorUrl = (path: string) => origin + '/api/review/creator/' + path

export async function request(path: string, body?: FormData | string) {
  const r = await fetch(creatorUrl(path), {
    redirect: 'error',
    method: body === undefined ? 'GET' : 'POST',
    body,
    headers: typeof body === 'string' ? { 'Content-Type': 'application/json' } : undefined,
  })
  const data = await r.json()
  if (!r.ok) {
    const d = data.detail
    throw new Error(typeof d === 'string' ? d : (d?.[0]?.msg ?? '请核对输入数据'))
  }
  return data
}
