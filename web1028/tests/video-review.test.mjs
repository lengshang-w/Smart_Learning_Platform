import test from 'node:test'
import assert from 'node:assert/strict'
import { readFileSync } from 'node:fs'
import vm from 'node:vm'
import { ref } from 'vue'

// Exercise the component's setup logic with a media-element stub, no network.
const component = readFileSync(new URL('../src/modules/resources/components/VideoReviewPanel.vue', import.meta.url), 'utf8')
const setup = component.match(/<script setup>([\s\S]*?)<\/script>/)[1].replace(/^import .*$/gm, '')
function harness() {
  const requests = [], mounted = []
  const detail = { resultId: 'test-result', videoId: 'test-video', revision: 1, reviewStatus: 'draft', content: { segments: [] } }
  const context = vm.createContext({ ref, defineProps: () => ({ resultId: 'test-result' }),
    defineEmits: () => () => {}, onMounted: callback => mounted.push(callback),
    window: { confirm: () => true },
    fetch: async (url, options) => {
      requests.push({ url, options })
      const data = url.endsWith('/playback') ? { playUrl: 'https://example.invalid/test-video', expiresAt: '2030-01-01' }
        : url.endsWith('/publish') ? {} : detail
      return { ok: true, json: async () => data }
    } })
  vm.runInContext(setup + '\nglobalThis.review = { player, playback, detail, pendingSeekMs, confirmed, notice, selectSegment, seekWhenReady, refreshPlayback, publish }', context)
  return { review: context.review, requests, mounted }
}

test('segment selection waits for metadata then seeks using milliseconds / 1000', () => {
  const { review, requests } = harness()
  review.playback.value = { playUrl: 'existing-url' }
  review.player.value = { readyState: 0, currentTime: 0 }
  review.selectSegment({ startMs: 155920 }, 1)
  assert.equal(review.player.value.currentTime, 0)
  review.player.value.readyState = 1; review.seekWhenReady()
  assert.equal(review.player.value.currentTime, 155.92)
  review.selectSegment({ startMs: 220840 }, 2)
  assert.equal(review.player.value.currentTime, 220.84)
  assert.equal(requests.length, 0, 'segment clicks reuse the current signed URL')
})

test('refreshing playback retains the player position in integer milliseconds', async () => {
  const { review, requests } = harness()
  review.detail.value = { videoId: 'test-video' }
  review.player.value = { readyState: 1, currentTime: 155.9204 }
  await review.refreshPlayback()
  assert.equal(review.pendingSeekMs.value, 155920)
  review.player.value = { readyState: 1, currentTime: 0 }; review.seekWhenReady()
  assert.equal(review.player.value.currentTime, 155.92)
  assert.equal(requests.length, 1)
})

test('initial load fetches existing result and playback without requesting a model', async () => {
  const { review, requests, mounted } = harness()
  await mounted[0]()
  assert.equal(review.detail.value.reviewStatus, 'draft')
  assert.equal(requests.length, 2)
  assert.ok(requests.every(request => !request.options?.method))
})

test('publication requires explicit teacher confirmation', async () => {
  const { review, requests } = harness()
  review.detail.value = { videoId: 'test-video', revision: 1 }
  await review.publish()
  assert.equal(requests.length, 0)
  review.confirmed.value = true
  await review.publish()
  const request = requests.find(request => request.url.endsWith('/publish'))
  assert.deepEqual(JSON.parse(request.options.body), { revision: 1, confirmed: true })
})
