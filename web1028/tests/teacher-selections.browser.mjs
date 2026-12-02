import assert from 'node:assert/strict'
import { createRequire } from 'node:module'
const { chromium } = createRequire(import.meta.url)(process.env.PLAYWRIGHT_MODULE || 'playwright')
const browser = await chromium.launch({ channel: 'msedge', headless: true })
const base = 'http://127.0.0.1:8037'
const page = await browser.newPage()
const errors = []
page.on('pageerror', error => errors.push(error.message))
const titles = { '/teacher/video-intake': '视频理解', '/teacher/document-intake': '上传文档', '/teacher/questions': '新建题目', '/teacher/resources': '正式资源库', '/teacher/courses': '课程组织' }
const goto = async path => {
  await page.goto(base + '/#' + path)
  await page.getByRole('heading', { name: titles[path.split('?')[0]], exact: true }).waitFor()
}
const selected = async (id, index = 0) => {
  await page.waitForFunction(({ id, index }) => document.querySelectorAll('select')[index]?.value === id, { id, index })
}
try {
  assert.equal((await page.request.post(base + '/api/auth/login', { data: { username: 'teacher', password: 'Teacher123!', role: 'teacher' } })).status(), 200)
  const info = await (await page.request.get(base + '/fixture-info')).json()
  for (const path of ['/teacher/video-intake', '/teacher/document-intake', '/teacher/questions', '/teacher/resources']) {
    console.log('Checking', path)
    await goto(path)
    await page.locator('select').first().selectOption(info.categoryId)
    await goto('/teacher/courses')
    await goto(path)
    await selected(info.categoryId)
    await page.reload()
    await selected(info.categoryId)
  }
  await goto('/teacher/courses')
  await page.locator('select').first().selectOption(info.categoryId)
  await page.locator('select').nth(1).selectOption(info.courseId)
  await goto('/teacher/document-intake')
  await goto('/teacher/courses')
  await selected(info.categoryId); await selected(info.courseId, 1)
  await page.reload()
  await selected(info.categoryId); await selected(info.courseId, 1)
  // Switching category must forget the old course and clear a late tree.
  await page.locator('select').first().selectOption('')
  await selected('', 1)
  await page.reload()
  await selected(''); await selected('', 1)
  // Invalid explicit context cannot fall back to a remembered category.
  await goto('/teacher/video-intake?categoryId=not-available')
  await selected('')
  // A removed category in storage is cleared rather than used for requests.
  await page.evaluate(() => {
    const key = Object.keys(sessionStorage).find(key => key.endsWith(':video-intake'))
    sessionStorage.setItem(key, JSON.stringify({ categoryId: 'removed-category' }))
  })
  await goto('/teacher/video-intake')
  await selected('')
  await page.waitForFunction(() => {
    const key = Object.keys(sessionStorage).find(key => key.endsWith(':video-intake'))
    return JSON.parse(sessionStorage.getItem(key)).categoryId === ''
  })
  await goto(`/teacher/document-intake?courseId=${info.courseId}&sectionId=${info.sectionId}&categoryId=not-available`)
  await selected(info.categoryId)
  assert.equal(await page.locator('select').first().isDisabled(), true)
  // The public logout UI must clear selection memory, not other session entries.
  await page.evaluate(() => sessionStorage.setItem('selection-test-unrelated', 'keep'))
  await page.route('**/api/auth/logout', route => route.fulfill({ status: 503, contentType: 'application/json', body: JSON.stringify({ message: 'test unavailable' }) }))
  await page.getByRole('button', { name: '退出登录', exact: true }).click()
  await page.getByRole('alert').filter({ hasText: '退出失败' }).waitFor()
  assert.equal(await page.evaluate(() => Object.keys(sessionStorage).some(key => key.startsWith('teacher-selection:'))), true)
  await page.unroute('**/api/auth/logout')
  await page.getByRole('button', { name: '退出登录', exact: true }).click()
  await page.waitForURL('**/#/login')
  assert.equal(await page.evaluate(() => Object.keys(sessionStorage).some(key => key.startsWith('teacher-selection:'))), false)
  assert.equal(await page.evaluate(() => sessionStorage.getItem('selection-test-unrelated')), 'keep')
  assert.deepEqual(errors, [])
  console.log('PASS: separate pages, navigation, reload, course/category consistency, explicit context priority, logout cleanup')
} finally {
  await page.request.post(base + '/fixture-stop').catch(() => {})
  await browser.close()
}
