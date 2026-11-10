import test from 'node:test'
import assert from 'node:assert/strict'
import { AXES, buildRadarSvg, radarData } from '../src/modules/student/learning/radar.js'
test('missing scores neither become zero nor make a closed area', () => {
  const metrics = AXES.map(axis => ({ ...axis, ready: false, value: null }))
  const svg = buildRadarSvg(metrics)
  assert.doesNotMatch(svg, /data-radar-area|data-score=/)
  metrics[2] = { ...metrics[2], ready: true, value: 0 }
  const partial = buildRadarSvg(metrics)
  assert.doesNotMatch(partial, /data-radar-area/)
  assert.match(partial, /data-score="engagement"/)
  assert.equal((partial.match(/data-score=/g) || []).length, 1)
})
test('only five valid scores make a closed polygon', () => {
  const metrics = AXES.map((axis, i) => ({ ...axis, ready: true, value: i * 25 }))
  assert.match(buildRadarSvg(metrics), /data-radar-area/)
  metrics[0].value = null
  assert.doesNotMatch(buildRadarSvg(metrics), /data-radar-area/)
  for (const invalid of [NaN, Infinity, -1, 101, '50']) {
    metrics[0].value = invalid
    assert.equal(radarData(metrics)[0].ready, false)
  }
})
test('titles are escaped for SVG and HTML embedding', () => {
  assert.doesNotMatch(buildRadarSvg([], { title: '<script>alert(1)</script>' }), /<script>/)
})
