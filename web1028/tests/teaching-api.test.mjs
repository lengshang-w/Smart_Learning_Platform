import test from 'node:test'
import assert from 'node:assert/strict'
import { teachingRequest } from '../src/modules/teaching/api.js'

const originalFetch = globalThis.fetch
test.afterEach(() => { globalThis.fetch = originalFetch })

test('GET uses same-origin credentials and no JSON body', async () => {
  let seen
  globalThis.fetch = async (url, options) => { seen = { url, options }; return { ok: true, json: async () => ({ ok: 1 }) } }
  const result = await teachingRequest('/api/teacher/courses')
  assert.equal(seen.url, '/api/teacher/courses')
  assert.equal(seen.options.method, 'GET')
  assert.equal(seen.options.credentials, 'same-origin')
  assert.equal(seen.options.cache, 'no-store')
  assert.equal(seen.options.body, undefined)
  assert.deepEqual(result, { ok: 1 })
})

test('PUT sends JSON body with Content-Type header', async () => {
  let seen
  globalThis.fetch = async (url, options) => { seen = { url, options }; return { ok: true, json: async () => ({ ok: 1 }) } }
  await teachingRequest('/api/teacher/sections/s1/videos', { method: 'PUT', body: { videoIds: ['v1'], requiredVideoIds: [] } })
  assert.equal(seen.options.method, 'PUT')
  assert.equal(seen.options.headers['Content-Type'], 'application/json')
  assert.deepEqual(JSON.parse(seen.options.body), { videoIds: ['v1'], requiredVideoIds: [] })
})

test('error response prefers message then detail and exposes code and status', async () => {
  globalThis.fetch = async () => ({ ok: false, status: 409, json: async () => ({ code: 'RESOURCE_NOT_PUBLISHED', message: '视频尚未正式发布' }) })
  await assert.rejects(() => teachingRequest('/x'), err => err.status === 409 && err.code === 'RESOURCE_NOT_PUBLISHED' && err.message === '视频尚未正式发布')
  globalThis.fetch = async () => ({ ok: false, status: 404, json: async () => ({ detail: '课程不存在' }) })
  await assert.rejects(() => teachingRequest('/x'), err => err.status === 404 && err.message === '课程不存在')
})

test('malformed successful response yields an empty object rather than throwing', async () => {
  globalThis.fetch = async () => ({ ok: true, json: async () => { throw new Error('bad json') } })
  assert.deepEqual(await teachingRequest('/x'), {})
})

test('network failure surfaces a retry hint', async () => {
  globalThis.fetch = async () => { throw new Error('offline') }
  await assert.rejects(() => teachingRequest('/x'), /连接中断/)
})
