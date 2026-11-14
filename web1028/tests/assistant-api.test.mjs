import test from 'node:test'
import assert from 'node:assert/strict'
import { askAssistant } from '../src/modules/assistant/api.js'

const originalFetch = globalThis.fetch
test.afterEach(() => { globalThis.fetch = originalFetch })

test('assistant forwards the question, history and cancellation signal and accepts real RAG results', async () => {
  const signal = new AbortController().signal
  const history = [{ role: 'user', content: '前文' }]
  const result = { answer: '逆矩阵回答', recommendations: [{ segment_id: 's1' }] }
  globalThis.fetch = async (path, options) => {
    assert.equal(path, '/api/assistant/ask')
    assert.equal(options.signal, signal)
    assert.equal(options.cache, 'no-store')
    assert.deepEqual(JSON.parse(options.body), { question: '求逆矩阵', history })
    return { ok: true, json: async () => result }
  }
  assert.deepEqual(await askAssistant('求逆矩阵', history, signal), result)
})

test('model, authentication and request-source errors retain the server explanation', async () => {
  for (const payload of [
    { detail: '子问题拆分阶段失败：百炼调用失败（HTTP 401）' },
    { message: '请求来源无效' },
    { message: '登录状态已失效' },
  ]) {
    globalThis.fetch = async () => ({ ok: false, status: 403, json: async () => payload })
    await assert.rejects(askAssistant('问题', []), { message: payload.detail || payload.message })
  }
})

test('malformed successful JSON is a format error and HTTP failures preserve their status', async () => {
  globalThis.fetch = async () => ({ ok: true, json: async () => null })
  await assert.rejects(askAssistant('问题', []), /回答格式异常/)
  globalThis.fetch = async () => ({ ok: false, status: 502, json: async () => { throw new Error('not JSON') } })
  await assert.rejects(askAssistant('问题', []), /HTTP 502/)
})
