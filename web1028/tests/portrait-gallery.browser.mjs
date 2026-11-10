import assert from 'node:assert/strict'
import { createRequire } from 'node:module'
import { fileURLToPath } from 'node:url'
import { readFile } from 'node:fs/promises'
const require = createRequire(import.meta.url)
const { chromium } = require(process.env.PLAYWRIGHT_MODULE || 'playwright')
const directory = new URL('../../docs/zrj/画像雷达图1109/', import.meta.url)
const browser = await chromium.launch({ channel: 'msedge', headless: true })
try {
  const page = await browser.newPage({ viewport: { width: 1440, height: 1000 }, acceptDownloads: true })
  const errors = []; page.on('pageerror', e => errors.push(e.message))
  await page.goto(new URL('index.html', directory).href)
  const names = ['完整示例', '部分数据示例', '当前缺失态']
  for (let i = 0; i < names.length; i++) {
    await page.getByRole('button', { name: names[i], exact: true }).click()
    assert.equal(await page.locator('[data-radar-area]').count(), i === 0 ? 1 : 0)
    assert.equal(await page.locator('[data-score]').count(), [5, 2, 0][i])
    const event = page.waitForEvent('download')
    await page.getByRole('button', { name: '导出 PNG（2 倍）', exact: true }).click()
    const download = await event
    const destination = fileURLToPath(new URL(names[i] + '.png', directory))
    await download.saveAs(destination)
    const png = await readFile(destination)
    assert.equal(png.readUInt32BE(16), 1440)
    assert.equal(png.readUInt32BE(20), 1080)
    const svg = page.waitForEvent('download')
    await page.getByRole('button', { name: '导出 SVG', exact: true }).click()
    assert.equal((await svg).suggestedFilename(), names[i] + '.svg')
  }
  await page.getByRole('button', { name: names[0], exact: true }).click()
  await page.screenshot({ path: fileURLToPath(new URL('../../.runtime/qa/portrait-gallery.png', import.meta.url)), fullPage: true })
  await page.setViewportSize({ width: 390, height: 844 })
  assert.ok(await page.evaluate(() => document.documentElement.scrollWidth <= innerWidth))
  assert.deepEqual(errors, [])
  console.log('PASS file:// gallery: full/partial/empty semantics; SVG downloads; 1440x1080 PNG exports; mobile overflow; no page errors.')
} finally { await browser.close() }
