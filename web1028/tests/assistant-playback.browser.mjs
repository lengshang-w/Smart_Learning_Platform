import assert from 'node:assert/strict'
import { createRequire } from 'node:module'
import fs from 'node:fs/promises'
const { chromium } = createRequire(import.meta.url)(process.env.PLAYWRIGHT_MODULE || 'playwright')
const browser = await chromium.launch({ channel: 'msedge', headless: true })
const base = 'http://127.0.0.1:8041'
const page = await browser.newPage({ viewport: { width: 1440, height: 1000 } })
const errors = [], playbackRequests = []
page.on('pageerror', error => errors.push(error.message))
page.on('request', request => { if (request.url().includes('/playback')) playbackRequests.push(request.url()) })
try {
  const response = await page.request.post(base + '/api/auth/login', { data: { username: 'student', password: 'Student123!', role: 'student' } })
  assert.equal(response.status(), 200)
  const { resource } = await (await page.request.get(base + '/fixture-info')).json()
  await page.addInitScript(resource => {
    localStorage.setItem('zhixue.assistant.conversations.v1:demo-student', JSON.stringify({ activeId: 'qa', conversations: [{
      id: 'qa', title: '助手推荐播放验证', updated: Date.now(), messages: [
        { id: 'user', role: 'user', content: '推荐相关讲解。' },
        { id: 'answer', role: 'assistant', content: '这是测试推荐。', recommendations: [{ ...resource, reason: '核对片段跳转。' }] },
      ],
    }] }))
  }, resource)
  await page.goto(base + '/#/student/assistant')
  const link = page.getByRole('link', { name: `播放片段：${resource.title}`, exact: true })
  await link.waitFor()
  const href = await link.getAttribute('href')
  assert.ok(href.includes(`segmentId=${resource.segment_id}`))
  assert.ok(href.includes('source=assistant'))
  assert.equal(href.includes('startMs'), false)
  await fs.mkdir('../.runtime/qa/assistant-playback', { recursive: true })
  await page.screenshot({ path: '../.runtime/qa/assistant-playback/recommendation.png', animations: 'disabled' })
  await link.click()
  await page.waitForURL(/\/student\/player\?/)
  await page.waitForFunction(() => {
    const video = document.querySelector('video')
    return video && video.readyState >= 1 && Math.abs(video.currentTime - 2) < 0.15
  })
  assert.ok(playbackRequests.some(url => url.includes(`/api/segments/${resource.segment_id}/playback`)))
  const video = page.locator('video')
  await video.evaluate(element => { element.muted = true; return element.play() })
  await page.waitForFunction(() => {
    const video = document.querySelector('video')
    return video && !video.paused && video.currentTime > 2.5
  })
  await video.evaluate(element => element.pause())
  await page.goBack()
  await link.waitFor()
  await page.setViewportSize({ width: 390, height: 844 })
  await page.getByRole('navigation', { name: '模块导航' }).getByRole('link').first().waitFor({ state: 'visible' })
  await link.scrollIntoViewIfNeeded()
  assert.equal(await link.isVisible(), true)
  assert.equal(await page.evaluate(() => document.documentElement.scrollWidth <= innerWidth), true)
  await page.screenshot({ path: '../.runtime/qa/assistant-playback/mobile.png', animations: 'disabled' })
  assert.deepEqual(errors, [])
  console.log('PASS: assistant recommendation → segment route/API → seek to 2s → playable media; history retained; mobile link visible')
} finally {
  await page.request.post(base + '/fixture-stop').catch(() => {})
  await browser.close()
}
