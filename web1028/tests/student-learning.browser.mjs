// Real HTTP + SQLite on isolated fixture server (backend/tests/fixtures/serve_learning_browser.py).
// Video bytes and C analysis are fixtures; learning APIs are never intercepted except offline failure.
import assert from 'node:assert/strict'
import { createRequire } from 'node:module'
import { fileURLToPath } from 'node:url'
const require = createRequire(import.meta.url)
const { chromium } = require(process.env.PLAYWRIGHT_MODULE || 'playwright')
const base = 'http://127.0.0.1:8001', output = fileURLToPath(new URL('../../.runtime/qa/', import.meta.url))
const browser = await chromium.launch({ channel: 'msedge', headless: true })
const context = await browser.newContext({ viewport: { width: 1440, height: 1000 } })
const page = await context.newPage(), errors = []
page.on('pageerror', e => errors.push(e.message))
const get = async path => { const response = await context.request.get(base + path); assert.equal(response.status(), 200); return response.json() }
const waitVideo = () => page.waitForFunction(() => document.querySelector('video')?.readyState >= 2)
async function until(check, message) {
  const deadline = Date.now() + 22000
  while (Date.now() < deadline) { if (await check()) return; await new Promise(r => setTimeout(r, 250)) }
  throw new Error(message)
}
try {
  await page.goto(`${base}/#/student/player?videoId=demo-video-001`)
  await page.getByLabel('账号', { exact: true }).fill('student')
  await page.getByLabel('密码', { exact: true }).fill('Student123!')
  await page.getByRole('button', { name: '登录学生端' }).click()
  await waitVideo(); await page.getByText('学习留痕已开启', { exact: true }).waitFor()
  assert.equal((await get('/api/student/home')).stats.evidenceCount, 0)
  await page.locator('video').evaluate(v => { v.loop = true; v.playbackRate = 0.5; return v.play() })
  await until(async () => (await get('/api/student/home')).stats.studyDurationMs >= 10000, '15-second heartbeat not persisted')
  assert.ok((await get('/api/student/evidence')).items.some(item => item.kind === 'heartbeat'))
  await page.locator('video').evaluate(v => v.pause())
  await until(async () => await page.getByText('学习记录已保存', { exact: true }).count() === 1, 'pause not saved')
  const beforePause = (await get('/api/student/home')).stats.studyDurationMs
  await page.waitForTimeout(2200)
  assert.equal((await get('/api/student/home')).stats.studyDurationMs, beforePause)
  // Seeking restores a position but must not add viewing time.
  await page.locator('video').evaluate(v => { v.currentTime = 7.25 })
  await until(async () => Math.abs((await get('/api/student/progress/demo-video-001')).progress.positionMs - 7250) < 200, 'seek checkpoint missing')
  assert.equal((await get('/api/student/home')).stats.studyDurationMs, beforePause)
  await page.reload(); await waitVideo()
  assert.ok(Math.abs(await page.locator('video').evaluate(v => v.currentTime) - 7.25) < .2)
  // Fail a write, keep immutable queue across refresh, and retry it against the real service.
  await page.route('**/api/evidence', route => route.abort('failed'))
  await page.locator('video').evaluate(v => v.play())
  await page.waitForTimeout(1600); await page.locator('video').evaluate(v => v.pause())
  await page.getByRole('button', { name: '重试保存' }).waitFor()
  const pending = await page.evaluate(() => JSON.parse(sessionStorage.getItem('learning-outbox-v1:demo-student')))
  assert.ok(pending.length > 0)
  await page.unroute('**/api/evidence')
  await page.reload(); await waitVideo()
  const saved = await get(`/api/student/evidence/${pending[0].packet.eventId}`)
  assert.equal(saved.eventId, pending[0].packet.eventId)
  await page.getByRole('button', { name: '标记本视频已完成', exact: true }).click()
  await page.getByRole('button', { name: '已标记完成', exact: true }).waitFor()
  const home = await get('/api/student/home')
  assert.equal(home.stats.completedVideoCount, 1)
  assert.equal(home.completion.value, null)
  const beforeAssistant = (await get('/api/student/evidence')).total
  await page.goto(`${base}/#/student/player?videoId=demo-video-001&source=assistant`)
  await page.getByText('助手来源：本周不计入学习画像和课程统计。', { exact: false }).waitFor()
  await waitVideo(); assert.ok(await page.locator('video').evaluate(v => v.currentTime) < .2)
  await page.locator('video').evaluate(v => v.play()); await page.waitForTimeout(1300)
  await page.goto(`${base}/#/student/home`)
  await page.getByRole('heading', { name: '继续你的学习' }).waitFor()
  assert.equal((await get('/api/student/evidence')).total, beforeAssistant)
  await page.getByRole('link', { name: '继续学习', exact: true }).waitFor()
  await page.screenshot({ path: output + '/learning-home.png', fullPage: true })
  await page.goto(`${base}/#/student/student-twin`)
  await page.getByText('让每一项判断都有依据', { exact: true }).waitFor()
  assert.match(await page.locator('[data-dimension="knowledge"]').innerText(), /数据不足/)
  assert.match(await page.locator('[data-dimension="engagement"]').innerText(), /每日目标 30/)
  await page.getByRole('button', { name: '查看证据', exact: true }).first().click()
  await page.getByLabel('证据详情').waitFor()
  assert.notEqual(await page.getByLabel('证据详情').evaluate(el => getComputedStyle(el).display), 'none')
  await page.screenshot({ path: output + '/learning-portrait.png', fullPage: true })
  await page.setViewportSize({ width: 1024, height: 900 })
  assert.equal(await page.evaluate(() => document.documentElement.scrollWidth <= innerWidth), true)
  await page.screenshot({ path: output + '/learning-portrait-1024.png', fullPage: true })
  const own = await get('/api/student/student-twin')
  await context.request.post(base + '/api/auth/logout', { data: {} })
  const login = await context.request.post(base + '/api/auth/login', { data: { username: 'teacher', password: 'Teacher123!', role: 'teacher' } })
  assert.equal(login.status(), 200)
  await page.goto(`${base}/#/teacher/results`)
  await page.getByRole('link', { name: '查看画像与证据', exact: true }).click()
  await page.getByText('让每一项判断都有依据', { exact: true }).waitFor()
  assert.deepEqual(await get('/api/teacher/students/demo-student/portrait'), own)
  const teacherEvidence = await get(`/api/teacher/students/demo-student/evidence/${saved.eventId}`)
  assert.deepEqual(teacherEvidence, saved)
  await page.screenshot({ path: output + '/learning-teacher.png', fullPage: true })
  assert.deepEqual(errors, [])
  console.log('PASS real HTTP/SQLite: heartbeat, pause/seek exclusion, reload resume, failed-write replay, explicit completion, assistant exclusion, home, portrait/evidence, teacher parity, computed CSS and 1024px layout.')
  console.log('Fixture media/C analysis only; no real OSS delivery or B bindings tested in browser.')
} catch (error) {
  console.error(await page.locator('body').innerText())
  await page.screenshot({ path: output + '/learning-failure.png', fullPage: true })
  throw error
} finally { await browser.close() }
