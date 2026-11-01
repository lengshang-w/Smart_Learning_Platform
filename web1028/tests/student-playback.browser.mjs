// Optional HTTP browser integration test. Requires running Python + built Vue,
// Playwright, an installed Edge, and backend/tests/fixtures/generate_player_video.py.
// Authentication and 404 use the real backend. Success media uses explicit browser fixtures, NOT OSS.
import assert from 'node:assert/strict'
import { createRequire } from 'node:module'
import { readFile, mkdir } from 'node:fs/promises'
import { fileURLToPath } from 'node:url'
const require = createRequire(import.meta.url)
const { chromium } = require(process.env.PLAYWRIGHT_MODULE || 'playwright')
const base = process.env.PLAYER_BASE_URL || 'http://127.0.0.1:8000'
const output = fileURLToPath(new URL('../../.runtime/qa/', import.meta.url))
await mkdir(output, { recursive: true })
const media = await readFile(new URL('../../.runtime/qa/student-playback.mp4', import.meta.url))
const browser = await chromium.launch({ channel: process.env.PLAYER_BROWSER || 'msedge', headless: true })
const context = await browser.newContext({ viewport: { width: 1440, height: 1000 } })
const page = await context.newPage()
await page.addInitScript(() => {
  window.mediaEvents = []
  for (const name of ['loadedmetadata','seeking','seeked','canplay','error']) document.addEventListener(name, event => {
    if (event.target instanceof HTMLVideoElement) window.mediaEvents.push({name, time:event.target.currentTime, seekable:Array.from({length:event.target.seekable.length},(_,i)=>[event.target.seekable.start(i),event.target.seekable.end(i)])})
  },true)
})
const errors = [], requests = []
page.on('pageerror', error => errors.push(error.message))
page.on('request', request => { if (new URL(request.url()).pathname.startsWith('/api/')) requests.push(request) })
const poll = (fn, arg) => page.waitForFunction(fn, arg, { timeout: 10000 })
let reads = 0, mode = 'success'
const payload = segment => ({ ok: true, reviewStatus: 'published', videoId: 'browser-video', segmentId: segment ? 'browser-segment' : null,
  title: segment ? '浏览器测试片段' : '浏览器测试视频', videoTitle: '本地测试素材', startMs: segment ? 2000 : 0,
  endMs: segment ? 4000 : 12000, durationMs: segment ? 2000 : 12000, videoDurationMs: 12000,
  playUrl: `${base}/__player_qa__/video.mp4`, expiresAt: '2099-01-01T00:00:00Z',
  summary: '仅用于自动验证的样例，不是正式发布资源。', knowledgePoints: ['测试知识点'], teachingRoles: ['演示'], presentationModes: ['视频'] })
try {
  await page.goto(`${base}/#/student/player`)
  await page.getByLabel('账号', { exact: true }).fill('student')
  await page.getByLabel('密码', { exact: true }).fill('Student123!')
  await page.getByRole('button', { name: '登录学生端' }).click()
  await page.getByRole('heading', { name: '选择一段内容开始观看' }).waitFor()
  // A real unavailable ID must not create a mock player.
  await page.goto(`${base}/#/student/player?videoId=browser-missing-resource`)
  await page.getByText('视频或片段不存在，或尚未正式发布。', { exact: true }).waitFor()
  assert.equal(await page.locator('video').count(), 0)

  await page.route('**/__player_qa__/video.mp4', route => {
    const range = /bytes=(\d+)-(\d*)/.exec(route.request().headers().range || '')
    const start = range ? Number(range[1]) : 0, end = range?.[2] ? Math.min(Number(range[2]),media.length-1) : media.length-1
    return route.fulfill({status:range ? 206 : 200,contentType:'video/mp4',body:media.subarray(start,end+1),
      headers:{'Accept-Ranges':'bytes','Content-Length':String(end-start+1),...(range ? {'Content-Range':`bytes ${start}-${end}/${media.length}`} : {})}})
  })
  for (const [kind, id] of [['videos', 'browser-video'], ['segments', 'browser-segment']]) {
    await page.route(`**/api/${kind}/${id}/playback`, async route => {
      reads++
      if (mode === 'unavailable') return route.fulfill({status:503,json:{code:'URL_UNAVAILABLE'}})
      if (mode === 'expired-session') return route.fulfill({status:401,json:{detail:'Expired'}})
      await route.fulfill({ status: 200, json: payload(kind === 'segments') })
    })
  }
  await page.goto(`${base}/#/student/player?segmentId=browser-segment&source=assistant`)
  await poll(() => { const v=document.querySelector('video');return v?.readyState>=1 && Math.abs(v.currentTime-2)<0.3 })
  const styles = await page.locator('video').evaluate(v => ({ display:getComputedStyle(v).display, width:v.getBoundingClientRect().width, controls:v.controls, duration:v.duration }))
  assert.notEqual(styles.display,'none');assert.ok(styles.width>500);assert.equal(styles.controls,true);assert.ok(Math.abs(styles.duration-12)<0.1)
  const before = reads
  await page.locator('video').evaluate(v => v.play())
  await poll(() => document.querySelector('video').currentTime > 4.2)
  await page.getByText('本片段已结束', { exact:true }).waitFor()
  assert.equal(await page.locator('video').evaluate(v=>v.paused),false)
  assert.equal(reads,before)
  await page.getByRole('button',{name:'继续观看原视频',exact:true}).click()
  assert.equal(await page.getByText('本片段已结束',{exact:true}).count(),0)
  await page.locator('video').evaluate(v=>{v.pause();v.currentTime=7.25})
  await poll(() => Math.abs(document.querySelector('video').currentTime-7.25)<0.1)
  await page.getByRole('button',{name:'刷新播放地址',exact:true}).click()
  await poll(() => {const v=document.querySelector('video');return v?.readyState>=1 && Math.abs(v.currentTime-7.25)<0.2})
  assert.equal(reads,before+1)
  // Retry after losing a signed-URL request must not lose the original position.
  mode='unavailable'
  await page.getByRole('button',{name:'刷新播放地址',exact:true}).click()
  await page.getByText('暂时无法获取播放地址，请稍后重试。',{exact:true}).waitFor()
  mode='success'
  await page.getByRole('button',{name:'重试',exact:true}).click()
  await poll(() => {const v=document.querySelector('video');return v?.readyState>=1 && Math.abs(v.currentTime-7.25)<0.2})
  await page.getByRole('button',{name:'回到片段起点',exact:true}).click()
  await poll(() => Math.abs(document.querySelector('video').currentTime-2)<0.2)
  await page.reload()
  await poll(() => {const v=document.querySelector('video');return v?.readyState>=1 && Math.abs(v.currentTime-2)<0.2})
  await page.screenshot({path:output+'/student-player-desktop.png',fullPage:true})
  await page.setViewportSize({width:1024,height:900})
  assert.equal(await page.evaluate(()=>document.documentElement.scrollWidth<=window.innerWidth),true)
  await page.screenshot({path:output+'/student-player-1024.png',fullPage:true})
  mode='expired-session'
  await page.getByRole('button',{name:'刷新播放地址',exact:true}).click()
  await page.getByRole('link',{name:'前往登录',exact:true}).waitFor()
  mode='success'
  await page.goto(`${base}/#/student/player?videoId=browser-video&source=assistant`)
  await poll(() => {const v=document.querySelector('video');return v?.readyState>=1 && v.currentTime<0.2})
  await page.goto(`${base}/#/student/player?videoId=browser-video&segmentId=browser-segment`)
  await page.getByText('请只提供视频编号或片段编号中的一个。',{exact:true}).waitFor()
  assert.equal(await page.locator('video').count(),0)
  assert.equal(await page.getByRole('button',{name:'重试',exact:true}).count(),0)
  assert.equal(requests.filter(r=>r.method()!=='GET' && !new URL(r.url()).pathname.startsWith('/api/auth/')).length,0)
  assert.deepEqual(errors,[])
  console.log('PASS: real login/404; fixture video decoding, clip seek/end, URL refresh/retry, reload, responsive CSS, session error, no evidence writes.')
  console.log('Browser success responses use explicit fixtures; no real OSS delivery was tested.')
} catch (error) {
  console.error(await page.evaluate(() => {
    const v = document.querySelector('video')
    return { text: document.body.innerText.slice(-2500), events:window.mediaEvents, video: v && { readyState:v.readyState, time:v.currentTime, duration:v.duration, error:v.error?.code } }
  }))
  console.error('Page errors:', errors)
  await page.screenshot({path:output+'/student-player-failure.png',fullPage:true})
  throw error
} finally { await browser.close() }
