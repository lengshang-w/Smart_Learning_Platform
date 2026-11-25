import test from 'node:test'
import assert from 'node:assert/strict'
import { assistantPlaybackLocation } from '../src/modules/assistant/playback.js'

test('assistant recommendation opens the existing segment player with learning source', () => {
  assert.deepEqual(assistantPlaybackLocation({ segment_id: 'segment-1', video_id: 'video-1' }), {
    path: '/student/player', query: { segmentId: 'segment-1', source: 'assistant' },
  })
})

test('model supplied time and video fields do not override the formal segment range', () => {
  const target = assistantPlaybackLocation({ segment_id: 'segment-1', video_id: 'wrong-video',
    start_ms: 999999, end_ms: 1000000, startMs: 999999, endMs: 1000000 })
  assert.deepEqual(target.query, { segmentId: 'segment-1', source: 'assistant' })
})

test('old or malformed history entries do not create invalid playback links', () => {
  for (const resource of [null, {}, { video_id: 'video-1' }, { segment_id: '' },
    { segment_id: '  ' }, { segment_id: 42 }, { segment_id: 'x'.repeat(257) }]) {
    assert.equal(assistantPlaybackLocation(resource), null)
  }
})
