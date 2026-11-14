export const historyKey = userId => `zhixue.assistant.conversations.v1:${encodeURIComponent(userId)}`

export function loadHistory(storage, userId) {
  if (!userId) return { conversations: [], activeId: null }
  const data = JSON.parse(storage.getItem(historyKey(userId)) || '{}')
  const conversations = (Array.isArray(data.conversations) ? data.conversations : []).filter(c =>
    c && typeof c.id === 'string' && typeof c.title === 'string' && Array.isArray(c.messages)).map(c => ({
    ...c, messages: c.messages.filter(m => m && ['user', 'assistant'].includes(m.role) && typeof m.content === 'string').map(m =>
      m.pending ? { ...m, pending: false, error: true, content: '上次回答未完成，请重试。' } : m),
  }))
  return { conversations, activeId: conversations.some(c => c.id === data.activeId) ? data.activeId : conversations[0]?.id || null }
}

export function saveHistory(storage, userId, conversations, activeId) {
  if (userId) storage.setItem(historyKey(userId), JSON.stringify({ conversations, activeId }))
}

export function modelHistory(messages) {
  return messages.filter(m => !m.pending && !m.error && m.content.trim()).slice(-20)
    .map(m => ({ role: m.role, content: m.content.slice(0, 6000) }))
}
