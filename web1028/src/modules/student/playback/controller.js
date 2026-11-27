import { computed, ref } from 'vue'
import { fetchPlayback, playbackTarget } from './api.js'

export const formatTime = ms => {
  const seconds = Math.floor(Math.max(0, ms) / 1000)
  return `${String(Math.floor(seconds / 60)).padStart(2, '0')}:${String(seconds % 60).padStart(2, '0')}`
}

// Reusable for the future course page. Emits observations only; never writes evidence.
export function createPlaybackController({ getVideo, request = fetchPlayback, observe = () => {}, prepare = async () => null, now = Date.now }) {
  const info = ref(null), loading = ref(false), error = ref(''), errorStatus = ref(0)
  const mediaError = ref(''), notice = ref(''), positionMs = ref(0), pendingSeekMs = ref(null)
  const mediaKey = ref(0), clock = ref(now()), continuing = ref(false)
  const canRetry = ref(false)
  const expired = computed(() => info.value && clock.value >= Date.parse(info.value.expiresAt))
  const clipEnded = computed(() => info.value?.segmentId && !info.value?.segments && positionMs.value >= info.value.endMs && !continuing.value)
  let target = null, context = {}, sequence = 0, active = null, disposed = false, resumeMs = null

  function capture() {
    const video = getVideo()
    if (video?.readyState >= 1 && Number.isFinite(video.currentTime)) positionMs.value = Math.max(0, Math.round(video.currentTime * 1000))
    return positionMs.value
  }
  function notify(kind) {
    if (!info.value) return
    capture()
    // No signed URL or client-provided student identity is exposed through this extension.
    observe({ kind, videoId: info.value.videoId, segmentId: info.value.segmentId, positionMs: positionMs.value,
      source: context.source || 'direct', courseId: context.courseId || null, chapterId: context.chapterId || null,
      sectionId: context.sectionId || null })
  }
  async function load(preserve) {
    const current = ++sequence
    active?.abort()
    active = new AbortController()
    if (preserve && info.value) resumeMs = capture()
    getVideo()?.pause()
    info.value = null; loading.value = true; error.value = ''; errorStatus.value = 0; mediaError.value = ''; notice.value = ''
    try {
      const result = await request(target, { signal: active.signal })
      if (disposed || current !== sequence) return
      if (!preserve) resumeMs = await prepare(result, context)
      if (disposed || current !== sequence) return
      info.value = result
      const requestedMs = !preserve && typeof context.atMs === 'string' ? Number(context.atMs) : resumeMs
      positionMs.value = Math.min(requestedMs ?? result.startMs, result.videoDurationMs)
      pendingSeekMs.value = positionMs.value
      mediaKey.value += 1
      clock.value = now()
      if (expired.value) mediaError.value = '播放地址已过期，请刷新播放地址。'
      else if (preserve) notice.value = '播放地址已刷新，保留原位置。请点击播放继续。'
    } catch (failure) {
      if (disposed || current !== sequence) return
      error.value = failure.message || '视频暂不可用，请重试。'
      errorStatus.value = failure.status || 0
    } finally { if (!disposed && current === sequence) loading.value = false }
  }
  async function open(query) {
    ++sequence; active?.abort(); getVideo()?.pause()
    target = null; canRetry.value = false; info.value = null; error.value = ''; errorStatus.value = 0; mediaError.value = ''; notice.value = ''
    resumeMs = null; pendingSeekMs.value = null; positionMs.value = 0; continuing.value = false; loading.value = false
    context = Object.fromEntries(['source', 'courseId', 'chapterId', 'sectionId', 'atMs'].filter(key => typeof query[key] === 'string').map(key => [key, query[key]]))
    if (!context.chapterId && typeof query.weekId === 'string') context.chapterId = query.weekId
    try { target = playbackTarget(query) } catch (failure) { error.value = failure.message; return }
    if (target) { canRetry.value = true; await load(false) }
  }
  function refresh() { if (target && !loading.value) return load(true) }
  function seekWhenReady() {
    const video = getVideo()
    if (!info.value || !video || video.readyState < 1 || pendingSeekMs.value === null) return
    try {
      const seconds = pendingSeekMs.value / 1000
      if (Number.isFinite(video.duration) && seconds > video.duration) {
        mediaError.value = '视频长度与资源定位信息不一致，请联系教师核对。'; return
      }
      video.currentTime = seconds
      pendingSeekMs.value = null
      mediaError.value = ''
      notify('position')
    } catch { mediaError.value = '暂时无法定位，请等待视频加载或刷新播放地址。' }
  }
  function toStart() {
    if (!info.value) return
    continuing.value = false; pendingSeekMs.value = info.value.startMs; seekWhenReady()
  }
  function seekToSegment(segmentId) {
    const segment = info.value?.segments?.find(item => item.segmentId === segmentId)
    if (!segment) return
    seekToPosition(segment.startMs)
  }
  function seekToPosition(value) {
    if (!info.value || !Number.isSafeInteger(value) || value < 0 || value > info.value.videoDurationMs) return
    pendingSeekMs.value = value
    seekWhenReady()
  }
  async function continueVideo() {
    if (!info.value || !getVideo()) return
    continuing.value = true
    try { await getVideo().play() }
    catch { notice.value = '请使用播放器的播放按钮继续观看。' }
  }
  function onMediaError() {
    if (!info.value) return
    capture()
    mediaError.value = '视频加载失败，可能是网络、地址过期或浏览器不支持此格式。可刷新播放地址后重试。'
  }
  function dispose() { disposed = true; ++sequence; active?.abort(); getVideo()?.pause() }
  return { info, loading, error, errorStatus, mediaError, notice, positionMs, pendingSeekMs, mediaKey, expired, clipEnded, canRetry,
    open, refresh, seekWhenReady, seekToSegment, seekToPosition, toStart, continueVideo, notify, onMediaError, dispose,
    updateClock: () => { clock.value = now() } }
}
