import test from 'node:test'
import assert from 'node:assert/strict'
import { AXES, buildRadarSvg, radarData, supportsPortraitDetails } from '../src/modules/student/learning/radar.js'
test('portrait v2.6 and earlier v2 rules keep dimension details available', () => {
  for (let minor = 0; minor <= 6; minor++) {
    assert.equal(supportsPortraitDetails('learning-portrait-v2.' + minor), true)
  }
  assert.equal(supportsPortraitDetails('video-evidence-v1.1'), false)
  assert.equal(supportsPortraitDetails(undefined), false)
})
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
test('five measured scores make a solid polygon', () => {
  const metrics = AXES.map((axis, i) => ({ ...axis, ready: true, value: i * 25 }))
  assert.match(buildRadarSvg(metrics), /data-radar-area="true"[^>]*fill-opacity="\.30"/)
  assert.doesNotMatch(buildRadarSvg(metrics), /stroke-dasharray/)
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
test('explicit defaults are visible and remain separate from measured scores', () => {
  const metrics = AXES.map(axis => ({ ...axis, ready: false, value: null, isDefault: true, displayValue: 50 }))
  const data = radarData(metrics)
  assert.equal(data.filter(axis => axis.ready).length, 0)
  assert.equal(data.filter(axis => axis.value === 50).length, 5)
  const svg = buildRadarSvg(metrics)
  assert.equal((svg.match(/data-score=/g) || []).length, 5)
  assert.match(svg, /data-radar-area="true"[^>]*fill-opacity="\.23"[^>]*stroke-dasharray="7 5"/)
  assert.match(svg, /aria-label="[^"]*知识掌握：50\.0，默认值·证据不足/)
  metrics[0] = { ...metrics[0], ready: true, value: 0, isDefault: false }
  assert.equal(radarData(metrics)[0].value, 0)
  assert.match(buildRadarSvg(metrics), /data-radar-area="true" points="360\.00,286\.00 /)
  metrics[1].displayValue = null
  assert.doesNotMatch(buildRadarSvg(metrics), /data-radar-area/)
})
