import test from 'node:test'
import assert from 'node:assert/strict'
import { createServer } from 'node:http'
import { handleBackendHealth, handleBackendResources } from '../server/backend.mjs'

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

test('Resource proxy streams request body and forwards session cookie; rejects foreign origin', async t => {
  const original = process.env.BACKEND_URL
  const upstream = createServer(async (req, res) => {
    let body = ''
    for await (const chunk of req) body += chunk
    res.writeHead(201, { 'Content-Type': 'application/json' })
    res.end(JSON.stringify({ body, cookie: req.headers.cookie, path: req.url }))
  })
  await new Promise(resolve => upstream.listen(0, '127.0.0.1', resolve))
  process.env.BACKEND_URL = `http://127.0.0.1:${upstream.address().port}`
  const gateway = createServer(async (req, res) => {
    if (await handleBackendResources(req, res)) return
    res.writeHead(404); res.end()
  })
  await new Promise(resolve => gateway.listen(0, '127.0.0.1', resolve))
  t.after(async () => {
    if (original === undefined) delete process.env.BACKEND_URL
    else process.env.BACKEND_URL = original
    await Promise.all([gateway, upstream].map(server => new Promise(resolve => server.close(resolve))))
  })
  const base = `http://127.0.0.1:${gateway.address().port}`
  const response = await fetch(base + '/api/resources/uploads', {
    method: 'POST', headers: { Cookie: 'zhixue_session=test', Origin: base }, body: 'streamed video test',
  })
  assert.equal(response.status, 201)
  assert.deepEqual(await response.json(), { body: 'streamed video test', cookie: 'zhixue_session=test', path: '/api/resources/uploads' })
  for (const path of ['/api/videos/video-1/playback', '/api/segments/segment-1/playback']) {
    const playback = await fetch(base + path, { headers: { Cookie: 'zhixue_session=student-session' } })
    assert.equal(playback.status, 201)
    assert.equal(playback.headers.get('cache-control'), 'no-store')
    assert.deepEqual(await playback.json(), { body: '', cookie: 'zhixue_session=student-session', path })
  }
  assert.equal((await fetch(base + '/api/videos/private-management')).status, 404)
  assert.equal((await fetch(base + '/api/videos/video-1/playback', { method: 'POST' })).status, 404)
  assert.equal((await fetch(base + '/api/resources/uploads', { method: 'POST', headers: { Origin: 'https://other.invalid' } })).status, 403)
  assert.equal((await fetch(base + '/api/resources/uploads', { method: 'POST', headers: { Origin: 'not-a-url' } })).status, 403)
})
