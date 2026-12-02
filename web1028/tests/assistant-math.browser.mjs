import assert from 'node:assert/strict'
import { createRequire } from 'node:module'
import fs from 'node:fs/promises'
import { answerTokens } from '../src/modules/assistant/answerTokens.js'
const { chromium } = createRequire(import.meta.url)(process.env.PLAYWRIGHT_MODULE || 'playwright')
const base = 'http://127.0.0.1:8037'
const browser = await chromium.launch({ channel: 'msedge', headless: true })
const page = await browser.newPage({ viewport: { width: 1440, height: 1000 } })
const errors = [], failedFonts = []
page.on('pageerror', error => errors.push(error.message))
page.on('response', response => { if (/KaTeX.*\.(woff2?|ttf)/.test(response.url()) && !response.ok()) failedFonts.push(response.url()) })
let sample
try { sample = JSON.parse(await fs.readFile('../.runtime/qa/assistant-math/original.json', 'utf8')) }
catch { sample = { messages: [{ role: 'user', content: '求逆矩阵的原理？' }, { role: 'assistant', content: String.raw`行内 $A^{-1}$，$$\left[\begin{array}{cc|cc}1&2&1&0\\0&1&0&1\end{array}\right]$$` }] } }
const answer = sample.messages.find(message => message.role === 'assistant').content
const countMath = tokens => tokens.reduce((sum, token) => sum + (token.type === 'math' ? 1 : token.children ? countMath(token.children) : 0), 0)
const expected = countMath(answerTokens(answer))
const longFormula = '$$' + Array.from({ length: 50 }, (_, i) => `x_{${i}}`).join('+') + '$$'
const checks = '\n\n`$code$`\n```latex\n$$codeblock$$\n```\n$$\\notARealCommand{x}$$\n<img src=x onerror=alert(1)>\n' + longFormula
try {
  assert.equal((await page.request.post(base + '/api/auth/login', { data: { username: 'student', password: 'Student123!', role: 'student' } })).status(), 200)
  await page.addInitScript(({ messages, checks }) => {
    const chat = { id: 'math', title: '求逆矩阵公式验证', updated: Date.now(), messages: messages.map((m, i) => ({ ...m, id: String(i) })) }
    chat.messages.push({ id: 'edge', role: 'assistant', content: checks })
    localStorage.setItem('zhixue.assistant.conversations.v1:demo-student', JSON.stringify({ activeId: 'math', conversations: [chat] }))
  }, { messages: sample.messages, checks })
  await page.goto(base + '/#/student/assistant')
  await page.locator('.katex').first().waitFor()
  assert.equal(await page.locator('.answer-text .katex').count(), expected + 1)
  assert.equal(await page.locator('.answer-text pre .katex').count(), 0)
  assert.equal(await page.locator('.answer-text img').count(), 0)
  await page.getByText('$$\\notARealCommand{x}$$', { exact: false }).waitFor()
  await page.evaluate(() => document.fonts.ready)
  await page.locator('.messages-pane').evaluate(element => { element.scrollTop = 650 })
  await fs.mkdir('../.runtime/qa/assistant-math', { recursive: true })
  await page.screenshot({ path: '../.runtime/qa/assistant-math/desktop.png', animations: 'disabled' })
  await page.setViewportSize({ width: 390, height: 844 })
  await page.locator('.math-display').last().scrollIntoViewIfNeeded()
  assert.equal(await page.evaluate(() => document.documentElement.scrollWidth <= innerWidth), true)
  const wide = await page.locator('.math-display').last().evaluate(element => element.scrollWidth > element.clientWidth)
  assert.equal(wide, true)
  await page.screenshot({ path: '../.runtime/qa/assistant-math/mobile.png', animations: 'disabled' })
  assert.deepEqual(errors, []); assert.deepEqual(failedFonts, [])
  console.log(`PASS: ${expected} formulas from answer, bundled fonts, code/HTML safety, fallback and mobile scrolling; no model calls`)
} finally {
  await page.request.post(base + '/fixture-stop').catch(() => {})
  await browser.close()
}
