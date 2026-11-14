import test from 'node:test'
import assert from 'node:assert/strict'
import { installNavigationRecovery, navigationFailure } from '../src/navigation.js'

function harness({ entry, fetch } = {}) {
  let onError, afterEach, beforeEach
  const entries = new Map(), visits = []
  const router = {
    currentRoute: { value: { fullPath: '/teacher/courses' } },
    onError(fn) { onError = fn },
    afterEach(fn) { afterEach = fn },
    beforeEach(fn) { beforeEach = fn },
  }
  const browser = {
    sessionStorage: { getItem: key => entries.get(key), setItem: (key, value) => entries.set(key, value) },
    history: { state: {}, replaceState(_state, _title, url) { visits.push(url) } },
    location: { reload() { visits.push('reload') } },
    document: { querySelector: () => ({ getAttribute: () => entry }) },
    fetch,
  }
  const retry = installNavigationRecovery(router, browser)
  return { error: (...args) => onError(...args), navigate: path => beforeEach?.({ fullPath: path }),
    success: () => afterEach({}, {}, undefined), retry, visits, browser }
}

test('stale page chunks reload at the requested course page, preserving query parameters', () => {
  const app = harness()
  const target = { fullPath: '/teacher/course-categories?categoryId=linear-algebra-test' }
  app.error(new Error('Failed to fetch dynamically imported module: /assets/old.js'), target)
  assert.deepEqual(app.visits, [`#${target.fullPath}`, 'reload'])
  app.success()
  assert.equal(navigationFailure.value, null)
})

test('persistent chunk failures show a retry button instead of reloading in a loop', () => {
  const app = harness(), target = { fullPath: '/teacher/portraits' }
  const error = new Error('error loading dynamically imported module')
  app.error(error, target)
  app.error(error, target)
  assert.equal(app.visits.filter(value => value === 'reload').length, 1)
  assert.equal(navigationFailure.value.path, target.fullPath)
  app.retry()
  assert.deepEqual(app.visits.slice(-2), [`#${target.fullPath}`, 'reload'])
})

test('unrelated navigation errors and blocked session storage remain visible without automatic reload', () => {
  const app = harness(), target = { fullPath: '/teacher/course-categories' }
  app.error(new Error('Unexpected application error'), target)
  assert.equal(app.visits.length, 0)
  assert.match(navigationFailure.value.message, /刷新/)
  app.browser.sessionStorage.getItem = () => { throw new Error('Storage blocked') }
  app.error(new Error('Unable to preload CSS for /assets/old.css'), target)
  assert.equal(app.visits.length, 0)
})

test('a new frontend version refreshes the destination even when its old component is already cached', async () => {
  const app = harness({ entry: '/assets/index-old.js', fetch: async (url, options) => {
    assert.equal(url, '/api/frontend-version')
    assert.equal(options.cache, 'no-store')
    return { ok: true, json: async () => ({ entry: '/assets/index-new.js' }) }
  } })
  const path = '/teacher/portraits?courseId=linear-algebra-test'
  assert.equal(await app.navigate(path), false)
  assert.deepEqual(app.visits, [`#${path}`, 'reload'])
  await app.navigate(path)
  assert.equal(app.visits.filter(value => value === 'reload').length, 1)
})

test('unchanged, unavailable and older servers keep navigation working', async () => {
  for (const fetch of [
    async () => ({ ok: true, json: async () => ({ entry: '/assets/index-same.js' }) }),
    async () => ({ ok: true, json: async () => ({ entry: null }) }),
    async () => ({ ok: true, json: async () => null }),
    async () => ({ ok: false }),
    async () => { throw new Error('Offline') },
  ]) {
    const app = harness({ entry: '/assets/index-same.js', fetch })
    assert.equal(await app.navigate('/teacher/results'), true)
    assert.equal(app.visits.length, 0)
  }
})

test('development pages do not compare their source entry with a production build', async () => {
  let requested = false
  const app = harness({ entry: '/src/main.js', fetch: async () => { requested = true } })
  await app.navigate('/teacher/results')
  assert.equal(requested, false)
})
