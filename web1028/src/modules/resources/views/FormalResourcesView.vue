<script setup>
import { computed, nextTick, onMounted, reactive, ref, watch } from 'vue'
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
const items = ref([]), uploaders = ref([]), total = ref(0), page = ref(1), questionPageSize = 12
const questionPageCount = computed(() => Math.ceil(total.value / questionPageSize))
const videoPageSize = 20
const selected = ref(null), loading = ref(false), error = ref(''), detailError = ref('')
const questionDialog = ref(null)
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
  const params = new URLSearchParams({ categoryId: categoryId.value, page: String(videoPage.value), pageSize: String(videoPageSize) })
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
  const params = new URLSearchParams({ categoryId: categoryId.value, page: String(requestedPage), pageSize: String(questionPageSize) })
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
    if (current !== generation || requestNo !== detailRequest || result.categoryId !== categoryId.value || tab.value !== '题目') return
    selected.value = result
    await nextTick()
    if (requestNo === detailRequest && questionDialog.value && !questionDialog.value.open) questionDialog.value.showModal()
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
    <header class="page-heading"><h1>正式资源库</h1></header>
    <section class="panel context-panel">
      <label for="library-category">课程类别</label>
      <select id="library-category" :value="categoryId" @change="selectCategory($event.target.value)">
        <option value="">请选择课程类别</option>
        <option v-for="category in categories" :key="category.categoryId" :value="category.categoryId">{{ category.name }}</option>
      </select>
      <p v-if="categoryError" class="error" role="alert">{{ categoryError }}</p>
    </section>
    <div class="teacher-tabs" role="tablist" aria-label="资源类型">
      <button v-for="name in ['视频与片段', '文档', '题目']" :key="name" type="button" role="tab"
        :aria-selected="tab === name" @click="setTab(name)">{{ name }}</button>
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
          <div v-else class="table-wrap"><table class="teacher-data-table">
            <thead><tr><th scope="col">视频名称</th><th scope="col">知识点</th><th scope="col">上传者</th><th scope="col">操作</th></tr></thead>
            <tbody><tr v-for="video in videos" :key="video.videoId">
              <th scope="row">{{ video.title }}<small class="resource-id">{{ video.videoId }}</small></th>
              <td>{{ video.videoKnowledgePoints.join('、') || '—' }}</td><td>{{ video.uploaderName || '—' }}</td>
              <td><RouterLink class="secondary-button" :to="videoLocation(video.resultId)">查看内容</RouterLink></td>
            </tr></tbody>
          </table></div>
          <div v-if="videoTotal > videoPageSize" class="pagination"><span>共 {{ videoTotal }} 个视频 · 第 {{ videoPage }} 页</span><div>
            <button type="button" :disabled="videoPage <= 1 || videoLoading" @click="moveVideoPage(-1)">上一页</button>
            <button type="button" :disabled="videoPage * videoPageSize >= videoTotal || videoLoading" @click="moveVideoPage(1)">下一页</button>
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
        <div v-else class="table-wrap"><table class="teacher-data-table"><thead><tr><th scope="col">题干</th><th scope="col">题型</th><th scope="col">知识点</th><th scope="col">上传者</th><th scope="col">操作</th></tr></thead>
          <tbody><tr v-for="item in items" :key="item.questionId">
            <th scope="row">{{ excerpt(item.stem) }}<small class="resource-id">{{ item.questionId }}</small></th>
            <td>{{ typeLabel(item.questionType) }}</td><td>{{ item.knowledgePoints.map(point => point.name).join('、') || '—' }}</td><td>{{ item.uploaderName }}</td>
            <td><button type="button" class="secondary-button" aria-haspopup="dialog" @click="openQuestion(item.questionId)">查看题目</button></td>
          </tr></tbody>
        </table></div>
        <div v-if="questionPageCount > 1" class="pagination"><span>共 {{ total }} 题 · 第 {{ page }} 页 / 共 {{ questionPageCount }} 页</span><div><button type="button" :disabled="page <= 1 || loading" @click="movePage(-1)">上一页</button><button type="button" :disabled="page >= questionPageCount || loading" @click="movePage(1)">下一页</button></div></div>
        <p v-if="detailError" role="alert" class="error">{{ detailError }}</p>
        <dialog ref="questionDialog" class="detail" aria-labelledby="resource-question-title" @close="selected = null">
          <template v-if="selected">
          <div class="section-head"><h3 id="resource-question-title">题目详情</h3><button type="button" autofocus @click="questionDialog.close()">关闭</button></div>
          <p class="muted">{{ selected.questionId }} · {{ typeLabel(selected.questionType) }} · 上传者 {{ selected.uploaderName }}</p>
          <p class="stem">{{ selected.stem }}</p>
          <ol class="options"><li v-for="(option, index) in selected.options" :key="option.option_id" :class="{ correct: selected.correctOptionIds.includes(option.option_id) }"><span>{{ optionLabel(index) }}.</span> {{ option.text }}<strong v-if="selected.correctOptionIds.includes(option.option_id)">正确答案</strong></li></ol>
          <p><strong>知识点：</strong>{{ selected.knowledgePoints.map(point => point.name).join('、') || '—' }}</p>
          <p><strong>解析：</strong>{{ selected.explanation || '未提供' }}</p>
          </template>
        </dialog>
      </template>
    </section>
  </div>
</template>

<style scoped>
.question-library { display: grid; gap: 14px; }
.question-library > .page-heading { margin-bottom: 0; }
.context-panel, .question-panel { padding: 16px; }
.context-panel, .section-head, .pagination { display: flex; align-items: center; flex-wrap: wrap; gap: 10px; }
.context-panel select { width: min(100%, 300px); }
.section-head, .pagination { justify-content: space-between; }
.section-head h2, .section-head h3 { margin: 0; font-size: 16px; }
.filters { display: flex; align-items: end; flex-wrap: wrap; gap: 10px; margin: 12px 0; }
.filters label { display: grid; gap: 5px; min-width: 130px; font-size: 13px; }
.filters select, .filters input { max-width: 230px; }
.table-wrap { overflow: auto; padding: 2px; }
table { min-width: 550px; }
th[scope=row] { min-width: 150px; overflow-wrap: anywhere; }
.resource-id { display: block; margin-top: 3px; font-weight: 400; }
td:last-child { white-space: nowrap; }
.pagination { margin-top: 12px; font-size: 13px; }
.pagination > div { display: flex; gap: 8px; }
.muted, .error { font-size: 13px; }
.muted { color: var(--muted); }
.error { color: #9e3f34; }
.detail { width: min(680px, calc(100vw - 32px)); max-height: 88dvh; margin: auto; padding: 16px; border: 1px solid var(--teacher-border); border-radius: 12px; color: var(--ink); line-height: 1.65; }
.detail::backdrop { background: rgb(30 35 54 / .45); }
.detail p { margin-top: 8px; overflow-wrap: anywhere; }
.stem { font-weight: 650; white-space: pre-wrap; }
.options { list-style: none; margin: 10px 0; padding: 0; display: grid; gap: 6px; }
.options li { padding: 8px 10px; border-radius: 7px; background: var(--teacher-quiet); overflow-wrap: anywhere; }
.options li.correct { background: #e9f6ed; }
.options li span { display: inline-block; min-width: 24px; }
.options strong { font-size: 12px; margin-left: 10px; color: #19713b; }
</style>
