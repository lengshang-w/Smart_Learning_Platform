import test from 'node:test'
import assert from 'node:assert/strict'
import { readFileSync } from 'node:fs'
import vm from 'node:vm'
import { ref } from 'vue'

const component = readFileSync(new URL('../src/modules/resources/components/VideoResourcePicker.vue', import.meta.url), 'utf8')
const setup = component.match(/<script setup>([\s\S]*?)<\/script>/)[1].replace(/^import .*$/gm, '')
const video = { videoId: 'published-video', resultId: 'published-result', title: '逆矩阵', durationMs: 60000,
  reviewStatus: 'published', knowledgePoints: ['逆矩阵的定义'] }
function harness(fetcher, timers = {}) {
  const events = [], requests = [], props = { modelValue: true }
  const context = vm.createContext({ ref, URLSearchParams, AbortController, setTimeout, clearTimeout, ...timers, nextTick: async () => {},
    defineProps: () => props, defineEmits: () => (...args) => events.push(args),
    watch: () => {}, onMounted: () => {}, onBeforeUnmount: () => {},
    fetch: async (url, options) => {
      requests.push({ url, options })
      return fetcher ? fetcher(url, options) : { ok: true, json: async () => ({ total: 21, items: [video] }) }
    } })
  vm.runInContext(setup + '\nglobalThis.picker = { dialog, keyword, page, items, total, selected, loading, error, load, search, movePage, choose, confirm, close, syncVisibility }', context)
  context.picker.dialog.value = { open: false, showModal() { this.open = true }, close() { this.open = false } }
  return { picker: context.picker, events, requests, props }
}

test('name search resets pagination and uses only published-videos GET', async () => {
  const { picker, requests } = harness()
  picker.page.value = 3; picker.keyword.value = '  逆矩阵  '
  await picker.search()
  const query = new URL(requests[0].url, 'http://localhost').searchParams
  assert.equal(query.get('keyword'), '逆矩阵')
  assert.equal(query.get('page'), '1'); assert.equal(query.get('pageSize'), '10')
  await picker.movePage(1)
  assert.equal(new URL(requests[1].url, 'http://localhost').searchParams.get('page'), '2')
  assert.ok(requests.every(request => !request.options.method))
})

test('confirmation returns a selected resource without persisting any binding', async () => {
  const { picker, requests, events } = harness()
  picker.confirm(); assert.equal(events.length, 0)
  await picker.load(); picker.choose(picker.items.value[0]); picker.confirm()
  const result = events.find(event => event[0] === 'confirm')[1]
  assert.equal(result.videoId, video.videoId)
  assert.notEqual(result.knowledgePoints, video.knowledgePoints)
  assert.equal(requests.length, 1)
  assert.equal(events.at(-1)[0], 'update:modelValue'); assert.equal(events.at(-1)[1], false)
})

test('failed load clears stale rows and prevents confirming an older selection', async () => {
  const { picker, events } = harness(async () => ({ ok: false, json: async () => ({ message: '后端暂不可用' }) }))
  picker.items.value = [video]; picker.choose(video)
  await picker.load(); picker.confirm()
  assert.equal(picker.items.value.length, 0)
  assert.equal(picker.error.value, '后端暂不可用')
  assert.equal(events.length, 0)
})

test('selection tolerates older running backend without optional knowledge metadata', async () => {
  const { picker, events } = harness()
  picker.choose({ videoId: 'old-video', title: '旧服务响应', durationMs: 60000 })
  picker.confirm()
  assert.equal(events[0][1].videoId, 'old-video')
  assert.equal(events[0][1].knowledgePoints.length, 0)
})

test('late search responses cannot replace results from a newer request', async () => {
  let release
  let count = 0
  const { picker } = harness(async () => {
    if (++count === 1) return new Promise(resolve => { release = resolve })
    return { ok: true, json: async () => ({ total: 0, items: [] }) }
  })
  const old = picker.load()
  await picker.search()
  release({ ok: true, json: async () => ({ total: 1, items: [video] }) })
  await old
  assert.equal(picker.total.value, 0); assert.equal(picker.items.value.length, 0)
})

test('timeout ends loading and provides a retry message', async () => {
  let timeout
  const { picker } = harness(async (_, options) => new Promise((resolve, reject) => {
    options.signal.addEventListener('abort', () => reject(new DOMException('Aborted', 'AbortError')))
  }), { setTimeout: callback => { timeout = callback; return 1 }, clearTimeout: () => {} })
  const pending = picker.load(); timeout(); await pending
  assert.equal(picker.loading.value, false)
  assert.match(picker.error.value, /读取超时/)
})

test('malformed successful response is shown as an error rather than stale results', async () => {
  const { picker } = harness(async () => ({ ok: true, json: async () => ({ unexpected: true }) }))
  await picker.load()
  assert.match(picker.error.value, /响应格式异常/)
  assert.equal(picker.items.value.length, 0)
})

test('closing and reopening clears prior selection and cancels previous requests', async () => {
  const { picker, requests, props } = harness()
  await picker.syncVisibility(true)
  picker.choose(video); picker.close()
  assert.equal(requests[0].options.signal.aborted, true)
  props.modelValue = false; await picker.syncVisibility(false)
  props.modelValue = true; await picker.syncVisibility(true)
  assert.equal(picker.selected.value, null)
  assert.equal(picker.dialog.value.open, true)
})
