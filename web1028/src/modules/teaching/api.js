// Teacher-side request helper: same-origin JSON with {code, message} error decoding.
export async function teachingRequest(path, { method = 'GET', body } = {}) {
  let response
  try {
    response = await fetch(path, {
      method,
      credentials: 'same-origin',
      cache: 'no-store',
      ...(body !== undefined ? { headers: { 'Content-Type': 'application/json' }, body: JSON.stringify(body) } : {}),
    })
  } catch {
    throw new Error('连接中断，请检查后端服务后重试。')
  }
  const data = await response.json().catch(() => ({}))
  if (!response.ok) {
    const error = new Error(typeof data.message === 'string' ? data.message : (typeof data.detail === 'string' ? data.detail : '服务暂不可用，请稍后重试。'))
    error.status = response.status
    error.code = data.code || ''
    throw error
  }
  return data
}
