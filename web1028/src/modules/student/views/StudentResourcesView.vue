<script setup>
import { onBeforeUnmount, onMounted, ref } from 'vue'
import { useRoute, useRouter } from 'vue-router'
import { fromStudentPage } from '../learning/navigation.js'
import { learningRequest } from '../learning/api.js'
import { playbackLocation } from '../playback/api.js'
import { formatTime } from '../playback/controller.js'
import { downloadDocument, formatBytes } from '../../resources/documents.js'

const route = useRoute(), router = useRouter()
const initial = key => typeof route.query[key] === 'string' ? route.query[key] : ''
const keyword = ref(initial('keyword')), point = ref(initial('point'))
const kind = ref(['video', 'document'].includes(initial('kind')) ? initial('kind') : 'segment')
const maxMinutes = ref(['3', '5', '15'].includes(initial('maxMinutes')) ? initial('maxMinutes') : '')
const mode = ref(initial('mode') === 'recommended' ? 'recommended' : 'all'), data = ref(null), points = ref([]), busy = ref(false), error = ref('')
const downloading = ref(''), downloadError = ref('')
const recommendationMessages = {
  no_assessments: '近 30 天内，当前已加入课程暂无有效正式测验成绩。',
  no_point_evidence: '近期测验已有成绩，相关题目暂无知识点标注。',
  no_weak_points: '近 30 天内已评估的知识点均达到薄弱参考线。',
  no_matching_resources: '已识别薄弱点，当前资源类型暂无匹配的正式资源。可切换资源类型。',
  filtered_out: '有匹配薄弱点的正式资源，但当前筛选条件没有命中。',
}
let request
async function load(page = 1, sync = true) {
  request?.abort()
  const controller = new AbortController()
  request = controller
  busy.value = true
  error.value = ''
  downloadError.value = ''
  try {
    const query = new URLSearchParams({ keyword: keyword.value.trim(), point: point.value,
      kind: kind.value, mode: mode.value, page })
    if (kind.value !== 'document' && maxMinutes.value) query.set('maxMinutes', maxMinutes.value)
    if (sync) {
      await router.replace({ query: Object.fromEntries([...query].filter(([key, value]) => value &&
        !(key === 'page' && value === '1') && !(key === 'kind' && value === 'segment') && !(key === 'mode' && value === 'all'))) })
    }
    const result = await learningRequest('/api/student/resources?' + query, undefined,
      { signal: AbortSignal.any([controller.signal, AbortSignal.timeout(10000)]) })
    if (request !== controller) return
    data.value = result
    points.value = result.knowledgePoints
  } catch (failure) {
    if (request === controller && !controller.signal.aborted) {
      data.value = null
      error.value = failure.status ? failure.message : '暂时无法读取资源，请检查连接后重试。'
    }
  } finally {
    if (request === controller) busy.value = false
  }
}
function switchMode(value) {
  mode.value = value
  load()
}
function changeKind() {
  point.value = ''
  load()
}
function playback(item) {
  return fromStudentPage(playbackLocation(item.segmentId ? { segmentId: item.segmentId, source: 'resource' }
    : { videoId: item.videoId, source: 'resource' }), route.fullPath)
}
function clearFilters() {
  keyword.value = ''
  point.value = ''
  maxMinutes.value = ''
  load()
}
async function getDocument(item) {
  if (downloading.value) return
  downloading.value = item.documentId
  downloadError.value = ''
  const [course, section, id] = [item.courseId, item.sectionId, item.documentId].map(encodeURIComponent)
  try {
    await downloadDocument('/api/student/courses/' + course + '/sections/' + section + '/documents/' + id + '/download')
  } catch (failure) { downloadError.value = failure.message }
  finally { downloading.value = '' }
}
onMounted(() => {
  const page = Number(initial('page'))
  load(Number.isSafeInteger(page) && page > 0 ? Math.min(page, 100000) : 1, false)
})
onBeforeUnmount(() => { const active = request; request = null; active?.abort() })
</script>

<template>
  <div class="page-container">
    <header class="page-heading">
      <div><h1>资源中心</h1><p class="page-description">搜索正式视频、片段和课程 PDF，或按测验薄弱点选择复习材料。</p></div>
    </header>
    <section class="panel resource-filters" aria-label="资源筛选">
      <div class="mode-buttons" aria-label="资源视图">
        <button class="secondary-button" :aria-pressed="mode === 'all'" @click="switchMode('all')">全部资源</button>
        <button class="secondary-button" :aria-pressed="mode === 'recommended'" @click="switchMode('recommended')">薄弱点推荐</button>
      </div>
      <form @submit.prevent="load()">
        <label>关键词<input v-model="keyword" maxlength="200" :placeholder="kind === 'document' ? '搜索标题、文件名或关联知识点' : '搜索标题、摘要或知识点'"></label>
        <label>资源类型<select v-model="kind" @change="changeKind"><option value="segment">视频片段</option><option value="video">完整视频</option><option value="document">PDF 文档</option></select></label>
        <label>知识点<select v-model="point" @change="load()"><option value="">全部知识点</option><option v-if="point && !points.includes(point)" :value="point">{{ point }}</option><option v-for="name in points" :key="name">{{ name }}</option></select></label>
        <label v-if="kind !== 'document'">最长时长<select v-model="maxMinutes" @change="load()"><option value="">不限</option><option value="3">3 分钟</option><option value="5">5 分钟</option><option value="15">15 分钟</option></select></label>
        <button class="primary-button" type="submit">搜索</button>
      </form>
      <p v-if="kind === 'document'" class="resource-hint">显示已加入课程的可下载 PDF。关联知识点来自同小节已发布视频的正式标注。</p>
    </section>
    <section class="resource-results" aria-label="学习资源列表" :aria-busy="busy">
      <p v-if="downloadError" role="alert">{{ downloadError }}</p>
      <p v-if="error" role="alert">{{ error }} <button class="secondary-button" @click="load()">重试</button></p>
      <p v-else-if="busy" role="status">正在读取学习资源…</p>
      <template v-else-if="data">
        <p role="status">找到 {{ data.total }} 项资源。<span v-if="data.unavailableCount"> 另有 {{ data.unavailableCount }} 个发布文件暂不可读。</span></p>
        <div v-if="!data.total && mode === 'recommended'" class="resource-empty">
          <p>{{ recommendationMessages[data.recommendationState] || '当前暂无匹配的复习资源。' }}</p>
          <button v-if="data.recommendationState === 'filtered_out'" class="secondary-button" @click="clearFilters">清除筛选</button>
          <button v-else class="secondary-button" @click="switchMode('all')">查看全部资源</button>
        </div>
        <p v-else-if="!data.total">暂无符合筛选条件的资源。</p>
        <div class="resource-grid">
          <article v-for="item in data.items" :key="item.documentId || item.segmentId || item.videoId" class="panel resource-card">
            <div class="resource-meta">{{ item.categoryName || '已发布资源' }} · {{ item.documentId ? 'PDF · ' + formatBytes(item.sizeBytes) : formatTime(item.durationMs) }}</div>
            <h2>{{ item.title }}</h2>
            <p v-if="item.documentId">{{ item.courseTitle }} · {{ item.sectionTitle }}</p>
            <p v-else-if="item.segmentId">{{ item.videoTitle }} · {{ formatTime(item.startMs) }}–{{ formatTime(item.endMs) }}</p>
            <p v-if="item.summary" class="resource-description">{{ item.summary }}</p>
            <p v-if="item.knowledgePoints.length"><template v-if="item.documentId">关联知识点 · </template>{{ item.knowledgePoints.slice(0, 3).join(' · ') }}</p>
            <p v-if="item.reason" class="recommendation">{{ item.reason }}</p>
            <button v-if="item.documentId" class="secondary-button" :disabled="!!downloading" @click="getDocument(item)">
              {{ downloading === item.documentId ? '获取中…' : '下载 PDF' }}
            </button>
            <router-link v-else class="secondary-button" :to="playback(item)">{{ item.segmentId ? '播放片段' : '观看视频' }}</router-link>
          </article>
        </div>
        <div v-if="data.total > data.pageSize" class="resource-pages">
          <button class="secondary-button" :disabled="data.page === 1" @click="load(data.page - 1)">上一页</button>
          <span>第 {{ data.page }} 页</span>
          <button class="secondary-button" :disabled="data.page * data.pageSize >= data.total" @click="load(data.page + 1)">下一页</button>
        </div>
      </template>
    </section>
  </div>
</template>

<style scoped>
.resource-filters, .resource-card { padding: 20px; }
.mode-buttons, form, .resource-pages { display: flex; flex-wrap: wrap; gap: 12px; align-items: end; }
.mode-buttons { margin-bottom: 16px; }
label { display: grid; gap: 6px; min-width: 0; font-size: 13px; }
.resource-grid { display: grid; grid-template-columns: repeat(auto-fit, minmax(min(285px, 100%), 1fr)); gap: 16px; }
.resource-card { overflow-wrap: anywhere; }
.resource-card h2 { margin: 8px 0; font-size: 17px; }
.resource-results p, .resource-meta { color: var(--muted); font-size: 13px; line-height: 1.65; }
.resource-description { display: -webkit-box; -webkit-line-clamp: 2; -webkit-box-orient: vertical; overflow: hidden; }
.resource-card .recommendation { color: var(--brand); }
.resource-pages { margin-top: 16px; }
.resource-hint { margin: 12px 0 0; color: var(--muted); font-size: 13px; }
.resource-empty { margin-bottom: 14px; }
</style>
