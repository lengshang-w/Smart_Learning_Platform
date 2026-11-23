// Conservative observed activity: gaps, hidden pages and idle time are not backfilled.
export function createQuizActivity({ request, document, now = () => Date.now(), uuid = () => crypto.randomUUID(), report = () => {} }) {
  let current = null, chain = Promise.resolve(), lastInput = 0
  function pulse(forceInactive = false) {
    if (!current) return chain
    const target = current
    const body = { sessionId: target.sessionId, sequence: ++target.sequence,
      active: !forceInactive && document.visibilityState === 'visible' && document.hasFocus() && now() - lastInput < 60000 }
    chain = chain.catch(() => {}).then(async () => {
      try { await request(`/api/student/quiz-attempts/${encodeURIComponent(target.attemptId)}/activity`, body); if (current === target) report('') }
      catch (error) { if (current === target) report(`测验活动时长尚未同步：${error.message}`) }
    })
    return chain
  }
  function stop() { const pending = pulse(true); current = null; return pending }
  function start(attemptId) {
    if (current?.attemptId === attemptId) return
    stop()
    current = { attemptId, sessionId: uuid(), sequence: 0 }
    lastInput = now()
    pulse()
  }
  function interact() {
    const wasIdle = now() - lastInput >= 60000
    lastInput = now()
    // Reset the baseline rather than joining a dormant interval on return.
    if (wasIdle) { pulse(true); pulse() }
  }
  return { start, stop, pulse, interact }
}
