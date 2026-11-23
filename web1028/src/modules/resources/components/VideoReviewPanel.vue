<script setup>
import { onMounted, ref } from 'vue'
import VideoDraftEditor from './VideoDraftEditor.vue'
const props = defineProps({
  resultId: { type: String, required: true },
  categoryId: { type: String, default: '' },
  publishedOnly: { type: Boolean, default: false },
  analysisActive: { type: Boolean, default: false },
  reanalyzing: { type: Boolean, default: false },
})
const emit = defineEmits(['changed', 'reanalyze', 'bound'])
const detail = ref(null), player = ref(null), playback = ref(null), notice = ref('')
const loadingUrl = ref(false), publishing = ref(false), confirmed = ref(false), selected = ref(null), editing = ref(false)
const pendingSeekMs = ref(null), formal = ref(null)
const loadingDetail = ref(true)
const formatTime = ms => `${String(Math.floor(ms / 60000)).padStart(2, '0')}:${String(Math.floor(ms / 1000) % 60).padStart(2, '0')}`
const formatWarning = text => text.replace(/(\d+)—(\d+) ms/g, (_, start, end) => `${formatTime(Number(start))}—${formatTime(Number(end))}`)
async function request(path, options = {}) {
  const query = props.categoryId ? `?categoryId=${encodeURIComponent(props.categoryId)}` : ''
  const response = await fetch(`/api/resources${path}${query}`, { credentials: 'same-origin', ...options })
  const data = await response.json().catch(() => ({}))
  if (!response.ok) throw new Error(data.message || data.detail || '请求失败，请稍后重试')
  return data
}
async function loadDetail() {
  if (props.publishedOnly) {
    formal.value = await request(`/publications/${props.resultId}`)
    const publication = formal.value
    detail.value = {
      title: publication.video_title,
      videoId: publication.video_id,
      publishedAt: publication.published_at,
      reviewStatus: 'published',
      content: {
        videoKnowledgePoints: publication.video_knowledge_points,
        warnings: publication.warnings,
        segments: publication.segments.map(segment => ({
          draftSegmentId: segment.segment_id,
          title: segment.title,
          startMs: segment.start_ms,
          endMs: segment.end_ms,
          summary: segment.summary,
          knowledgePoints: segment.knowledge_points,
          teachingRoles: segment.teaching_roles,
          presentationModes: segment.presentation_modes,
        })),
      },
    }
    return
  }
  detail.value = await request(`/analysis-results/${props.resultId}`)
  if (detail.value.reviewStatus === 'published') formal.value = await request(`/publications/${props.resultId}`)
}
async function refreshPlayback() {
  if (!detail.value || loadingUrl.value) return
  loadingUrl.value = true
  // Player seconds only cross the application boundary as integer milliseconds.
  if (pendingSeekMs.value === null && player.value?.readyState >= 1) pendingSeekMs.value = Math.round(player.value.currentTime * 1000)
  try { playback.value = await request(`/videos/${detail.value.videoId}/playback`) }
  catch (error) { notice.value = error.message }
  finally { loadingUrl.value = false }
}
function seekWhenReady() {
  if (pendingSeekMs.value === null || !player.value || player.value.readyState < 1) return
  try { player.value.currentTime = pendingSeekMs.value / 1000; pendingSeekMs.value = null }
  catch { notice.value = '视频暂时无法定位，请等待加载完成或刷新播放地址。' }
}
function selectSegment(segment, index) {
  selected.value = index; pendingSeekMs.value = segment.startMs
  seekWhenReady()
  if (!playback.value && !loadingUrl.value) refreshPlayback()
}
function seekToMs(position) {
  pendingSeekMs.value = position
  seekWhenReady()
  if (!playback.value && !loadingUrl.value) refreshPlayback()
}
function currentPlayerMs() {
  return player.value?.readyState >= 1 && Number.isFinite(player.value.currentTime)
    ? Math.round(player.value.currentTime * 1000) : null
}
function openEditor() {
  if (!detail.value?.editOptions || !Number.isInteger(detail.value.durationMs)) {
    notice.value = '编辑所需的候选项或视频时长未加载，请刷新页面并确认后端已更新。'
    return
  }
  confirmed.value = false
  editing.value = true
  notice.value = ''
}
async function draftSaved() {
  editing.value = false; confirmed.value = false
  try { await loadDetail(); notice.value = '草稿已保存，请重新播放核对后确认发布。'; emit('changed') }
  catch (error) { notice.value = error.message }
}
async function publish() {
  if (!confirmed.value || publishing.value) return
  if (!window.confirm('确认已核对原视频、片段时间与标注？发布后内容冻结，成为正式资源。')) return
  publishing.value = true; notice.value = ''
  try {
    const receipt = await request(`/analysis-results/${props.resultId}/publish`, { method: 'POST',
      headers: { 'Content-Type': 'application/json' }, body: JSON.stringify({ revision: detail.value.revision, confirmed: true }) })
    notice.value = receipt.bindingError ? `视频已发布，小节绑定未完成：${receipt.bindingError}` : '审核通过，已正式入库。'
    if (receipt.boundTarget) emit('bound', receipt.boundTarget)
  } catch (error) { notice.value = error.message }
  finally {
    try { await loadDetail(); emit('changed') } catch (error) { notice.value = error.message }
    publishing.value = false
  }
}
async function retryBinding() {
  publishing.value = true
  try {
    const receipt = await request(`/videos/${detail.value.videoId}/retry-section-binding`, { method: 'POST' })
    if (receipt.boundTarget) emit('bound', receipt.boundTarget)
    notice.value = ''
    await loadDetail()
    emit('changed')
  } catch (error) { notice.value = error.message }
  finally { publishing.value = false }
}
async function openReview() {
  loadingDetail.value = true
  notice.value = ''
  try { await loadDetail() }
  catch (error) { notice.value = error.message }
  finally { loadingDetail.value = false }
  if (detail.value) await refreshPlayback()
}
onMounted(openReview)
</script>

<template>
  <section class="panel review-panel" :aria-label="publishedOnly ? '正式视频详情' : '教师视频审核'">
    <h2>{{ publishedOnly ? '正式内容' : '教师播放核对与审核' }}<span v-if="detail"> · {{ detail.title }}</span></h2>
    <p v-if="loadingDetail" role="status">正在加载视频内容…</p>
    <p v-if="notice" class="notice" role="status">{{ notice }}</p>
    <button v-if="!loadingDetail && !detail" type="button" @click="openReview">重试</button>
    <template v-if="detail">
      <p>状态：{{ { draft: '待审核草稿', publishing: '发布未完成，可恢复', published: '已正式入库' }[detail.reviewStatus] }} · {{ detail.content.segments.length }} 个片段</p>
      <p v-if="detail.reviewStatus === 'draft'">请核对原视频、片段起止时间及标注；可编辑草稿或重新理解。</p>
      <p v-if="detail.reviewStatus === 'published'">发布内容已冻结 · {{ new Date(detail.publishedAt).toLocaleString() }}</p>
      <p v-if="detail.pendingTarget">待绑定小节：{{ detail.pendingTarget.courseName }} ／ {{ detail.pendingTarget.chapterTitle }} ／ {{ detail.pendingTarget.sectionTitle }}
        <button v-if="detail.reviewStatus === 'published'" :disabled="publishing" @click="retryBinding">重试绑定</button>
      </p>
      <p v-if="detail.publishError" class="notice">{{ detail.publishError }}</p>
      <section v-if="!editing" class="video-knowledge" aria-label="整视频知识点"><h3>整视频知识点</h3><div v-if="detail.content.videoKnowledgePoints?.length" class="video-knowledge-tags"><span v-for="point in detail.content.videoKnowledgePoints" :key="point">{{ point }}</span></div><p v-else>{{ detail.content.videoKnowledgePoints ? '未匹配到合适知识点' : '本次结果未生成整视频知识点' }}</p></section>
      <div class="review-player">
        <video v-if="playback?.playUrl" ref="player" :key="playback.playUrl" :src="playback.playUrl" controls preload="metadata"
          @loadedmetadata="seekWhenReady" @error="notice = '视频加载失败或地址已过期，请刷新播放地址后重试。'"></video>
        <button :disabled="loadingUrl" @click="refreshPlayback">{{ loadingUrl ? '正在获取…' : '刷新播放地址' }}</button>
        <p v-if="playback?.expiresAt">地址有效期至 {{ new Date(playback.expiresAt).toLocaleString() }}；点击片段复用当前地址。</p>
      </div>
      <VideoDraftEditor v-if="editing" :detail="detail" :category-id="categoryId" :get-current-time="currentPlayerMs" :seek-to="seekToMs"
        @saved="draftSaved" @cancel="editing = false" />
      <p v-for="(warning, index) in editing ? [] : detail.content.warnings" :key="index" class="notice">{{ formatWarning(warning) }}</p>
      <article v-for="(segment, index) in editing ? [] : detail.content.segments" :key="segment.draftSegmentId" class="review-segment" :class="{ selected: selected === index }">
        <h3><button :aria-pressed="selected === index" @click="selectSegment(segment, index)">{{ index + 1 }}. {{ segment.title }} · {{ formatTime(segment.startMs) }}—{{ formatTime(segment.endMs) }}</button></h3>
        <p>概括：{{ segment.summary }}</p>
        <p>知识点：{{ segment.knowledgePoints.join('、') || '未匹配' }}</p>
        <p>教学作用：{{ segment.teachingRoles.join('、') || '无' }}</p>
        <p>呈现方式：{{ segment.presentationModes.join('、') || '无' }}</p>
        <p v-if="formal?.segments[index]">正式片段 ID：{{ formal.segments[index].segment_id }}</p>
      </article>
      <div v-if="detail.reviewStatus !== 'published'" class="review-actions">
        <label><input v-model="confirmed" type="checkbox" :disabled="publishing || editing" />我已核对视频、片段时间和标注，确认审核通过</label>
        <button class="primary-button" :disabled="!confirmed || publishing || analysisActive || editing" @click="publish">{{ publishing ? '正在发布…' : detail.reviewStatus === 'publishing' ? '恢复发布' : '审核通过并正式入库' }}</button>
        <button v-if="detail.reviewStatus === 'draft' && !publishedOnly && !editing" :disabled="publishing || reanalyzing || analysisActive" @click="openEditor">编辑草稿</button>
        <button v-if="detail.reviewStatus === 'draft' && !publishedOnly" :disabled="publishing || reanalyzing || analysisActive || editing" @click="emit('reanalyze', detail.videoId)">{{ reanalyzing ? '正在创建任务…' : '重新理解' }}</button>
        <button v-if="detail.reviewStatus === 'draft'" :disabled="publishing" @click="confirmed = false; notice = '已保留未发布草稿，可稍后继续核对。'">暂不通过，保留草稿</button>
      </div>
    </template>
  </section>
</template>

<style scoped>
.video-knowledge{padding:16px;margin:18px 0;background:#f2f6fc;border-radius:10px}.video-knowledge h3{font-size:14px;margin:0 0 12px}.video-knowledge-tags{display:flex;gap:8px;flex-wrap:wrap}.video-knowledge-tags span{padding:6px 10px;background:#e1edff;color:#275a9e;border-radius:6px;font-size:13px}.video-knowledge p{font-size:13px;color:var(--muted)}
.review-panel{padding:24px;margin-top:20px}.review-panel h2{font-size:18px}.review-panel p{font-size:13px;line-height:1.8;margin:8px 0;color:var(--muted)}.review-player video{display:block;width:100%;max-height:460px;background:#111;margin:16px 0;border-radius:8px}.review-panel button{padding:9px 12px;border:1px solid var(--line);border-radius:6px;cursor:pointer}.review-segment{padding:16px;border-bottom:1px solid var(--line);overflow-wrap:anywhere}.review-segment.selected{background:#eef6ff}.review-segment h3{font-size:15px}.review-segment h3 button{text-align:left;background:transparent;color:inherit}.review-actions{display:flex;gap:14px;align-items:center;flex-wrap:wrap;margin-top:20px}.review-actions label{width:100%;font-size:13px}.notice{padding:12px;background:#fff7e7;border-radius:8px}.review-panel button:disabled{cursor:default;opacity:.55}
</style>
