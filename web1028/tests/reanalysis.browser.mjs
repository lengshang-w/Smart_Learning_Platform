import assert from 'node:assert/strict'
import { createRequire } from 'node:module'
import fs from 'node:fs/promises'
const { chromium } = createRequire(import.meta.url)(process.env.PLAYWRIGHT_MODULE || 'playwright')
const browser = await chromium.launch({ channel: 'msedge', headless: true })
const base = 'http://127.0.0.1:8038'
const page = await browser.newPage({ viewport: { width: 1440, height: 1000 } })
const errors = []
page.on('pageerror', error => errors.push(error.message))
await page.route('https://example.invalid/**', route => route.abort())
try {
  const login = await page.request.post(base + '/api/auth/login', { data: { username: 'teacher', password: 'Teacher123!', role: 'teacher' } })
  assert.equal(login.status(), 200)
  const info = await (await page.request.get(base + '/fixture-info')).json()
  await page.goto(base + '/#/teacher/video-intake')
  await page.getByRole('combobox').selectOption(info.categoryId)
  await page.getByRole('button', { name: '播放核对与审核', exact: true }).click()
  await page.getByRole('button', { name: '重新理解', exact: true }).click()
  const dialog = page.getByRole('dialog', { name: '重新理解设置', exact: true })
  await dialog.getByLabel('选择子集', { exact: true }).check()
  await dialog.getByRole('button', { name: '确认并重新理解', exact: true }).click()
  await dialog.getByRole('alert').filter({ hasText: '请至少选择一个知识点' }).waitFor()
  const checkboxes = dialog.locator('.point-list input[type=checkbox]')
  await checkboxes.first().check()
  await dialog.getByRole('textbox', { name: '教师附加要求', exact: false }).fill('重点说明逆矩阵存在的条件。')
  // Another teacher changes the candidate revision after the dialog was opened.
  await page.request.post(base + '/fixture-revision')
  await dialog.getByRole('button', { name: '确认并重新理解', exact: true }).click()
  await dialog.getByRole('alert').filter({ hasText: '请检查选择后再次确认提交' }).waitFor()
  await fs.mkdir('../.runtime/qa/reanalysis', { recursive: true })
  await page.screenshot({ path: '../.runtime/qa/reanalysis/desktop.png', animations: 'disabled' })
  await page.setViewportSize({ width: 390, height: 844 })
  assert.equal(await dialog.evaluate(element => element.getBoundingClientRect().width <= innerWidth), true)
  await page.screenshot({ path: '../.runtime/qa/reanalysis/mobile.png', animations: 'disabled' })
  await dialog.getByRole('button', { name: '确认并重新理解', exact: true }).click()
  await dialog.waitFor({ state: 'detached' })
  const snapshot = await (await page.request.get(base + '/fixture-snapshot')).json()
  assert.equal(snapshot.additional_requirements, '重点说明逆矩阵存在的条件。')
  assert.deepEqual(snapshot.knowledge_candidates, [{ candidate_id: info.points[0].point_id, name: info.points[0].name }])
  assert.match(snapshot.prompt, /不得改变事实依据、全片分析范围/)
  assert.equal(errors.length, 0, errors.join('\n'))
  console.log('PASS: latest candidates, subset validation, revision conflict, desktop/mobile, frozen snapshot; no real model calls')
} finally {
  await page.request.post(base + '/fixture-stop').catch(() => {})
  await browser.close()
}
