<script setup>
import { computed, onMounted, reactive, ref, watch } from 'vue'
import { useRoute, useRouter } from 'vue-router'
import { teachingRequest } from '../../teaching/api.js'
import { resourceRequest } from '../api.js'
import VideoReviewPanel from '../components/VideoReviewPanel.vue'
import DocumentBrowser from '../components/DocumentBrowser.vue'
import { teacherSelection } from '../../../auth/session.js'
const selectionMemory = teacherSelection('formal-resources')

const route = useRoute(), router = useRouter()
const tab = computed(() => ['题目', '文档'].includes(route.query.tab) ? route.query.tab : '视频与片段')
const categories = ref([]), categoryId = ref(''), categoryDetail = ref(null)
const videoResultId = computed(() =>
  route.query.categoryId === categoryId.value && typeof route.query.videoResultId === 'string' ? route.query.videoResultId : '')
const categoryError = ref('')
const questionType = ref(''), pointId = ref(''), uploadedBy = ref(''), questionIdInput = ref('')
const items = ref([]), uploaders = ref([]), total = ref(0), page = ref(1), pageSize = 20
const selected = ref(null), loading = ref(false), error = ref(''), detailError = ref('')
const points = computed(() => categoryDetail.value?.knowledgeSet?.points || [])
const emptyVideoFilters = () => ({ videoId: '', keyword: '', knowledgePoint: '', uploadedBy: '' })
const videoFilters = reactive(emptyVideoFilters())
const videos = ref([]), videoUploaders = ref([]), videoTotal = ref(0), videoPage = ref(1)
const videoPoints = ref([])
const videoLoading = ref(false), videoError = ref('')
let generation = 0, listRequest = 0, detailRequest = 0, videoRequest = 0

function setTab(value) {
  if (tab.value !== value) router.replace({ query: { ...route.query, tab: value, videoResultId: undefined } })
}
function typeLabel(value) { return value === 'multiple_choice' ? '多选题' : '单选题' }
function excerpt(stem) { return [...stem].slice(0, 28).join('') + ([...stem].length > 28 ? '…' : '') }
function optionLabel(index) { return String.fromCharCode(65 + index) }
function newQuestion() {
  router.push({ path: '/teacher/questions', query: categoryId.value ? { categoryId: categoryId.value } : {} })
}
function resetFilters() {
  questionType.value = ''; pointId.value = ''; uploadedBy.value = ''; questionIdInput.value = ''
  page.value = 1; loadQuestions()
}
async function selectCategory(id, syncQuery = true) {
  const current = ++generation
  categoryId.value = id
  selectionMemory.save({ categoryId: id })
  categoryDetail.value = null; items.value = []; selected.value = null
  loading.value = false; ++listRequest; ++detailRequest
  questionType.value = ''; pointId.value = ''; uploadedBy.value = ''; questionIdInput.value = ''
  page.value = 1; total.value = 0; error.value = ''; detailError.value = ''; uploaders.value = []; categoryError.value = ''
  ++videoRequest
  Object.assign(videoFilters, emptyVideoFilters())
  videos.value = []; videoUploaders.value = []; videoPoints.value = []; videoTotal.value = 0; videoPage.value = 1
  videoLoading.value = false; videoError.value = ''
  if (syncQuery) await router.replace({ query: {
    ...route.query, categoryId: id || undefined, questionId: undefined, videoResultId: undefined,
  } })
  if (current !== generation || !id) return
  const listing = loadActiveList()
  try {
    const detail = await teachingRequest(`/api/teacher/course-categories/${encodeURIComponent(id)}`)
    if (current !== generation) return
    categoryDetail.value = detail
  } catch (caught) { if (current === generation) categoryError.value = caught.message }
  await listing
}
async function loadVideos() {
  if (!categoryId.value) return
  const current = generation, requestNo = ++videoRequest
  videoLoading.value = true; videoError.value = ''
  const params = new URLSearchParams({ categoryId: categoryId.value, page: String(videoPage.value), pageSize: String(pageSize) })
  for (const [name, value] of Object.entries(videoFilters)) {
    if (value.trim()) params.set(name, value.trim())
  }
  try {
    const result = await resourceRequest(`/published-videos?${params}`)
    if (current !== generation || requestNo !== videoRequest) return
    videos.value = result.items
    videoTotal.value = result.total
    videoUploaders.value = result.uploaders
    videoPoints.value = result.knowledgePoints
  } catch (caught) {
    if (current === generation && requestNo === videoRequest) videoError.value = caught.message
  } finally {
    if (current === generation && requestNo === videoRequest) videoLoading.value = false
  }
}
function loadActiveList() {
  if (tab.value === '文档') return Promise.resolve()
  return tab.value === '题目' ? loadQuestions() : loadVideos()
}
function filterVideos() {
  videoPage.value = 1
  loadVideos()
}
function resetVideoFilters() {
  Object.assign(videoFilters, emptyVideoFilters())
  filterVideos()
}
function moveVideoPage(offset) {
  videoPage.value += offset
  loadVideos()
}
function videoLocation(resultId) {
  return { query: { ...route.query, categoryId: categoryId.value, tab: '视频与片段', videoResultId: resultId } }
}
async function loadQuestions() {
  if (!categoryId.value) return
  const current = generation, requestNo = ++listRequest, requestedPage = page.value
  loading.value = true; error.value = ''
  const params = new URLSearchParams({ categoryId: categoryId.value, page: String(requestedPage), pageSize: String(pageSize) })
  if (questionType.value) params.set('questionType', questionType.value)
  if (pointId.value) params.set('pointId', pointId.value)
  if (uploadedBy.value) params.set('uploadedBy', uploadedBy.value)
  if (questionIdInput.value.trim()) params.set('questionId', questionIdInput.value.trim())
  try {
    const result = await resourceRequest(`/questions?${params}`)
    if (current === generation && requestNo === listRequest && requestedPage === page.value) {
      items.value = result.items; total.value = result.total; uploaders.value = result.uploaders
    }
  } catch (caught) { if (current === generation && requestNo === listRequest) error.value = caught.message }
  finally { if (current === generation && requestNo === listRequest) loading.value = false }
}
async function openQuestion(id) {
  const current = generation, requestNo = ++detailRequest
  selected.value = null; detailError.value = ''
  try {
    const result = await resourceRequest(`/questions/${encodeURIComponent(id)}`)
    if (current === generation && requestNo === detailRequest && result.categoryId === categoryId.value) selected.value = result
  } catch (caught) { if (current === generation && requestNo === detailRequest) detailError.value = caught.message }
}
async function movePage(offset) { page.value += offset; selected.value = null; await loadQuestions() }
function filterChanged() { page.value = 1; loadQuestions() }
watch(tab, loadActiveList)
onMounted(async () => {
  try {
    categories.value = (await teachingRequest('/api/teacher/course-categories')).items
    const requested = selectionMemory.category(route.query, categories.value)
    const openId = String(route.query.questionId || '')
    if (requested && categories.value.some(category => category.categoryId === requested)) {
      await selectCategory(requested, false)
      if (openId) await openQuestion(openId)
    }
  } catch (caught) { categoryError.value = caught.message }
})
</script>

<template>
  <div class="page-container question-library">
    <header class="page-heading"><div><h1>正式资源库</h1><p>浏览课程类别中的正式资源。</p></div></header>
    <section class="panel context-panel">
      <label for="library-category">课程类别</label>
      <select id="library-category" :value="categoryId" @change="selectCategory($event.target.value)">
        <option value="">请选择课程类别</option>
        <option v-for="category in categories" :key="category.categoryId" :value="category.categoryId">{{ category.name }}</option>
      </select>
      <p v-if="categoryError" class="error" role="alert">{{ categoryError }}</p>
    </section>
    <div class="tabs" role="tablist" aria-label="资源类型">
      <button v-for="name in ['视频与片段', '文档', '题目']" :key="name" type="button" role="tab"
        :aria-selected="tab === name" :class="{ active: tab === name }" @click="setTab(name)">{{ name }}</button>
    </div>
    <template v-if="tab === '视频与片段'">
      <section v-if="categoryId && videoResultId" aria-label="正式视频内容">
        <RouterLink class="link-button" :to="videoLocation()">返回视频与片段</RouterLink>
        <VideoReviewPanel :key="`${categoryId}:${videoResultId}`" :result-id="videoResultId"
          :category-id="categoryId" published-only />
      </section>
      <section v-else class="panel question-panel" aria-label="视频与片段">
        <div class="section-head"><h2>视频与片段</h2></div>
        <p v-if="!categoryId" class="muted">选择课程类别后浏览正式视频。</p>
        <template v-else>
          <form class="filters" @submit.prevent="filterVideos">
            <label>视频 ID<input v-model="videoFilters.videoId" placeholder="输入完整或部分 ID" maxlength="128"></label>
            <label>视频名称<input v-model="videoFilters.keyword" placeholder="输入视频名称" maxlength="200"></label>
            <label>知识点<select v-model="videoFilters.knowledgePoint" @change="filterVideos">
              <option value="">全部知识点</option>
              <option v-for="point in videoPoints" :key="point" :value="point">{{ point }}</option>
            </select></label>
            <label>上传者<select v-model="videoFilters.uploadedBy" @change="filterVideos">
              <option value="">全部上传者</option>
              <option v-for="uploader in videoUploaders" :key="uploader.userId" :value="uploader.userId">{{ uploader.name }}（{{ uploader.userId }}）</option>
            </select></label>
            <button type="submit">筛选</button><button type="button" @click="resetVideoFilters">重置</button>
          </form>
          <p v-if="videoError" role="alert" class="error">{{ videoError }} <button type="button" @click="loadVideos">重试</button></p>
          <p v-else-if="videoLoading" role="status">正在加载正式视频…</p>
          <p v-else-if="!videos.length" class="muted">当前筛选下没有正式视频。</p>
          <div v-else class="table-wrap"><table>
            <thead><tr><th>视频 ID</th><th>视频名称</th><th>知识点</th><th>上传者</th><th scope="col">操作</th></tr></thead>
            <tbody><tr v-for="video in videos" :key="video.videoId">
              <td class="resource-id">{{ video.videoId }}</td><td>{{ video.title }}</td>
              <td>{{ video.videoKnowledgePoints.join('、') || '—' }}</td><td>{{ video.uploaderName || '—' }}</td>
              <td><RouterLink class="link-button" :to="videoLocation(video.resultId)">查看正式内容</RouterLink></td>
            </tr></tbody>
          </table></div>
          <div v-if="videoTotal > pageSize" class="pagination"><span>共 {{ videoTotal }} 个视频 · 第 {{ videoPage }} 页</span><div>
            <button type="button" :disabled="videoPage <= 1 || videoLoading" @click="moveVideoPage(-1)">上一页</button>
            <button type="button" :disabled="videoPage * pageSize >= videoTotal || videoLoading" @click="moveVideoPage(1)">下一页</button>
          </div></div>
        </template>
      </section>
    </template>
    <section v-else-if="tab === '文档'" class="panel question-panel" aria-label="正式文档">
      <div class="section-head"><h2>文档</h2><RouterLink class="link-button" :to="{ path: '/teacher/document-intake', query: categoryId ? { categoryId } : {} }">上传文档</RouterLink></div>
      <DocumentBrowser :category-id="categoryId" />
    </section>
    <section v-else class="panel question-panel" aria-label="正式题目">
      <div class="section-head"><h2>题目</h2><button type="button" class="primary" @click="newQuestion">新建题目</button></div>
      <p v-if="!categoryId" class="muted">选择课程类别后浏览题目。</p>
      <template v-else>
        <form class="filters" @submit.prevent="page = 1; loadQuestions()">
          <label>题型<select v-model="questionType" @change="filterChanged"><option value="">全部题型</option><option value="single_choice">单选题</option><option value="multiple_choice">多选题</option></select></label>
          <label>知识点<select v-model="pointId" @change="filterChanged"><option value="">全部知识点</option><option v-for="point in points" :key="point.pointId" :value="point.pointId">{{ point.name }}</option></select></label>
          <label>上传者<select v-model="uploadedBy" @change="filterChanged"><option value="">全部上传者</option><option v-for="uploader in uploaders" :key="uploader.userId" :value="uploader.userId">{{ uploader.name }}（{{ uploader.userId }}）</option></select></label>
          <label>题目 ID<input v-model="questionIdInput" placeholder="输入完整或部分 ID" maxlength="128"></label>
          <button type="submit">筛选</button><button type="button" @click="resetFilters">重置</button>
        </form>
        <p v-if="error" role="alert" class="error">{{ error }} <button type="button" @click="loadQuestions">重试</button></p>
        <p v-else-if="loading" role="status">正在加载题目…</p>
        <p v-else-if="!items.length" class="muted">当前筛选下没有正式题目。</p>
        <div v-else class="table-wrap"><table><thead><tr><th>题目 ID</th><th>题型</th><th>题干</th><th>知识点</th><th>上传者</th></tr></thead>
          <tbody><tr v-for="item in items" :key="item.questionId" class="question-row" @click="openQuestion(item.questionId)"><td><button type="button" class="link-button" @click.stop="openQuestion(item.questionId)">{{ item.questionId }}</button></td><td>{{ typeLabel(item.questionType) }}</td><td>{{ excerpt(item.stem) }}</td><td>{{ item.knowledgePoints.map(point => point.name).join('、') || '—' }}</td><td>{{ item.uploaderName }}</td></tr></tbody>
        </table></div>
        <div v-if="total > pageSize" class="pagination"><span>共 {{ total }} 题 · 第 {{ page }} 页</span><div><button type="button" :disabled="page <= 1 || loading" @click="movePage(-1)">上一页</button><button type="button" :disabled="page * pageSize >= total || loading" @click="movePage(1)">下一页</button></div></div>
        <p v-if="detailError" role="alert" class="error">{{ detailError }}</p>
        <section v-if="selected" class="detail" aria-label="题目详情"><div class="section-head"><h3>题目详情</h3><button type="button" @click="selected = null">关闭</button></div>
          <p class="muted">{{ selected.questionId }} · {{ typeLabel(selected.questionType) }} · 上传者 {{ selected.uploaderName }}</p>
          <p class="stem">{{ selected.stem }}</p>
          <ol class="options"><li v-for="(option, index) in selected.options" :key="option.option_id" :class="{ correct: selected.correctOptionIds.includes(option.option_id) }"><span>{{ optionLabel(index) }}.</span> {{ option.text }}<strong v-if="selected.correctOptionIds.includes(option.option_id)">正确答案</strong></li></ol>
          <p><strong>知识点：</strong>{{ selected.knowledgePoints.map(point => point.name).join('、') || '—' }}</p>
          <p><strong>解析：</strong>{{ selected.explanation || '未提供' }}</p>
        </section>
      </template>
    </section>
  </div>
</template>

<style scoped>
.question-library{display:grid;gap:16px}.page-heading p,.muted{color:var(--muted)}.context-panel,.question-panel{padding:22px}.context-panel{display:flex;align-items:center;gap:14px}.context-panel label,.filters label{font-size:13px;font-weight:600}.context-panel select{min-width:260px}.tabs{display:flex;gap:8px}.tabs button{border:1px solid var(--line);background:white;padding:10px 18px;border-radius:8px}.tabs button.active{background:#e9f2ff;color:#174882;border-color:#8ab2e8;font-weight:700}.section-head,.pagination{display:flex;align-items:center;justify-content:space-between;gap:12px}.section-head h2,.section-head h3{margin:0}.filters{display:flex;flex-wrap:wrap;align-items:end;gap:12px;margin:18px 0}.filters label{display:grid;gap:6px}.filters select,.filters input{min-width:150px;max-width:240px}.filters button,.pagination button,.section-head button:not(.primary){padding:9px 12px;border:1px solid var(--line);background:white;border-radius:7px}.primary{padding:10px 15px;border:0;border-radius:7px;background:#2364ad;color:white}.question-library input,.question-library select{padding:9px;border:1px solid var(--line);border-radius:7px;background:white}.table-wrap{overflow:auto}table{width:100%;border-collapse:collapse;font-size:13px}th,td{text-align:left;padding:12px;border-bottom:1px solid var(--line);vertical-align:top}th{color:var(--muted);white-space:nowrap}td:first-child{min-width:180px}.resource-id{overflow-wrap:anywhere;max-width:250px}td:last-child a{white-space:nowrap}.question-row{cursor:pointer}.question-row:hover{background:#f7faff}.link-button{border:0;background:none;padding:0;color:#145aa6;text-align:left;cursor:pointer;overflow-wrap:anywhere}.detail{border-top:1px solid var(--line);margin-top:24px;padding-top:20px;line-height:1.7}.stem{font-weight:650;white-space:pre-wrap}.options{list-style:none;padding:0;display:grid;gap:8px}.options li{padding:9px 12px;border-radius:7px;background:#f7f9fc}.options li.correct{background:#e9f6ed}.options li span{display:inline-block;min-width:24px}.options strong{font-size:12px;margin-left:12px;color:#19713b}.error{color:#a22}.pagination{margin-top:16px;font-size:13px}@media(max-width:650px){.context-panel{align-items:stretch;flex-direction:column}.context-panel select{min-width:0;width:100%}.question-panel{padding:16px}}
</style>
