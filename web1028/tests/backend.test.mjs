import test from 'node:test'
import assert from 'node:assert/strict'
import { createServer } from 'node:http'
import { handleBackendHealth } from '../server/backend.mjs'

test('Python health proxy forwards real status and reports unavailable backend', async t => {
  const original = process.env.BACKEND_URL
  const upstream = createServer((req, res) => {
    assert.equal(req.url, '/api/health')
    res.writeHead(200, { 'Content-Type': 'application/json' })
    res.end(JSON.stringify({ status: 'ok', database: 'sqlite' }))
  })
  const listen = server => new Promise(resolve => server.listen(0, '127.0.0.1', resolve))
  const close = server => new Promise(resolve => server.close(resolve))
  await listen(upstream)
  process.env.BACKEND_URL = `http://127.0.0.1:${upstream.address().port}`
  const gateway = createServer(async (req, res) => {
    if (await handleBackendHealth(req, res)) return
    res.writeHead(404)
    res.end()
  })
  await listen(gateway)
  t.after(async () => {
    if (original === undefined) delete process.env.BACKEND_URL
    else process.env.BACKEND_URL = original
    await close(gateway)
    if (upstream.listening) await close(upstream)
  })
  const base = `http://127.0.0.1:${gateway.address().port}`
  const response = await fetch(base + '/api/health')
  assert.equal(response.status, 200)
  assert.deepEqual(await response.json(), { status: 'ok', database: 'sqlite' })
  assert.equal((await fetch(base + '/api/videos')).status, 404)
  await close(upstream)
  const unavailable = await fetch(base + '/api/health')
  assert.equal(unavailable.status, 503)
  assert.deepEqual(await unavailable.json(), { detail: 'Python backend unavailable' })
})
