// This adapter deliberately bypasses the historical mock API layer.
export class PlaybackError extends Error {
  constructor(message, status = 0, code = '') { super(message); this.status = status; this.code = code }
}

const messages = {
  RESOURCE_NOT_FOUND: '视频或片段不存在，或尚未正式发布。',
  PUBLICATION_UNAVAILABLE: '正式资源暂不可用，请稍后重试或联系教师。',
  URL_UNAVAILABLE: '暂时无法获取播放地址，请稍后重试。',
}

function scalar(value, name) {
  if (value == null) return ''
  if (typeof value !== 'string' || value.length > 256) throw new PlaybackError(`${name}格式不正确。`)
  return value.trim()
}

export function playbackTarget(query) {
  const videoId = scalar(query.videoId, '视频编号'), segmentId = scalar(query.segmentId, '片段编号')
  if (videoId && segmentId) throw new PlaybackError('请只提供视频编号或片段编号中的一个。')
  if (query.startMs != null || query.endMs != null) throw new PlaybackError('播放范围由正式资源确定；打开片段请使用片段编号。')
  if (query.atMs != null && (!videoId || typeof query.atMs !== 'string' ||
    !/^\d+$/.test(query.atMs) || !Number.isSafeInteger(Number(query.atMs)))) {
    throw new PlaybackError('笔记定位需要完整视频及有效的毫秒时间。')
  }
  if (!videoId && !segmentId) return null
  return segmentId ? { kind: 'segments', id: segmentId } : { kind: 'videos', id: videoId }
}

// A stable entry for B/D. Context is not proof of course membership or authorization.
export function playbackLocation({ videoId, segmentId, source, courseId, chapterId, weekId, sectionId }) {
  const query = {}
  chapterId = chapterId || weekId
  for (const [key, value] of Object.entries({ videoId, segmentId, source, courseId, chapterId, sectionId })) {
    if (value != null && value !== '') query[key] = scalar(value, key)
  }
  if (!playbackTarget(query)) throw new PlaybackError('请选择视频或片段。')
  return { path: '/student/player', query }
}

export function validatePlayback(data, target) {
  const invalid = () => { throw new PlaybackError('播放信息格式异常，请稍后重试。', 0, 'INVALID_PLAYBACK') }
  if (!data || data.ok !== true || data.reviewStatus !== 'published' || typeof data.videoId !== 'string' || !data.videoId ||
      typeof data.title !== 'string' || !data.title || typeof data.videoTitle !== 'string' || !data.videoTitle) invalid()
  if (target.kind === 'segments' ? data.segmentId !== target.id : data.videoId !== target.id || data.segmentId !== null) invalid()
  if (![data.startMs, data.endMs, data.durationMs, data.videoDurationMs].every(Number.isSafeInteger) ||
      data.startMs < 0 || data.endMs <= data.startMs || data.endMs > data.videoDurationMs ||
      data.durationMs !== data.endMs - data.startMs) invalid()
  if (target.kind === 'videos' && (data.startMs !== 0 || data.endMs !== data.videoDurationMs)) invalid()
  if (typeof data.expiresAt !== 'string' || !Number.isFinite(Date.parse(data.expiresAt))) invalid()
  try {
    const url = new URL(data.playUrl)
    if (!['http:', 'https:'].includes(url.protocol) || url.username || url.password) invalid()
  } catch { invalid() }
  for (const key of ['knowledgePoints', 'teachingRoles', 'presentationModes']) {
    if (data[key] != null && (!Array.isArray(data[key]) || data[key].some(item => typeof item !== 'string'))) invalid()
  }
  if (data.summary != null && typeof data.summary !== 'string') invalid()
  if (data.segments != null) {
    if (!Array.isArray(data.segments)) invalid()
    const ids = new Set()
    for (const segment of data.segments) {
      if (!segment || typeof segment.segmentId !== 'string' || !segment.segmentId || ids.has(segment.segmentId) ||
          segment.videoId !== data.videoId || typeof segment.title !== 'string' || !segment.title ||
          typeof segment.summary !== 'string' ||
          ![segment.startMs, segment.endMs, segment.durationMs].every(Number.isSafeInteger) ||
          segment.startMs < 0 || segment.endMs <= segment.startMs || segment.endMs > data.videoDurationMs ||
          segment.durationMs !== segment.endMs - segment.startMs) invalid()
      ids.add(segment.segmentId)
      for (const key of ['knowledgePoints', 'teachingRoles', 'presentationModes']) {
        if (!Array.isArray(segment[key]) || segment[key].some(item => typeof item !== 'string')) invalid()
      }
    }
  }
  return data
}

export async function fetchPlayback(target, { signal, fetcher = fetch, timeoutMs = 10000 } = {}) {
  const controller = new AbortController()
  const abort = () => controller.abort()
  signal?.addEventListener('abort', abort, { once: true })
  if (signal?.aborted) controller.abort()
  let timedOut = false
  const timer = setTimeout(() => { timedOut = true; controller.abort() }, timeoutMs)
  try {
    const response = await fetcher(`/api/${target.kind}/${encodeURIComponent(target.id)}/playback`, {
      credentials: 'same-origin', cache: 'no-store', signal: controller.signal,
    })
    const data = await response.json().catch(() => null)
    if (!response.ok) {
      const message = response.status === 401 ? '登录已失效，请重新登录。' : response.status === 403 ? '当前账号无权播放此资源。' :
        messages[data?.code] || (response.status === 404 ? messages.RESOURCE_NOT_FOUND : '播放服务暂不可用，请稍后重试。')
      throw new PlaybackError(message, response.status, data?.code)
    }
    return validatePlayback(data, target)
  } catch (error) {
    if (timedOut) throw new PlaybackError('获取播放信息超时，请重试。')
    if (signal?.aborted || error instanceof PlaybackError) throw error
    throw new PlaybackError('无法连接播放服务，请检查网络后重试。')
  } finally {
    clearTimeout(timer)
    signal?.removeEventListener('abort', abort)
  }
}
