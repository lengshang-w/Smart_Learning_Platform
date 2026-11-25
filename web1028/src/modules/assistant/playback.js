import { playbackLocation } from '../student/playback/api.js'

export function assistantPlaybackLocation(resource) {
  if (typeof resource?.segment_id !== 'string' || !resource.segment_id.trim()) return null
  try {
    return playbackLocation({ segmentId: resource.segment_id, source: 'assistant' })
  } catch {
    return null
  }
}
