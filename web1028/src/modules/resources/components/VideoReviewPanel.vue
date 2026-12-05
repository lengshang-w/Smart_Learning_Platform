<script setup>
import { onMounted, ref } from 'vue'
import AppIcon from '../../../components/AppIcon.vue'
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
  editing.value = false; confirmed.value = false; selected.value = null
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
    <header class="review-heading">
      <h2 tabindex="-1">{{ detail?.title || (publishedOnly ? '正式视频内容' : '视频审核') }}</h2>
      <span v-if="detail" class="review-status" :class="detail.reviewStatus">{{ { draft: '待审核草稿', publishing: '可恢复发布', published: '已正式发布' }[detail.reviewStatus] }}</span>
    </header>
    <p v-if="loadingDetail" role="status">正在加载视频内容…</p>
    <p v-if="notice" class="notice" role="status">{{ notice }}</p>
    <button v-if="!loadingDetail && !detail" type="button" @click="openReview">重试</button>
    <template v-if="detail">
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
      <section v-if="!editing && detail.content.segments.length" class="review-segments" aria-label="视频片段">
        <h3>视频片段 <small>{{ detail.content.segments.length }} 个</small></h3>
        <article v-for="(segment, index) in detail.content.segments" :key="segment.draftSegmentId" class="review-segment">
          <h4><button type="button" class="teacher-row segment-row" :aria-expanded="(selected ?? 0) === index" @click="selectSegment(segment, index)">
            <span>{{ segment.title }}</span><span class="segment-time">{{ formatTime(segment.startMs) }}—{{ formatTime(segment.endMs) }}</span><AppIcon name="chevron" :size="14" />
          </button></h4>
          <dl v-if="(selected ?? 0) === index" class="segment-details">
            <div><dt>概括</dt><dd>{{ segment.summary }}</dd></div>
            <div><dt>知识点</dt><dd>{{ segment.knowledgePoints.join('、') || '未匹配' }}</dd></div>
            <div><dt>教学作用</dt><dd>{{ segment.teachingRoles.join('、') || '无' }}</dd></div>
            <div><dt>呈现方式</dt><dd>{{ segment.presentationModes.join('、') || '无' }}</dd></div>
            <div v-if="formal?.segments[index]"><dt>正式片段 ID</dt><dd>{{ formal.segments[index].segment_id }}</dd></div>
          </dl>
        </article>
      </section>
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
.review-heading { display: flex; align-items: center; flex-wrap: wrap; gap: 8px 12px; }
.review-status { padding: 3px 7px; border-radius: 6px; background: var(--teacher-quiet); color: var(--muted); font-size: 12px; }
.review-status.published { background: #edf7f1; color: #326c45; }
.review-segments { margin-top: 18px; }
.review-segments > h3 { margin-bottom: 8px; font-size: 15px; }
.review-segments small, .segment-time { color: var(--muted); font-size: 12px; font-weight: 400; }
.review-segments .review-segment { padding: 0; }
.review-segment h4 { margin: 0; }
.review-segment .segment-row { display: flex; width: 100%; min-height: 40px; align-items: center; gap: 10px; padding: 8px 10px; border: 0; border-radius: 6px; background: var(--surface); color: var(--ink); text-align: left; font: inherit; font-size: 14px; cursor: pointer; }
.review-segment .segment-row:hover { background: var(--teacher-quiet); }
.segment-row > span:first-child { flex: 1; overflow-wrap: anywhere; }
.segment-time, .segment-row svg { flex-shrink: 0; }
.segment-row[aria-expanded='true'] svg { transform: rotate(90deg); }
.segment-details { margin: 0; padding: 8px 12px; font-size: 13px; }
.segment-details div { display: grid; grid-template-columns: minmax(70px, auto) minmax(0, 1fr); gap: 8px; padding: 4px 0; }
.segment-details dt { color: var(--muted); }
.segment-details dd { margin: 0; overflow-wrap: anywhere; }
.video-knowledge{padding:16px;margin:18px 0;background:#f2f6fc;border-radius:10px}.video-knowledge h3{font-size:14px;margin:0 0 12px}.video-knowledge-tags{display:flex;gap:8px;flex-wrap:wrap}.video-knowledge-tags span{padding:6px 10px;background:#e1edff;color:#275a9e;border-radius:6px;font-size:13px}.video-knowledge p{font-size:13px;color:var(--muted)}
.review-panel{padding:24px;margin-top:20px}.review-panel h2{font-size:18px}.review-panel p{font-size:13px;line-height:1.8;margin:8px 0;color:var(--muted)}.review-player video{display:block;width:100%;max-height:460px;background:#111;margin:16px 0;border-radius:8px}.review-segment{padding:16px;border-bottom:1px solid var(--line);overflow-wrap:anywhere}.review-segment h3{font-size:15px}.review-actions{display:flex;gap:14px;align-items:center;flex-wrap:wrap;margin-top:20px}.review-actions label{width:100%;font-size:13px}.notice{padding:12px;background:#fff7e7;border-radius:8px}
</style>
