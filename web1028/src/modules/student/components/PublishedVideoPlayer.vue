<script setup>
import { onBeforeUnmount, reactive, ref, watch } from 'vue'
import { createPlaybackController, formatTime } from '../playback/controller.js'
import { createLearningRecorder } from '../learning/recorder.js'
import VideoNotes from './VideoNotes.vue'
import { sessionUser } from '../../../auth/session.js'

const props = defineProps({ target: { type: Object, required: true } })
const emit = defineEmits(['playback-event', 'learning-saved'])
const video = ref(null)
const expandedSegments = ref(new Set())
function toggleSegment(id) {
  const next = new Set(expandedSegments.value)
  if (next.has(id)) next.delete(id)
  else next.add(id)
  expandedSegments.value = next
}
const learning = reactive({ tracking: false, pending: 0, error: '', note: '', completionNotice: '', saved: false, completed: false })
const recorder = createLearningRecorder({ getVideo: () => video.value,
  getOwner: () => sessionUser.value?.role === 'student' ? sessionUser.value.id : null,
  onState: state => {
    const saved = learning.pending > 0 && state.pending === 0 && state.saved
    Object.assign(learning, state)
    if (saved) emit('learning-saved')
  } })
const playback = createPlaybackController({ getVideo: () => video.value, prepare: recorder.prepare,
  observe: event => { recorder.observe(event); emit('playback-event', event) } })
const { info, loading, error, errorStatus, mediaError, notice, positionMs, mediaKey, expired, clipEnded, canRetry } = playback
watch(() => JSON.stringify(props.target), () => { expandedSegments.value = new Set(); recorder.stop(); playback.open(props.target) }, { immediate: true })
const clock = setInterval(playback.updateClock, 1000)
const sampler = setInterval(recorder.tick, 1000)
document.addEventListener('visibilitychange', recorder.visibility)
window.addEventListener('pagehide', recorder.stop)
window.addEventListener('online', recorder.retry)
onBeforeUnmount(() => { recorder.stop(); clearInterval(clock); clearInterval(sampler); playback.dispose()
  document.removeEventListener('visibilitychange', recorder.visibility)
  window.removeEventListener('pagehide', recorder.stop); window.removeEventListener('online', recorder.retry) })
function mediaEvent(event, action) {
  if (event.currentTarget === video.value) action()
}
const annotations = [ ['knowledgePoints', '知识点'], ['teachingRoles', '教学作用'], ['presentationModes', '呈现方式'] ]
</script>

<template>
  <section class="published-player" aria-label="正式视频播放器" :aria-busy="loading">
    <div v-if="loading" class="panel player-placeholder" role="status"><span class="loader"></span><h2>正在获取视频</h2><p>请稍候，正在准备播放信息。</p></div>
    <div v-else-if="error" class="panel player-placeholder error-panel" role="alert">
      <h2>{{ errorStatus === 401 ? '请重新登录' : '暂时无法播放' }}</h2><p>{{ error }}</p>
      <router-link v-if="errorStatus === 401" :to="{ path: '/login', query: { redirect: $route.fullPath } }" class="primary-button">前往登录</router-link>
      <button v-else-if="errorStatus !== 403 && canRetry" class="secondary-button" @click="playback.refresh">重试</button>
      <router-link to="/student/course-content" class="text-link">返回课程内容</router-link>
    </div>
    <div v-else-if="info" class="player-grid">
      <section class="panel video-panel">
        <header class="video-heading"><div><span class="resource-label">完整视频 · 已发布</span><h2>{{ info.videoTitle }}</h2></div></header>
        <video :key="mediaKey" ref="video" :src="info.playUrl" controls playsinline preload="metadata" :aria-label="info.videoTitle"
          @loadedmetadata="mediaEvent($event, playback.seekWhenReady)" @canplay="mediaEvent($event, playback.seekWhenReady)"
          @timeupdate="mediaEvent($event, () => playback.notify('position'))"
          @play="mediaEvent($event, () => playback.notify('play'))" @pause="mediaEvent($event, () => playback.notify('pause'))"
          @seeking="mediaEvent($event, () => playback.notify('seeking'))" @seeked="mediaEvent($event, () => playback.notify('seeked'))"
          @waiting="mediaEvent($event, () => playback.notify('waiting'))" @playing="mediaEvent($event, () => playback.notify('playing'))"
          @ended="mediaEvent($event, () => playback.notify('ended'))" @error="mediaEvent($event, playback.onMediaError)">
          您的浏览器不支持视频播放，请使用支持 HTML5 视频的浏览器。
        </video>
        <div class="player-tools"><span>当前位置 <strong>{{ formatTime(positionMs) }}</strong><span class="time-divider">/</span>原视频 {{ formatTime(info.videoDurationMs) }}</span>
          <button class="secondary-button" @click="playback.toStart">{{ info.segmentId ? '回到片段起点' : '回到视频开头' }}</button>
          <button class="secondary-button" @click="playback.refresh">刷新播放地址</button></div>
        <p v-if="mediaError" class="player-notice warning" role="alert">{{ mediaError }}</p>
        <p v-else-if="expired" class="player-notice warning" role="status">播放地址已到期。如播放中断，可刷新地址并保留当前位置。</p>
        <p v-if="notice" class="player-notice" role="status">{{ notice }}</p>
        <div v-if="clipEnded" class="clip-ended" role="status"><div><strong>本片段已结束</strong><p>可以继续观看原视频，或回到片段起点。</p></div><button class="primary-button" @click="playback.continueVideo">继续观看原视频</button></div>
        <div class="player-tools learning-status" aria-live="polite">
          <span>{{ learning.tracking ? (learning.pending ? `待保存 ${learning.pending} 条` : learning.saved ? '学习记录已保存' : '学习留痕已开启') : '未记录学习进度' }}</span>
          <button v-if="learning.tracking" class="primary-button" :disabled="learning.completed || learning.pending > 0" @click="recorder.complete">{{ learning.completed ? '已标记完成' : '标记本视频已完成' }}</button>
          <button v-if="learning.pending" class="secondary-button" @click="recorder.retry">重试保存</button>
        </div>
        <p v-if="learning.error" class="player-notice warning" role="alert">{{ learning.error }}</p>
        <p v-if="learning.completionNotice" class="player-notice warning" role="status">{{ learning.completionNotice }}</p>
        <p v-if="learning.blocked" class="player-notice warning">{{ learning.blocked }} 条旧会话记录因成员关系变化未入库，已保留在本标签页，不再自动提交。重新加入后请重新打开视频；新会话可正常保存。</p>
        <p class="playback-hint">{{ learning.note }} {{ info.segmentId ? '片段从指定起点播放；完整视频可恢复上次位置。' : '有效观看每15秒保存；暂停或离开时保存位置。' }}完成需主动标记，且有效观看达到片长的 80% 后由服务端核验；标记完成不代表已掌握。待保存记录在本标签页刷新后可重试，关闭标签页可能丢失。</p>
        <VideoNotes v-if="sessionUser?.role === 'student'"
          :key="sessionUser.id + ':' + info.videoId" :user-id="sessionUser.id"
          :video-id="info.videoId" :video-title="info.videoTitle"
          :position-ms="Math.min(positionMs, info.videoDurationMs)" @seek="playback.seekToPosition" />
      </section>
      <aside class="panel information-panel">
        <span class="eyebrow">视频信息</span><h2>了解这段内容</h2>
        <dl><div><dt>原视频</dt><dd>{{ info.videoTitle }}</dd></div>
          <div><dt>视频时长</dt><dd>{{ formatTime(info.videoDurationMs) }}</dd></div></dl>
        <p class="information-note">点击片段标题定位播放，点击右下角箭头查看详情。</p>
        <section class="segment-list" aria-label="视频片段目录">
          <h3>视频片段</h3>
          <p v-if="!info.segments?.length">暂无正式发布的片段。</p>
          <article v-for="segment in info.segments" :key="segment.segmentId" class="segment-card" :class="{ 'is-current': positionMs >= segment.startMs && positionMs < segment.endMs }">
            <button type="button" class="segment-seek" :aria-label="`跳转到${segment.title}，${formatTime(segment.startMs)}`" @click="playback.seekToSegment(segment.segmentId)">
              <strong>{{ segment.title }}</strong>
              <span>{{ formatTime(segment.startMs) }}—{{ formatTime(segment.endMs) }}</span>
            </button>
            <div v-if="expandedSegments.has(segment.segmentId)" :id="`segment-details-${segment.segmentId}`" class="segment-details">
              <h3>内容概括</h3><p>{{ segment.summary || '暂无概括' }}</p>
              <div v-for="[field, label] in annotations" :key="field" class="annotation"><h3>{{ label }}</h3><div v-if="segment[field]?.length" class="annotation-tags"><span v-for="(item, index) in segment[field]" :key="index">{{ item }}</span></div><p v-else>暂无标注</p></div>
            </div>
            <button type="button" class="segment-toggle" :aria-expanded="expandedSegments.has(segment.segmentId)" :aria-controls="`segment-details-${segment.segmentId}`" :aria-label="`${expandedSegments.has(segment.segmentId) ? '收起' : '展开'}${segment.title}的详情`" @click="toggleSegment(segment.segmentId)"><span aria-hidden="true">{{ expandedSegments.has(segment.segmentId) ? '⌃' : '⌄' }}</span></button>
          </article>
        </section>
      </aside>
    </div>
    <div v-else class="panel player-placeholder"><h2>选择一段内容开始观看</h2><p>从课程或片段引用进入，也可以在下方输入已有的资源编号。</p></div>
  </section>
</template>

<style scoped>
.segment-list{margin-top:24px}.segment-card{position:relative;margin-top:12px;padding-bottom:30px;background:#f5f6f8;border-radius:10px;overflow:hidden}.segment-card.is-current{background:#e8f2ff;box-shadow:inset 0 0 0 1px #bdd8ff}.segment-card.is-current .segment-seek:hover{background:#deecff}.segment-card.is-current .segment-seek strong{color:#245da8}.segment-seek{display:block;width:100%;padding:18px 16px 8px;text-align:left;border:0;background:transparent;color:var(--ink);cursor:pointer;font:inherit}.segment-seek strong{display:block;font-size:14px;line-height:1.6}.segment-seek>span{display:block;margin-top:8px;font-size:13px;color:var(--muted);font-variant-numeric:tabular-nums}.segment-seek:hover{background:#edf1f6}.segment-toggle{position:absolute;right:8px;bottom:4px;width:32px;height:28px;border:0;border-radius:5px;background:transparent;color:var(--muted);font-size:22px;cursor:pointer}.segment-toggle:hover{background:#e3e9f1;color:var(--ink)}.segment-seek:focus-visible,.segment-toggle:focus-visible{outline:2px solid var(--brand);outline-offset:-2px}.segment-details{padding:0 16px 10px}.segment-details h3{margin-top:14px}
.player-grid{display:grid;grid-template-columns:minmax(0,1fr) 290px;gap:20px;align-items:start}.video-panel{overflow:hidden;min-width:0}.video-heading{padding:22px 24px 18px}.video-heading h2{font-size:20px;line-height:1.5;margin:10px 0 0;overflow-wrap:anywhere}.resource-label{color:var(--brand);font-size:12px;font-weight:600}.video-panel video{display:block;width:100%;aspect-ratio:16/9;max-height:560px;background:#101827}.player-tools{display:flex;gap:10px;align-items:center;flex-wrap:wrap;padding:16px 20px}.player-tools>span{margin-right:auto;font-size:12px;color:var(--muted);font-variant-numeric:tabular-nums}.player-tools strong{color:var(--ink);margin-left:6px}.time-divider{margin:0 8px}.player-tools button{font-size:12px;padding:8px 10px}.player-notice{margin:0 20px 12px;padding:12px 14px;background:#eef5ff;border-radius:8px;font-size:13px;line-height:1.7}.player-notice.warning{background:#fff5df;color:#785719}.clip-ended{margin:0 20px 16px;padding:16px;display:flex;gap:12px;align-items:center;justify-content:space-between;background:#eef6f3;border-radius:8px}.clip-ended strong{font-size:14px}.clip-ended p{margin:6px 0 0;font-size:12px;color:var(--muted)}.playback-hint{padding:0 20px 18px;margin:0;color:var(--muted);font-size:12px;line-height:1.8}.information-panel{padding:24px;overflow-wrap:anywhere}.information-panel h2{font-size:17px;margin:10px 0 20px}.information-panel h3{font-size:13px;margin:20px 0 9px}.information-panel p{font-size:13px;line-height:1.8;color:var(--muted)}dl{margin:0}dl>div{padding:12px 0;border-bottom:1px solid var(--line)}dt{font-size:12px;color:var(--muted);margin-bottom:7px}dd{margin:0;font-size:14px;line-height:1.6}.annotation-tags{display:flex;flex-wrap:wrap;gap:6px}.annotation-tags span{font-size:12px;padding:5px 8px;background:#f0f4fa;border-radius:5px}.information-note{border-top:1px solid var(--line);padding-top:16px;margin-top:24px}.player-placeholder{text-align:center;padding:62px 24px}.player-placeholder h2{font-size:19px;margin:0 0 12px}.player-placeholder p{font-size:14px;color:var(--muted);line-height:1.8}.player-placeholder .text-link{display:block;margin-top:18px}.loader{display:inline-block;width:24px;height:24px;border:3px solid #e0e7f2;border-top-color:var(--brand);border-radius:50%;animation:spin 1s linear infinite;margin-bottom:16px}@keyframes spin{to{transform:rotate(360deg)}}@media(max-width:1100px){.player-grid{grid-template-columns:minmax(0,1fr)}.information-panel{padding:20px}.clip-ended{flex-wrap:wrap}}
</style>
