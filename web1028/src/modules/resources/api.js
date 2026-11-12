export async function resourceRequest(path, { method = 'GET', body } = {}) {
  let response
  try {
    response = await fetch(`/api/resources${path}`, {
      method,
      credentials: 'same-origin',
      cache: 'no-store',
      ...(body === undefined ? {} : { headers: { 'Content-Type': 'application/json' }, body: JSON.stringify(body) }),
    })
  } catch {
    throw new Error('连接中断，请检查后端服务后重试。')
  }
  const data = await response.json().catch(() => ({}))
  if (!response.ok) {
    const detail = Array.isArray(data.detail)
      ? data.detail.map(item => item.msg).filter(Boolean).join('；') : data.detail
    const message = data.message || (typeof detail === 'string' && detail ? detail : '请求失败，请稍后重试。')
    throw new Error(message)
  }
  return data
}
