import test from 'node:test'
import assert from 'node:assert/strict'
import { fetchPlayback, playbackTarget, playbackLocation, validatePlayback, PlaybackError } from '../src/modules/student/playback/api.js'
import { createPlaybackController, formatTime } from '../src/modules/student/playback/controller.js'

const fixture = (changes = {}) => ({ ok: true, reviewStatus: 'published', videoId: 'video-1', segmentId: 'segment-1',
  title: '片段标题', videoTitle: '原视频标题', startMs: 12340, endMs: 24000, durationMs: 11660, videoDurationMs: 60000,
  playUrl: 'https://media.example/video.mp4?signed=test', expiresAt: '2099-01-01T00:00:00+08:00',
  summary: '内容概括', knowledgePoints: ['定义'], teachingRoles: ['概念'], presentationModes: ['板书'], ...changes })

test('chapter links and legacy week links preserve verified course context', async () => {
  for (const key of ['chapterId','weekId']) {
    const input={videoId:'video-1',source:'course',courseId:'c',[key]:'chapter',sectionId:'s'}
    assert.deepEqual(playbackLocation(input).query,{videoId:'video-1',source:'course',courseId:'c',chapterId:'chapter',sectionId:'s'})
    let captured
    const player=createPlaybackController({getVideo:()=>null,request:async()=>fixture(),prepare:async (_,ctx)=>{captured=ctx;return null}})
    await player.open(input)
    assert.deepEqual(captured,{source:'course',courseId:'c',chapterId:'chapter',sectionId:'s'})
  }
})

function harness(request) {
  const events = [], requests = []
  const video = { readyState: 0, currentTime: 0, duration: 60, paused: true,
    pause() { this.paused = true }, async play() { this.paused = false } }
  const player = createPlaybackController({ getVideo: () => video, observe: event => events.push(event),
    request: async (...args) => { requests.push(args); return request ? request(...args) : fixture() } })
  return { player, video, events, requests }
}

test('entry accepts exactly one ID and does not trust caller-provided time ranges', () => {
  assert.equal(playbackTarget({}), null)
  assert.deepEqual(playbackTarget({ segmentId: ' s1 ' }), { kind: 'segments', id: 's1' })
  for (const query of [{videoId:'v',segmentId:'s'}, {videoId:['a','b']}, {videoId:'v',startMs:'2'}, {videoId:'x'.repeat(257)}]) {
    assert.throws(() => playbackTarget(query), PlaybackError)
  }
  assert.deepEqual(playbackLocation({ videoId: 'v', sectionId: 's', source: 'course' }),
    { path: '/student/player', query: { videoId: 'v', source: 'course', sectionId: 's' } })
})

test('API encodes IDs, sends same-origin session and disables cache', async () => {
  let received
  const id = '片段/a?b'
  const result = await fetchPlayback({kind:'segments',id}, {fetcher:async (...args) => {
    received=args; return {ok:true,json:async()=>fixture({segmentId:id})}
  }})
  assert.equal(received[0], `/api/segments/${encodeURIComponent(id)}/playback`)
  assert.equal(received[1].credentials, 'same-origin'); assert.equal(received[1].cache, 'no-store')
  assert.equal(result.segmentId,id)
  let videoPath
  await fetchPlayback({kind:'videos',id:'video-1'}, {fetcher:async path => {
    videoPath=path; return {ok:true,json:async()=>fixture({segmentId:null,startMs:0,endMs:60000,durationMs:60000})}
  }})
  assert.equal(videoPath,'/api/videos/video-1/playback')
})

test('playback response rejects wrong identity, unpublished state, invalid time and unsafe URL', () => {
  for (const changes of [{segmentId:'other'}, {reviewStatus:'draft'}, {startMs:12.5}, {endMs:100000}, {durationMs:5},
    {playUrl:'javascript:alert(1)'}, {playUrl:'https://user:pass@media.example/v'}, {expiresAt:'invalid'}, {knowledgePoints:[{}]}]) {
    assert.throws(() => validatePlayback(fixture(changes), {kind:'segments',id:'segment-1'}), PlaybackError)
  }
  assert.equal(validatePlayback(fixture(),{kind:'segments',id:'segment-1'}).videoDurationMs,60000)
})

test('HTTP errors are actionable and never echo a signed URL from an upstream error', async () => {
  for (const [status,code,match] of [[401,'',/登录/],[403,'',/无权/],[404,'RESOURCE_NOT_FOUND',/尚未正式发布/],
    [503,'PUBLICATION_UNAVAILABLE',/联系教师/],[503,'URL_UNAVAILABLE',/播放地址/]]) {
    await assert.rejects(fetchPlayback({kind:'videos',id:'v'}, {fetcher:async()=>({ok:false,status,
      json:async()=>({code,message:'https://secret.example/?signature=private'})})}),
    error => error.status===status && match.test(error.message) && !error.message.includes('private'))
  }
})

test('request timeout becomes a retryable message', async () => {
  await assert.rejects(fetchPlayback({kind:'videos',id:'v'}, {timeoutMs:5,fetcher:(_, {signal}) =>
    new Promise((resolve,reject)=>signal.addEventListener('abort',()=>reject(new DOMException('Aborted','AbortError'))))}), /超时/)
})

test('metadata gate converts milliseconds to seconds and keeps original-video duration', async () => {
  const {player,video}=harness()
  await player.open({segmentId:'segment-1'})
  player.seekWhenReady(); assert.equal(video.currentTime,0)
  video.readyState=1; player.seekWhenReady()
  assert.equal(video.currentTime,12.34); assert.equal(player.positionMs.value,12340)
  assert.equal(player.info.value.videoDurationMs,60000); assert.equal(player.info.value.durationMs,11660)
  assert.equal(video.paused,true)
})

test('timeupdate/play/pause observations do not fetch again or claim persisted evidence', async () => {
  const {player,video,requests,events}=harness()
  await player.open({segmentId:'segment-1',source:'assistant',sectionId:'unverified'})
  video.readyState=1;video.currentTime=17.125
  for (const kind of ['play','position','pause','waiting','seeked']) player.notify(kind)
  assert.equal(requests.length,1);assert.equal(events.length,5)
  assert.equal(events[0].positionMs,17125);assert.equal(events[0].source,'assistant')
  assert.equal(events[0].sectionId,'unverified')
  for (const key of ['studentId','playUrl','accepted','completed','effectiveDurationMs']) assert.ok(!(key in events[0]))
})

test('clip end only shows prompt, continuation does not stop at segment boundary', async () => {
  const {player,video,requests}=harness()
  await player.open({segmentId:'segment-1'})
  video.readyState=1;video.paused=false;video.currentTime=24.1;player.notify('position')
  assert.equal(player.clipEnded.value,true);assert.equal(video.paused,false)
  await player.continueVideo();assert.equal(player.clipEnded.value,false)
  video.currentTime=38;player.notify('position');assert.equal(player.positionMs.value,38000)
  assert.equal(requests.length,1)
})

test('refresh keeps position beyond clip end and recreates media even when signed URL repeats', async () => {
  const {player,video}=harness()
  await player.open({segmentId:'segment-1'})
  video.readyState=1;video.currentTime=35.123
  const key=player.mediaKey.value
  await player.refresh(); assert.equal(player.mediaKey.value,key+1)
  video.currentTime=0;player.seekWhenReady()
  assert.equal(video.currentTime,35.123);assert.equal(video.paused,true)
})

test('failed refresh followed by retry still preserves the saved position', async () => {
  let calls=0
  const {player,video}=harness(async()=>{if(++calls===2)throw new Error('offline');return fixture()})
  await player.open({segmentId:'segment-1'});video.readyState=1;video.currentTime=20.5
  await player.refresh();assert.equal(player.error.value,'offline');assert.equal(player.info.value,null)
  video.readyState=0;video.currentTime=0;await player.refresh()
  video.readyState=1;player.seekWhenReady();assert.equal(video.currentTime,20.5)
})

test('route change and disposal reject late responses and cancel the previous request', async () => {
  let release
  const {player,requests}=harness(async target => target.id==='old' ? new Promise(resolve=>{release=resolve}) : fixture({segmentId:target.id}))
  const old=player.open({segmentId:'old'})
  await player.open({segmentId:'new'})
  assert.equal(requests[0][1].signal.aborted,true)
  release(fixture({segmentId:'old'}));await old
  assert.equal(player.info.value.segmentId,'new')
  const pending=player.open({segmentId:'old'});player.dispose();release(fixture());await pending
  assert.equal(player.info.value,null)
})

test('no ID and malformed query do not request media or offer a dead retry action', async () => {
  const {player,requests}=harness()
  await player.open({});assert.equal(player.info.value,null)
  await player.open({videoId:'v',segmentId:'s'})
  assert.match(player.error.value,/只提供/);assert.equal(requests.length,0);assert.equal(player.canRetry.value,false)
})

test('opening the same segment afresh starts at the official start instead of a fake saved progress', async () => {
  const {player,video}=harness()
  await player.open({segmentId:'segment-1'});video.readyState=1;video.currentTime=19;player.notify('position')
  await player.open({segmentId:'segment-1'});player.seekWhenReady()
  assert.equal(video.currentTime,12.34)
})

test('media failure and mismatched duration provide actionable errors without retry loops', async () => {
  const {player,video,requests}=harness()
  await player.open({segmentId:'segment-1'});video.readyState=1;video.duration=5
  player.seekWhenReady();assert.match(player.mediaError.value,/长度/)
  player.onMediaError();assert.match(player.mediaError.value,/刷新/)
  assert.equal(requests.length,1)
})

test('expiry is driven by a clock and does not silently refetch', async () => {
  let clock=0,calls=0
  const player=createPlaybackController({getVideo:()=>null,now:()=>clock,request:async()=>{calls++;return fixture({expiresAt:'1970-01-01T00:00:01Z'})}})
  await player.open({segmentId:'segment-1'});assert.equal(player.expired.value,false)
  clock=1001;player.updateClock();assert.equal(player.expired.value,true);assert.equal(calls,1)
  assert.equal(formatTime(186000),'03:06')
})

test('full-video segment catalog validates identities and ranges', () => {
  const segment = fixture()
  const full = fixture({ segmentId: null, startMs: 0, endMs: 60000, durationMs: 60000, segments: [segment] })
  const target = { kind: 'videos', id: 'video-1' }
  assert.equal(validatePlayback(full, target).segments.length, 1)
  for (const changes of [{ videoId: 'other' }, { endMs: 70000 }, { startMs: -1 }, { knowledgePoints: 'bad' }]) {
    assert.throws(() => validatePlayback({ ...full, segments: [{ ...segment, ...changes }] }, target), PlaybackError)
  }
  assert.throws(() => validatePlayback({ ...full, segments: [segment, segment] }, target), PlaybackError)
})

test('catalog selection seeks in the current video without fetching or changing target', async () => {
  const segment = fixture()
  const h = harness(() => fixture({ segmentId: null, startMs: 0, endMs: 60000, durationMs: 60000, segments: [segment] }))
  await h.player.open({ videoId: 'video-1', source: 'course', courseId: 'c1' })
  h.video.readyState = 1
  h.player.seekWhenReady()
  h.player.seekToSegment('segment-1')
  assert.equal(h.video.currentTime, 12.34)
  assert.equal(h.player.info.value.segmentId, null)
  assert.equal(h.requests.length, 1)
  assert.equal(h.events.at(-1).courseId, 'c1')
  h.player.seekToSegment('missing')
  assert.equal(h.video.currentTime, 12.34)
})

test('segment entry keeps its initial offset and exposes the full catalog for navigation', async () => {
  const first = fixture()
  const second = fixture({ segmentId: 'segment-2', title: '第二段', startMs: 30000, endMs: 50000, durationMs: 20000 })
  const data = fixture({ segments: [first, second] })
  validatePlayback(data, { kind: 'segments', id: 'segment-1' })
  const h = harness(() => data)
  await h.player.open({ segmentId: 'segment-1', source: 'assistant' })
  h.video.readyState = 1
  h.player.seekWhenReady()
  assert.equal(h.video.currentTime, 12.34)
  h.player.seekToSegment('segment-2')
  assert.equal(h.video.currentTime, 30)
  assert.equal(h.requests.length, 1)
  assert.equal(h.events.at(-1).source, 'assistant')
  assert.equal(Boolean(h.player.clipEnded.value), false)
})
