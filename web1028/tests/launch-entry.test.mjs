import test from 'node:test'
import assert from 'node:assert/strict'
import { readFileSync } from 'node:fs'
import vm from 'node:vm'

test('opening the local shortcut always navigates to a unique HTTP entry without restoring the old document', () => {
  const html = readFileSync(new URL('../../index.html', import.meta.url), 'utf8')
  const script = html.match(/<script>([\s\S]*?)<\/script>/)[1]
  const destinations = []
  for (let launch = 1; launch <= 2; launch++) {
    const link = {}
    vm.runInNewContext(script, {
      URL, Date: { now: () => 1000 }, Math: { random: () => launch / 10 },
      document: { getElementById: () => link },
      window: { location: { replace: url => destinations.push(url) } },
    })
    assert.equal(link.href, destinations.at(-1))
  }
  assert.notEqual(destinations[0], destinations[1])
  for (const entry of destinations) {
    const url = new URL(entry)
    assert.equal(url.origin, 'http://127.0.0.1:8000')
    assert.ok(url.searchParams.get('launch'))
  }
})
