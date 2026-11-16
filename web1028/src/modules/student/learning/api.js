export async function learningRequest(path, body, options = {}) {
  let response
  try {
    response = await fetch(path, { method: options.method || (body ? 'POST' : 'GET'), credentials: 'same-origin', cache: 'no-store',
      signal: options.signal || AbortSignal.timeout(10000), keepalive: Boolean(body),
      ...(body ? { headers: { 'Content-Type': 'application/json' }, body: JSON.stringify(body) } : {}) })
  } catch { throw new Error('连接中断，学习记录尚未保存到服务器，请恢复网络后重试。') }
  const data = await response.json().catch(() => ({}))
  if (!response.ok) {
    const error = new Error(typeof data.detail === 'string' ? data.detail : data.message || '学习服务暂不可用。')
    error.status = response.status
    error.code = response.headers?.get('X-Learning-Error') || ''
    throw error
  }
  return data
}
