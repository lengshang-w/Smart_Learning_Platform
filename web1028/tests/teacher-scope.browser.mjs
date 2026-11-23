import assert from 'node:assert/strict'
import { createRequire } from 'node:module'
const { chromium } = createRequire(import.meta.url)(process.env.PLAYWRIGHT_MODULE || 'playwright')
const browser = await chromium.launch({ channel: 'msedge', headless: false })
const base = 'http://127.0.0.1:8033'
try {
  const page = await browser.newPage()
  const errors = []
  page.on('pageerror', e => errors.push(e.message))
  assert.equal((await page.request.post(base + '/api/auth/login', { data: {
    username: 'teacher', password: 'Teacher123!', role: 'teacher',
  }})).status(), 200)
  await page.goto(base + '/#/teacher/results')
  const link = page.getByRole('link', { name: '查看画像与证据', exact: true })
  await link.waitFor()
  assert.equal(await link.count(), 1)
  assert.equal(await page.locator('tbody').getByText('outside-student').count(), 0)
  await link.click()
  await page.locator('.dimension-grid').waitFor()
  assert.equal(await page.locator('.dimension-grid .dimension').count(), 5)
  assert.notEqual(await page.locator('.dimension-grid').evaluate(el => getComputedStyle(el).display), 'none')
  assert.equal((await page.request.get(base + '/api/teacher/students/outside-student/portrait')).status(), 404)
  const courses = await (await page.request.get(base + '/api/teacher/courses')).json()
  assert.equal((await page.request.post(base + '/api/teacher/courses/' + courses.items[0].courseId + '/members/demo-student/remove', {
    data: { revision: 1 },
  })).status(), 200)
  await page.getByRole('button', { name: '刷新数据', exact: true }).click()
  await page.getByRole('alert').filter({ hasText: '学生不存在或已不在您有权查看的课程成员中' }).waitFor()
  assert.equal(await page.locator('.dimension-grid').count(), 0)
  await page.getByRole('link', { name: '返回学生列表', exact: true }).click()
  await page.getByText('您的课程中暂无有效学生成员。', { exact: true }).waitFor()
  await page.setViewportSize({ width: 390, height: 844 })
  assert.equal(await page.evaluate(() => document.documentElement.scrollWidth <= innerWidth), true)
  assert.deepEqual(errors, [])
  console.log('PASS Edge HTTP: scoped roster, full five-axis portrait, foreign student denied, revoked access clears old view, empty roster')
} finally {
  await browser.close()
}
