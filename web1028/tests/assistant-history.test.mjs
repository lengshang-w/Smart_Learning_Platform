import test from 'node:test'
import assert from 'node:assert/strict'
import { loadHistory, saveHistory, modelHistory } from '../src/modules/assistant/history.js'

test('assistant conversations survive reload and remain isolated by student account', () => {
  const values = new Map()
  const storage = { getItem: key => values.get(key), setItem: (key, value) => values.set(key, value) }
  const conversations = [{ id: 'c1', title: '矩阵求逆', messages: [{ role: 'user', content: '如何求逆？' }] }]
  saveHistory(storage, 'student-1', conversations, 'c1')
  assert.deepEqual(loadHistory(storage, 'student-1'), { conversations, activeId: 'c1' })
  assert.deepEqual(loadHistory(storage, 'student-2'), { conversations: [], activeId: null })
  assert.deepEqual(loadHistory(storage, null), { conversations: [], activeId: null })
})

test('unfinished answers recover as retryable errors and cannot enter model history', () => {
  const storage = { getItem: () => JSON.stringify({ conversations: [{ id: 'c', title: '题目', messages: [
    { role: 'user', content: '问题' }, { role: 'assistant', content: '', pending: true },
  ] }], activeId: 'c' }) }
  const chat = loadHistory(storage, 'student').conversations[0]
  assert.equal(chat.messages[1].error, true)
  assert.deepEqual(modelHistory(chat.messages), [{ role: 'user', content: '问题' }])
  assert.equal(modelHistory(Array.from({ length: 30 }, () => ({ role: 'user', content: 'x'.repeat(7000) }))).length, 20)
  assert.equal(modelHistory([{ role: 'assistant', content: 'x'.repeat(7000) }])[0].content.length, 6000)
})
