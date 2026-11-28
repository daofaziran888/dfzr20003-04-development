/** 统一请求封装：拼后端地址、抛网络错误、给页脚留一句可读的说明。 */
const API_BASE = import.meta.env.VITE_API_BASE ?? ''

export function request(path: string, init?: RequestInit): Promise<Response> {
  const url = path.startsWith('http') ? path : `${API_BASE}${path}`
  return fetch(url, {
    headers: { 'Content-Type': 'application/json' },
    ...init,
  }).catch((error: unknown) => {
    const detail = error instanceof Error ? error.message : '请求未送达'
    throw new Error(`接口请求失败：${detail}`)
  })
}

export async function fetchJson<T>(path: string, init?: RequestInit): Promise<T> {
  const response = await request(path, init)
  if (!response.ok) {
    // 领域服务把业务拒绝原因放在 detail 里，优先展示给用户。
    const detail = await response.json().catch(() => null)
    const message =
      detail && typeof detail.detail === 'string' ? detail.detail : `接口返回 ${response.status}，数据未更新`
    throw new Error(message)
  }
  return (await response.json()) as T
}
