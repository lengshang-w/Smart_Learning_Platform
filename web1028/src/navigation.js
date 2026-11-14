import { ref } from 'vue'

export const navigationFailure = ref(null)
const recoveryKey = 'zhixue.navigation-recovery'
const chunkFailure = /Failed to fetch dynamically imported module|error loading dynamically imported module|Importing a module script failed|Unable to preload CSS/i

export function installNavigationRecovery(router, browser = window) {
  function reloadAt(path) {
    // Hash-history navigation may fail before the target reaches the address bar.
    browser.history.replaceState(browser.history.state, '', `#${path}`)
    browser.location.reload()
  }

  function reloadOnce(path) {
    // A rebuild removes old chunks. Recover an already-open tab once, preserving
    // its destination; repeated/offline failures stay visible without a reload loop.
    try {
      const previous = JSON.parse(browser.sessionStorage.getItem(recoveryKey) || 'null')
      if (previous?.path === path && Date.now() - previous.at < 60000) return
      browser.sessionStorage.setItem(recoveryKey, JSON.stringify({ path, at: Date.now() }))
    } catch { return }
    reloadAt(path)
  }

  // An open tab can keep the previous app even after the server is restarted.
  // Check before switching pages, including pages already cached by Vue Router.
  // Do not reload while the teacher is filling in scores or editing a form.
  const loadedEntry = browser.document?.querySelector('script[type="module"][src]')?.getAttribute('src')
  if (loadedEntry?.startsWith('/assets/') && browser.fetch) {
    router.beforeEach(async to => {
      let current
      try {
        const response = await browser.fetch('/api/frontend-version', {
          cache: 'no-store', credentials: 'same-origin', signal: AbortSignal.timeout(2000),
        })
        if (!response.ok) return true
        current = await response.json()
      } catch { return true }
      if (typeof current?.entry !== 'string' || !current.entry || current.entry === loadedEntry) return true
      navigationFailure.value = { path: to.fullPath, message: '页面已更新，请刷新后继续。' }
      reloadOnce(to.fullPath)
      return false
    })
  }

  router.onError((error, to) => {
    const path = to?.fullPath || router.currentRoute.value.fullPath
    navigationFailure.value = { path, message: '页面加载失败，请刷新后重试。' }
    if (chunkFailure.test(error.message || '')) reloadOnce(path)
  })
  router.afterEach((_to, _from, failure) => {
    if (!failure) navigationFailure.value = null
  })
  return () => reloadAt(navigationFailure.value?.path || router.currentRoute.value.fullPath)
}
