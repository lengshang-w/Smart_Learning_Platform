import { learningRequest } from './api.js'

// Route remounts must wait for the previous component's outbox write-back.
const inflightOutboxes = new Set()

// Each browser tab owns a sessionStorage outbox. Replays preserve IDs and order.
export function createLearningRecorder({ getVideo, getOwner, onState = () => {}, request = learningRequest,
  storage = globalThis.sessionStorage, now = () => performance.now(), hidden = () => document.hidden,
  uuid = () => crypto.randomUUID() }) {
  let session = null, generation = 0, sequence = 0, anchor = 0, active = false, last = null
  let ranges = [], lastFlush = 0, queue = [], owner = null, draining = null, storageError = ''
  const state = { tracking: false, pending: 0, blocked: 0, error: '', note: '', completionNotice: '', saved: false, completed: false }
  const publish = () => { state.pending = queue.filter(i=>!i.blocked).length; state.blocked=queue.length-state.pending; onState({ ...state, error: state.error || storageError }) }
  const key = () => `learning-outbox-v1:${owner}`
  function persist() {
    try { storage?.setItem(key(), JSON.stringify(queue)); storageError = '' }
    catch { storageError = '浏览器无法暂存记录，关闭页面可能丢失未保存数据。' }
    publish()
  }
  async function drain() {
    if (draining) return draining
    const run = async () => {
      while (queue.length && getOwner() === owner) {
        const index=queue.findIndex(i=>!i.blocked)
        if(index<0)break
        const item = queue[index]
        try {
          const result = await request('/api/evidence', item.packet)
          queue.splice(index,1); state.error = ''; state.saved = true
          if (item.packet.kind === 'complete' && session?.sessionId === item.packet.sessionId) {
            if (result?.completed === false) {
              state.completionNotice = result.completionMessage || '观看时长尚未达到完成要求。'
            } else {
              state.completed = true
              state.completionNotice = ''
            }
          }
          persist()
        } catch (error) {
          state.error = error.message
          if(['MEMBERSHIP_ENDED','MEMBERSHIP_CHANGED'].includes(error.code)){
            for(const entry of queue)if(entry.packet.sessionId===item.packet.sessionId)entry.blocked=error.code
            if(session?.sessionId===item.packet.sessionId){state.tracking=false;active=false;ranges=[];getVideo()?.pause()}
            persist();continue
          }
          publish();break
        }
      }
    }
    draining = run()
    const operation = draining
    inflightOutboxes.add(operation)
    try { await operation } finally { inflightOutboxes.delete(operation); draining = null }
  }
  const offset = () => Math.max(session?.lastOffsetMs || 0, Math.round(now() - anchor))
  const position = () => Math.max(0, Math.min(session?.duration || Infinity, Math.round((getVideo()?.currentTime || 0) * 1000)))
  function sample(ending = false) {
    if (!session || !state.tracking) return
    const v = getVideo(), sample = { offset: offset(), position: position() }
    if (active && last && !hidden() && v && !v.seeking && v.readyState >= 2 && (ending || !v.paused)) {
      const elapsed = sample.offset - last.offset, moved = sample.position - last.position
      if (elapsed > 0 && elapsed <= 2500 && moved > 0 && moved <= elapsed * 4 + 350 && v.playbackRate <= 4) {
        ranges.push({ startOffsetMs: last.offset, endOffsetMs: sample.offset, fromPositionMs: last.position, toPositionMs: sample.position })
      }
    }
    last = sample
    if (ranges.length >= 80) flush('heartbeat')
  }
  function flush(kind = 'checkpoint') {
    if (!session || !state.tracking || getOwner() !== owner) return
    if (queue.filter(i=>!i.blocked).length >= 300) { active = false; getVideo()?.pause(); state.error = '待保存记录过多，已暂停播放。请保持本页打开，恢复网络后重试。'; publish(); return }
    const at = offset()
    // Do not fill the log with idle checkpoints.
    if (kind !== 'complete' && !ranges.length && session.lastPosition === position()) return
    const packet = { eventId: uuid(), sessionId: session.sessionId, sequence: ++sequence, kind,
      offsetMs: at, positionMs: position(), activeRanges: kind === 'complete' ? [] : ranges }
    if (kind !== 'complete') ranges = []
    session.lastPosition = packet.positionMs
    // Sampling and packet construction may straddle a millisecond boundary.
    // Start the next range at the submitted checkpoint, never before it.
    last = { offset: at, position: packet.positionMs }
    lastFlush = at
    queue.push({ packet }); persist(); void drain()
  }
  function stop() {
    sample(true); active = false; flush(); session = null; last = null; ranges = []; ++generation
    state.tracking = false; publish()
  }
  async function prepare(info, context) {
    stop()
    const turn = generation
    state.error = ''; state.completionNotice = ''; state.saved = false; state.completed = false
    if (!getOwner() || context.source === 'assistant') {
      state.note = context.source === 'assistant' ? '助手来源：不计入学习画像和课程统计。' : '当前账号仅预览视频。'
      publish(); return null
    }
    await Promise.allSettled([...inflightOutboxes])
    if (turn !== generation) return null
    if (owner !== getOwner()) {
      await drain()
      owner = getOwner()
      try { const stored = JSON.parse(storage?.getItem(key()) || '[]'); queue = Array.isArray(stored) ? stored.filter(i => i?.packet?.eventId) : [] }
      catch { queue = []; storageError = '无法读取浏览器中的待保存记录。' }
    }
    await drain()
    if (turn !== generation) return null
    try {
      const result = await request('/api/student/learning-sessions', { requestKey: uuid(), videoId: info.videoId,
        segmentId: info.segmentId || null, source: context.source || 'direct',
        courseId: context.courseId || null, chapterId: context.chapterId || context.weekId || null, sectionId: context.sectionId || null })
      if (turn !== generation) return null
      if (!result.tracking) { state.note = result.reason; publish(); return null }
      session = { ...result, duration: info.videoDurationMs, lastPosition: result.progress?.positionMs ?? 0 }
      // Playback starts after the response. Never include request/validation latency
      // in offsets: doing so could make events appear in the server's future.
      anchor = now(); sequence = result.lastSequence; lastFlush = 0; active = false; ranges = []; last = null
      state.tracking = true; state.completed = Boolean(result.completed)
      state.note = result.context?.reason || (result.source === 'course' ? '已关联课程小节。' : '独立视频学习，不计入课程完成率。')
      publish()
      return info.segmentId ? null : result.progress?.positionMs ?? null
    } catch (error) { if (turn === generation) { state.error = error.message; state.note = '留痕未开启，请重新打开视频重试。'; publish() } return null }
  }
  function observe(event) {
    if (!session) return
    if (event.kind === 'playing') { active = true; last = { offset: offset(), position: position() } }
    else if (['pause', 'waiting', 'ended'].includes(event.kind)) { sample(true); active = false; flush(); last = null }
    else if (event.kind === 'seeking') { active = false; flush(); last = null }
    else if (event.kind === 'seeked') { active = !getVideo()?.paused; last = { offset: offset(), position: position() }; flush() }
  }
  function tick() {
    sample()
    if (session && offset() - lastFlush >= 15000 && ranges.length) flush('heartbeat')
  }
  function visibility() { active = false; flush(); last = null; if (!hidden() && !getVideo()?.paused) active = true }
  function complete() { sample(true); flush(); flush('complete') }
  return { prepare, observe, tick, stop, visibility, complete, retry: drain, state }
}
