import test from 'node:test'
import assert from 'node:assert/strict'
import { createQuizActivity } from '../src/modules/student/learning/quiz-activity.js'

test('activity stops for hidden, unfocused, idle pages and resets on returning', async () => {
  let clock = 0, focus = true, number = 0
  const calls = [], document = { visibilityState: 'visible', hasFocus: () => focus }
  const tracker = createQuizActivity({ document, now: () => clock, uuid: () => `tab-${++number}`,
    request: async (url, body) => calls.push({ url, ...body }) })
  tracker.start('one'); await tracker.pulse()
  assert.equal(calls.at(-1).active, true)
  document.visibilityState = 'hidden'; await tracker.pulse()
  assert.equal(calls.at(-1).active, false)
  document.visibilityState = 'visible'; focus = false; await tracker.pulse()
  assert.equal(calls.at(-1).active, false)
  focus = true; clock = 60001; await tracker.pulse()
  assert.equal(calls.at(-1).active, false)
  tracker.interact(); await tracker.pulse()
  assert.deepEqual(calls.slice(-3).map(c => c.active), [false, true, true])
  tracker.start('two'); await tracker.pulse()
  assert.equal(calls.at(-1).sessionId, 'tab-2')
  const first = calls.filter(c => c.sessionId === 'tab-1')
  assert.equal(first.at(-1).active, false)
  assert.equal(new Set(first.map(c => c.sequence)).size, first.length)
  await tracker.stop(); const size = calls.length; await tracker.pulse()
  assert.equal(calls.length, size)
})

test('failed activity request does not block later reporting', async () => {
  const notices = []; let count = 0
  const tracker = createQuizActivity({ document: { visibilityState:'visible', hasFocus:()=>true }, uuid:()=> 'tab',
    report: value => notices.push(value), request: async () => { if (++count === 1) throw new Error('offline') } })
  tracker.start('attempt'); await tracker.pulse()
  assert.match(notices[0], /offline/)
  assert.equal(notices.at(-1), '')
  await tracker.stop()
})
