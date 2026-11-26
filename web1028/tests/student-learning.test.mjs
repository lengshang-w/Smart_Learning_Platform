import test from 'node:test'
import assert from 'node:assert/strict'
import { createLearningRecorder } from '../src/modules/student/learning/recorder.js'

function fixture({ stored = new Map(), resume = 5000, clockReadIncrement = 0, startDelayMs = 0, acknowledge = () => ({ accepted: true }) } = {}) {
  let time = 0, hidden = false, owner = 'student-1', failed = false, nextId = 0
  const calls = [], accepted = [], states = []
  const video = { currentTime: 5, paused: true, readyState: 4, seeking: false, playbackRate: 1, pause() { this.paused = true } }
  const storage = { getItem: key => stored.get(key), setItem: (key, value) => stored.set(key, value) }
  const request = async (path, body) => {
    calls.push({ path, body: structuredClone(body) })
    if (path.endsWith('learning-sessions')) { time += startDelayMs; return { tracking: true, sessionId: 'session-1', lastSequence: 0, lastOffsetMs: 0, source: 'direct', progress: { positionMs: resume, completed: true }, completed: false } }
    if (failed) throw new Error('offline')
    accepted.push(structuredClone(body)); return acknowledge(body)
  }
  const recorder = createLearningRecorder({ getVideo: () => video, getOwner: () => owner, storage, request,
    now: () => { time += clockReadIncrement; return time }, hidden: () => hidden, uuid: () => `id-${++nextId}`, onState: s => states.push(s) })
  return { recorder, video, calls, accepted, states, stored,
    prepare: context => recorder.prepare({ videoId: 'v1', videoDurationMs: 60000 }, context || {}),
    step(ms, position) { time += ms; video.currentTime = position; recorder.tick() },
    hidden(value) { hidden = value; recorder.visibility() }, owner(value) { owner = value }, fail(value) { failed = value },
    play() { video.paused = false; recorder.observe({ kind: 'playing' }) },
    async settle() { await recorder.retry() },
  }
}

test('resumes shared video progress but keeps completion scoped to current section', async () => {
  const f = fixture(); assert.equal(await f.prepare(), 5000)
  assert.equal(f.recorder.state.completed, false)
})

test('ended membership parks old packets without blocking a fresh learning session', async () => {
  const stored=new Map(),calls=[]
  let sessionNo=0, packetNo=0
  const video={currentTime:0,readyState:4,paused:true,pause(){this.paused=true}}
  const recorder=createLearningRecorder({getVideo:()=>video,getOwner:()=> 'student',now:()=>0,hidden:()=>false,
    uuid:()=>`packet-${++packetNo}`,storage:{getItem:k=>stored.get(k),setItem:(k,v)=>stored.set(k,v)},request:async(path,body)=>{
      if(path.endsWith('learning-sessions'))return {tracking:true,sessionId:`s${++sessionNo}`,lastSequence:0,lastOffsetMs:0,progress:null,source:'course'}
      calls.push(body)
      if(body.sessionId==='s1')throw Object.assign(new Error('成员关系已变化'),{code:'MEMBERSHIP_ENDED',status:403})
      return {accepted:true}
    }})
  await recorder.prepare({videoId:'v',videoDurationMs:60000},{source:'course'})
  recorder.complete();await recorder.retry()
  assert.equal(recorder.state.tracking,false);assert.equal(recorder.state.blocked,1);assert.equal(recorder.state.pending,0)
  await recorder.prepare({videoId:'v',videoDurationMs:60000},{source:'course'})
  recorder.complete();await recorder.retry()
  assert.equal(recorder.state.completed,true);assert.equal(recorder.state.pending,0)
  assert.equal(calls.filter(c=>c.sessionId==='s1').length,1)
  const saved=JSON.parse([...stored.values()][0]);assert.equal(saved[0].packet.sessionId,'s1');assert.equal(saved[0].blocked,'MEMBERSHIP_ENDED')
})

test('session request carries chapter context, including legacy callers', async () => {
  for (const key of ['chapterId','weekId']) {
    const f=fixture();await f.prepare({source:'course',courseId:'c',[key]:'ch',sectionId:'s'})
    assert.equal(f.calls[0].body.chapterId,'ch')
    assert.equal(f.calls[0].body.sectionId,'s')
    assert.equal(f.calls[0].body.courseId,'c')
  }
})
test('15 seconds of advancing foreground video produce measured intervals', async () => {
  const f = fixture(); await f.prepare(); f.play()
  for (let i = 1; i <= 15; i++) f.step(1000, 5 + i)
  await f.settle()
  assert.equal(f.accepted.length, 1)
  assert.equal(f.accepted[0].kind, 'heartbeat')
  assert.equal(f.accepted[0].activeRanges.reduce((s, r) => s + r.endOffsetMs - r.startOffsetMs, 0), 15000)
  assert.equal(f.accepted[0].positionMs, 20000)
})
test('milliseconds spent building a packet do not overlap the next interval', async () => {
  const f = fixture({ clockReadIncrement: 1 }); await f.prepare(); f.play()
  for (let i = 1; i <= 16; i++) f.step(1000, 5 + i)
  await f.settle(); f.video.paused = true; f.recorder.observe({ kind: 'pause' }); await f.settle()
  assert.equal(f.accepted.length, 2)
  assert.ok(f.accepted[1].activeRanges[0].startOffsetMs >= f.accepted[0].offsetMs)
})
test('session creation latency is not counted as future learning time', async () => {
  const f = fixture({ startDelayMs: 20000 }); await f.prepare(); f.play(); f.step(1000, 6)
  f.video.paused = true; f.recorder.observe({ kind: 'pause' }); await f.settle()
  assert.equal(f.accepted[0].offsetMs, 1000)
  assert.equal(f.accepted[0].activeRanges[0].startOffsetMs, 0)
})
test('pause, hidden tab, stalled video and large seek do not count as viewing', async () => {
  const f = fixture(); await f.prepare(); f.play(); f.step(1000, 6)
  f.video.paused = true; f.recorder.observe({ kind: 'pause' }); f.step(10000, 6)
  f.play(); f.hidden(true); f.step(1000, 7); f.hidden(false)
  f.step(1000, 7); f.step(1000, 7)
  f.recorder.observe({ kind: 'seeking' }); f.video.currentTime = 40; f.recorder.observe({ kind: 'seeked' })
  f.video.paused = true; f.recorder.observe({ kind: 'pause' }); await f.settle()
  assert.equal(f.accepted.flatMap(p => p.activeRanges).reduce((s, r) => s + r.endOffsetMs - r.startOffsetMs, 0), 1000)
})
test('network retry retains identical event ID, sequence and data; queue survives reload', async () => {
  const f = fixture(); await f.prepare(); f.fail(true); f.play(); f.step(1000, 6)
  f.video.paused = true; f.recorder.observe({ kind: 'pause' }); await f.settle()
  assert.equal(f.recorder.state.pending, 1)
  const original = f.calls.find(c => c.path === '/api/evidence').body
  const reload = fixture({ stored: f.stored }); await reload.prepare(); await reload.settle()
  assert.deepEqual(reload.accepted[0], original)
  assert.equal(reload.recorder.state.pending, 0)
})
test('assistant videos neither read shared progress nor write learning evidence', async () => {
  const f = fixture(); assert.equal(await f.prepare({ source: 'assistant' }), null)
  f.play(); f.step(1000, 6); f.recorder.complete(); f.recorder.stop(); await f.settle()
  assert.equal(f.calls.length, 0)
})
test('ended only saves a checkpoint; completion needs explicit action and carries no time', async () => {
  const f = fixture(); await f.prepare(); f.play(); f.step(1000, 6)
  f.recorder.observe({ kind: 'ended' }); await f.settle()
  assert.ok(f.accepted.every(p => p.kind !== 'complete'))
  f.recorder.complete(); await f.settle()
  assert.equal(f.accepted.at(-1).kind, 'complete'); assert.deepEqual(f.accepted.at(-1).activeRanges, [])
  assert.equal(f.recorder.state.completed, true)
})
test('an early completion acknowledgement leaves playback and later completion available', async () => {
  let watched = 0
  const f = fixture({ acknowledge(packet) {
    watched += packet.activeRanges.reduce((sum, range) => sum + range.endOffsetMs - range.startOffsetMs, 0)
    if (packet.kind !== 'complete') return { accepted: true }
    return { accepted: true, completed: watched >= 48000, completionMessage: '请继续观看' }
  } })
  await f.prepare(); f.play()
  f.recorder.complete(); await f.settle()
  assert.equal(f.recorder.state.completed, false)
  assert.equal(f.recorder.state.pending, 0)
  assert.equal(f.recorder.state.completionNotice, '请继续观看')
  for (let i = 1; i <= 48; i++) f.step(1000, 5 + i)
  await f.settle()
  f.recorder.complete(); await f.settle()
  assert.equal(watched, 48000)
  assert.equal(f.recorder.state.completed, true)
  assert.equal(f.recorder.state.completionNotice, '')
  assert.deepEqual(f.accepted.map(p => p.sequence), f.accepted.map((_, i) => i + 1))
})

test('logout/account change prevents sending another student pending queue', async () => {
  const f = fixture(); await f.prepare(); f.fail(true); f.play(); f.step(1000, 6); f.recorder.stop(); await f.settle()
  const previous = f.calls.length
  f.fail(false); f.owner('other'); await f.settle()
  assert.equal(f.calls.length, previous); assert.equal(f.accepted.length, 0)
})
test('a slow session start cannot attach to a player already disposed', async () => {
  let resolve
  const recorder = createLearningRecorder({ getVideo: () => null, getOwner: () => 's', storage: { getItem: () => null },
    request: () => new Promise(r => { resolve = r }), now: () => 0, hidden: () => false, uuid: () => 'uuid' })
  const pending = recorder.prepare({ videoId: 'v', videoDurationMs: 10000 }, {})
  for (let i = 0; i < 10 && !resolve; i++) await Promise.resolve()
  recorder.stop(); resolve({ tracking: true, sessionId: 's', lastSequence: 0 })
  await pending; assert.equal(recorder.state.tracking, false)
})

test('route remount waits for prior write-back before reopening the tab outbox', async () => {
  const values = new Map(), storage = { getItem: key => values.get(key), setItem: (key, value) => values.set(key, value) }
  let acknowledge, opens = 0, time = 0, id = 0
  const video = { currentTime: 0, paused: true, seeking: false, readyState: 4, playbackRate: 1 }
  const request = async (path) => {
    if (path.endsWith('learning-sessions')) { opens++; return { tracking: true, sessionId: `s${opens}`, lastSequence: 0, lastOffsetMs: 0 } }
    await new Promise(resolve => { acknowledge = resolve }); return { accepted: true }
  }
  const options = { getVideo: () => video, getOwner: () => 's', storage, request, now: () => time, hidden: () => false, uuid: () => `uuid-${++id}` }
  const first = createLearningRecorder(options)
  await first.prepare({ videoId: 'v', videoDurationMs: 10000 }, {})
  video.paused = false; first.observe({ kind: 'playing' }); time = 1000; video.currentTime = 1; first.tick(); first.stop()
  const second = createLearningRecorder(options), opening = second.prepare({ videoId: 'v', videoDurationMs: 10000 }, {})
  await Promise.resolve(); assert.equal(opens, 1)
  acknowledge(); await opening
  assert.equal(opens, 2); assert.equal(second.state.pending, 0)
  assert.deepEqual(JSON.parse(values.get('learning-outbox-v1:s')), [])
})
