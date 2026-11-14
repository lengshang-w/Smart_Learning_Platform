export async function askAssistant(question, history, signal) {
  const response = await fetch('/api/assistant/ask', {
    method: 'POST', credentials: 'same-origin', cache: 'no-store',
    headers: { 'Content-Type': 'application/json' },
    body: JSON.stringify({ question, history }), signal,
  })
  const payload = await response.json().catch(() => ({}))
  const data = payload && typeof payload === 'object' ? payload : {}
  if (!response.ok) {
    const message = [data.detail, data.message].find(value => typeof value === 'string' && value.trim())
    throw new Error(message || `助手请求失败（HTTP ${response.status}），请稍后重试。`)
  }
  if (typeof data.answer !== 'string' || !Array.isArray(data.recommendations)) {
    throw new Error('回答格式异常，请重试。')
  }
  return data
}
