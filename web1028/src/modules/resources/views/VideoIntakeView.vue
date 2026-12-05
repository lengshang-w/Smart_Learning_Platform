<script setup>
import { useRoute, useRouter } from 'vue-router'
import { computed, nextTick, onMounted, onBeforeUnmount, ref, watch } from 'vue'
import { teachingRequest } from '../../teaching/api.js'
import VideoReviewPanel from '../components/VideoReviewPanel.vue'
import ReanalysisDialog from '../components/ReanalysisDialog.vue'
import { teacherSelection } from '../../../auth/session.js'
const selectionMemory = teacherSelection('video-intake')
const analysisDialog = ref(null)
const route = useRoute(), router = useRouter()
const stages = ['视频上传', '分析任务', '草稿审核']
const stage = ref(stages[0]), stagePanel = ref(null), previewHeading = ref(null)
function setStage(value) {
  if (stage.value !== value) stagePanel.value?.querySelectorAll('video').forEach(video => video.pause())
  stage.value = value
}
const uploadTarget = computed(() => route.query.sectionId && route.query.courseId ? route.query : null)
const boundTarget = ref(null), bindingDialog = ref(null), fileInput = ref(null)
function showBound(target) {
  boundTarget.value = target
  bindingDialog.value.showModal()
}
function returnToCourse() {
  const { courseId, sectionId } = boundTarget.value
  router.push({ path: '/teacher/courses', query: { courseId, sectionId } })
}
async function continueUploading() {
  const target = boundTarget.value
  await router.replace({ path: '/teacher/video-intake', query: target })
  bindingDialog.value.close()
  boundTarget.value = null
  file.value = null
  if (fileInput.value) fileInput.value.value = ''
  title.value = ''; progress.value = 0; result.value = null; draft.value = null; message.value = ''
  setStage(stages[0])
  window.scrollTo(0, 0)
}
const file = ref(null), title = ref(''), busy = ref(false), progress = ref(0)
const message = ref(''), result = ref(null), pending = ref([]), videos = ref([]), config = ref(null)
const page = ref(1), total = ref(0)
const analysisConfig = ref(null), tasks = ref([]), taskPage = ref(1), taskTotal = ref(0)
const categories = ref([]), categoryId = ref(''), categoryLoading = ref(true), categoryError = ref('')
const candidatePool = computed(() => analysisConfig.value?.pools[0])
const analysisBusy = ref(false), draft = ref(null)
const draftAnalysisActive = computed(() => !!draft.value && tasks.value.some(task =>
  task.videoId === draft.value.videoId && ['queued', 'running'].includes(task.status)))
let categoryGeneration = 0, reviewRequest = 0
let polling = false
let taskTimer
const taskLabel = status => ({ queued: '等待分析', running: '分析中', succeeded: '草稿已生成', failed: '分析失败', interrupted: '执行中断' }[status] || status)
const callLabel = status => ({ running: '请求中', succeeded: '响应已完整接收', failed: '请求失败', interrupted: '请求中断' }[status] || status)
const phase = computed(() => busy.value ? (progress.value < 100 ? `传送到后端 ${progress.value}%` : '后端校验、保存 OSS 与登记中，请等待…') : '')
const formatDuration = ms => `${String(Math.floor(ms / 60000)).padStart(2, '0')}:${String(Math.floor(ms / 1000) % 60).padStart(2, '0')}`
const pendingLabel = state => ({ uploading: '上传结果待确认', pending_registration: '已保存，待恢复登记' }[state] || '待处理')
async function request(path, options = {}) {
  const generation = categoryGeneration
  const scopedPath = `${path}${path.includes('?') ? '&' : '?'}categoryId=${encodeURIComponent(categoryId.value)}`
  try {
    const response = await fetch(`/api/resources${scopedPath}`, { credentials: 'same-origin', ...options })
    const data = await response.json().catch(() => ({}))
    if (!response.ok) throw new Error(data.message || data.detail || '请求失败，请稍后重试')
    if (generation !== categoryGeneration) throw new DOMException('Category changed', 'AbortError')
    return data
  } catch (error) {
    if (generation !== categoryGeneration) throw new DOMException('Category changed', 'AbortError')
    throw error
  }
}
function reportError(error) {
  if (error.name !== 'AbortError') message.value = error.message
}
async function loadCategories() {
  categoryLoading.value = true; categoryError.value = ''
  try {
    categories.value = (await teachingRequest('/api/teacher/course-categories')).items
    categoryId.value = selectionMemory.category(uploadTarget.value ? { categoryId: route.query.categoryId || '' } : route.query, categories.value)
  }
  catch (error) { categoryError.value = error.message }
  finally { categoryLoading.value = false }
}
async function refreshVideos() {
  const targetPage = page.value
  const list = await request(`/videos?page=${targetPage}&pageSize=10`)
  if (page.value === targetPage) { videos.value = list.items; total.value = list.total }
}
async function refresh() {
  if (!categoryId.value) return
  try {
    const generation = categoryGeneration
    const [settings, jobs] = await Promise.all([request('/upload-config'), request('/uploads/pending'),
      refreshVideos(), refreshAnalysisConfig(), refreshTasks()])
    if (generation === categoryGeneration) { config.value = settings; pending.value = jobs.items }
  } catch (error) { reportError(error) }
}
async function refreshAnalysisConfig() {
  try { analysisConfig.value = await request('/analysis-config') }
  catch (error) { reportError(error) }
}
function choose(event) {
  file.value = event.target.files[0] || null
  if (file.value) title.value = file.value.name.replace(/\.mp4$/i, '')
  result.value = null; message.value = ''
}
async function upload() {
  if (!file.value || busy.value || !categoryId.value) return
  if (config.value && file.value.size > config.value.maxBytes) { message.value = '视频超过上传大小上限'; return }
  busy.value = true; progress.value = 0; message.value = ''; result.value = null
  const form = new FormData(); form.append('file', file.value); form.append('title', title.value); form.append('categoryId', categoryId.value)
  if (uploadTarget.value) {
    form.append('courseId', uploadTarget.value.courseId)
    form.append('sectionId', uploadTarget.value.sectionId)
  }
  try {
    result.value = await new Promise((resolve, reject) => {
      const xhr = new XMLHttpRequest()
      xhr.open('POST', '/api/resources/uploads'); xhr.withCredentials = true; xhr.timeout = 600000
      xhr.upload.onprogress = event => { if (event.lengthComputable) progress.value = Math.round(event.loaded * 100 / event.total) }
      xhr.onload = () => {
        let data
        try { data = JSON.parse(xhr.responseText) } catch { reject(new Error('上传响应异常，请先检查待登记记录')); return }
        if (xhr.status >= 200 && xhr.status < 300) resolve(data)
        else reject(new Error(data.message || data.detail || '上传未完成，请先检查待登记记录'))
      }
      xhr.onerror = xhr.ontimeout = () => reject(new Error('连接中断或等待超时，请先刷新待登记记录，不要立即重复上传。'))
      xhr.send(form)
    })
    message.value = result.value.urlError || '视频已保存并登记，可在下方列表中开始分析。'
  } catch (error) { message.value = error.message }
  finally { busy.value = false; await refresh() }
}
async function recover(job) {
  busy.value = true; progress.value = 100; message.value = ''
  try { result.value = await request(`/uploads/${job.uploadId}/recover`, { method: 'POST' }); message.value = result.value.urlError || '登记已恢复，未重新上传。' }
  catch (error) { reportError(error) }
  finally { busy.value = false; await refresh() }
}
async function abandon(job) {
  if (!window.confirm('确认放弃此上传？系统仅在确认未登记且对象属于本次上传时尝试清理。')) return
  busy.value = true
  try { await request(`/uploads/${job.uploadId}/abandon`, { method: 'POST' }); message.value = '此上传已放弃，未删除已登记或复用的视频。' }
  catch (error) { message.value = error.message }
  finally { busy.value = false; await refresh() }
}
async function playback(video) {
  try {
    result.value = { ...video, ...await request(`/videos/${video.videoId}/playback`) }
    message.value = '播放地址已获取。'
    setStage(stages[0])
    await nextTick()
    previewHeading.value?.focus()
  }
  catch (error) { reportError(error) }
}
async function movePage(offset) { page.value += offset; await refresh() }
async function refreshTasks() {
  const targetPage = taskPage.value
  const list = await request(`/analysis-tasks?page=${targetPage}&pageSize=10`)
  if (taskPage.value === targetPage) {
    tasks.value = list.items; taskTotal.value = list.total
    if (draft.value) {
      const replacement = list.items.find(task => task.videoId === draft.value.videoId && task.resultId && task.resultId !== draft.value.resultId)
      if (replacement) draft.value = { resultId: replacement.resultId, videoId: replacement.videoId }
    }
  }
}
async function reanalyze(videoId) {
  if (!categoryId.value || analysisBusy.value) return
  analysisDialog.value = { videoId, reanalysis: true }
}
async function analysisCreated() {
  const reanalysis = analysisDialog.value?.reanalysis
  analysisDialog.value = null; taskPage.value = 1
  setStage(stages[1])
  message.value = reanalysis
    ? '重新理解任务已创建，本次候选与附加要求已冻结。原草稿会保留到新结果校验成功。'
    : '理解任务已创建，本次候选与附加要求已冻结。分析成功后生成待审核草稿，关闭页面不影响后台执行。'
  await Promise.all([refreshTasks(), refreshVideos()]).catch(reportError)
}
async function analyze(video) {
  if (!categoryId.value || busy.value || analysisBusy.value || !analysisConfig.value?.configured || !candidatePool.value || !video.canAnalyze) return
  analysisDialog.value = { videoId: video.videoId, reanalysis: false }
}
async function taskAction(task, action) {
  if (action === 'retry' && !window.confirm('重新请求模型可能再次计费。请先考虑“重新解析已有响应”，确认仍需重新请求？')) return
  analysisBusy.value = true
  try {
    const updated = await request(`/analysis-tasks/${task.taskId}/${action}`, { method: 'POST' })
    await refreshTasks()
    message.value = action === 'retry' ? '已加入重试队列，使用原任务输入快照。'
      : updated.status === 'succeeded' ? '已有响应已解析为草稿，未调用模型。'
      : `重新解析未通过：${updated.errorMessage || '请检查原始响应'}。未调用模型。`
  }
  catch (error) { message.value = error.message }
  finally { analysisBusy.value = false }
}
async function showDraft(task) {
  const turn = ++reviewRequest
  try {
    const result = await request(`/analysis-results/${task.resultId}`)
    if (turn !== reviewRequest) return
    draft.value = result
    setStage(stages[2])
    await nextTick()
    stagePanel.value?.querySelector('.review-heading h2')?.focus()
  } catch (error) { if (turn === reviewRequest) reportError(error) }
}
async function taskMove(offset) { taskPage.value += offset; await refreshTasks().catch(reportError) }
async function reviewChanged() { await Promise.all([refreshTasks(), refreshVideos()]).catch(reportError) }
watch(categoryId, () => {
  categoryGeneration += 1
  if (categories.value.some(item => item.categoryId === categoryId.value)) selectionMemory.save({ categoryId: categoryId.value })
  if (!categoryLoading.value && !uploadTarget.value && route.query.categoryId !== undefined && route.query.categoryId !== categoryId.value) {
    router.replace({ query: { ...route.query, categoryId: categoryId.value || undefined } })
  }
  analysisDialog.value = null
  file.value = null; title.value = ''; message.value = ''; result.value = null
  draft.value = null
  reviewRequest++
  setStage(stages[0])
  videos.value = []; pending.value = []; tasks.value = []
  config.value = null; analysisConfig.value = null
  page.value = 1; taskPage.value = 1
  total.value = 0; taskTotal.value = 0
  refresh()
}, { flush: 'sync' })
watch(() => route.query.categoryId, id => {
  if (!categoryLoading.value) categoryId.value = selectionMemory.category(uploadTarget.value ? { categoryId: id || '' } : route.query, categories.value)
})
onMounted(() => {
  loadCategories()
  taskTimer = setInterval(async () => {
    if (!categoryId.value || polling) return
    polling = true
    try { await Promise.all([refreshTasks(), refreshVideos()]) } catch { /* The manual refresh reports errors. */ }
    finally { polling = false }
  }, 3000)
})
onBeforeUnmount(() => { categoryGeneration += 1; clearInterval(taskTimer) })
</script>

<template>
  <div class="page-container upload-page">
    <header class="page-heading"><div><h1>视频理解</h1></div></header>
    <dialog ref="bindingDialog">
      <p>视频与课程绑定成功，是否返回课程组织？</p>
      <button class="secondary-button" @click="returnToCourse">返回</button>
      <button class="primary-button" @click="continueUploading">继续上传视频</button>
    </dialog>
    <p v-if="uploadTarget" class="notice">本次上传的视频发布后将绑定到《{{ uploadTarget.courseName }}》／{{ uploadTarget.chapterTitle }}／{{ uploadTarget.sectionTitle }}。</p>
    <section class="panel upload-panel">
      <label>请选择课程类别
        <select v-model="categoryId" :disabled="!!uploadTarget || categoryLoading || busy || analysisBusy">
          <option value="" disabled>{{ categoryLoading ? '正在加载课程类别…' : '请选择课程类别' }}</option>
          <option v-for="category in categories" :key="category.categoryId" :value="category.categoryId">{{ category.name }}</option>
        </select>
      </label>
      <p v-if="categoryError" role="alert">{{ categoryError }} <button type="button" @click="loadCategories">重试</button></p>
      <p v-else-if="!categoryLoading && !categories.length">暂无类别。请先到 <router-link to="/teacher/course-categories">课程类别</router-link> 创建。</p>
    </section>
    <div v-if="categoryId" :key="categoryId" ref="stagePanel">
    <div class="teacher-tabs video-stages" role="tablist" aria-label="视频制作流程">
      <button v-for="name in stages" :key="name" type="button" role="tab" :aria-selected="stage === name" @click="setStage(name)">{{ name }}</button>
    </div>
    <p v-if="message" class="notice" role="status">{{ message }}</p>
    <div v-show="stage === stages[0]">
    <section class="panel upload-panel">
      <h2>视频上传</h2>
      <p>单文件上限 {{ config ? Math.floor(config.maxBytes / 1024 / 1024) : 500 }} MiB，时长不超过 60 分钟。重复文件仅提示，不重复上传或分析。</p>
      <p v-if="config && !config.ossConfigured" class="notice">OSS 密钥尚未配置，请在本机 backend/.env 填写后重启 Python 后端。</p>
      <form @submit.prevent="upload">
        <label>视频文件<input ref="fileInput" type="file" accept=".mp4,video/mp4" :disabled="busy" required @change="choose" /></label>
        <label>视频名称<input v-model="title" maxlength="200" :disabled="busy" required /></label>
        <button class="primary-button" type="submit" :disabled="busy || !file || !config?.ossConfigured">{{ busy ? '正在处理…' : '上传并保存' }}</button>
      </form>
      <div v-if="busy" role="status"><progress :value="progress" max="100"></progress><p>{{ phase }}</p></div>
    </section>
    <section v-if="result" class="panel upload-panel">
      <div class="section-title"><h2 ref="previewHeading" tabindex="-1">{{ result.title }}</h2><button class="secondary-button" @click="setStage(stages[1])">前往分析任务</button></div>
      <p>{{ formatDuration(result.durationMs) }} · 已保存</p>
      <p v-if="result.expiresAt">访问地址有效期至 {{ new Date(result.expiresAt).toLocaleString() }}</p>
      <video v-if="result.playUrl" :key="result.playUrl" :src="result.playUrl" controls preload="metadata" @error="message = '播放地址不可用或已过期，可在视频列表重新获取。'"></video>
      <p v-else>{{ result.urlError }}</p>
    </section>
    <section class="panel upload-panel">
      <div class="section-title"><h2>待处理上传</h2><button class="secondary-button" :disabled="busy" @click="refresh">刷新</button></div>
      <p>OSS 已保存但登记失败时先恢复登记；结果未确认时不会自动重传或删除。</p>
      <p v-if="!pending.length">暂无待处理上传</p>
      <div v-for="job in pending" :key="job.uploadId" class="record"><div><strong>{{ job.title }}</strong><p>{{ pendingLabel(job.state) }} · {{ new Date(job.createdAt).toLocaleString() }}</p></div><div><button :disabled="busy" @click="recover(job)">恢复登记</button><button class="secondary-button danger-button" :disabled="busy" @click="abandon(job)">明确放弃</button></div></div>
    </section>
    </div>
    <div v-show="stage === stages[1]">
    <section class="panel upload-panel">
      <h2>已保存视频</h2>
      <p v-if="candidatePool">本次分析的知识点候选：{{ candidatePool.name }} · {{ candidatePool.total }} 条 · 修订 {{ candidatePool.knowledgeRevision }}</p>
      <p v-else-if="analysisConfig" class="notice">本类别暂无可用候选。请由类别负责人创建知识点集并新增知识点后再开始分析。</p>
      <button class="secondary-button" :disabled="analysisBusy" @click="refreshAnalysisConfig">刷新知识点组</button>
      <p v-if="analysisConfig && !analysisConfig.configured" class="notice">模型配置尚未填写，请配置后重启 Python 后端。</p>
      <p v-if="!videos.length">暂无已保存视频</p>
      <div v-for="video in videos" :key="video.videoId" class="record">
        <div><strong>{{ video.title }}</strong><p>{{ formatDuration(video.durationMs) }} · {{ (video.sizeBytes / 1024 / 1024).toFixed(1) }} MiB · {{ { draft: '待审核', publishing: '发布中', published: '已发布' }[video.reviewStatus] || '待分析' }}</p></div>
        <div class="teacher-actions"><button :disabled="busy" @click="playback(video)">预览视频</button><button v-if="!video.reviewStatus" :disabled="busy || analysisBusy || !analysisConfig?.configured || !candidatePool || !video.canAnalyze" @click="analyze(video)">开始分析</button></div>
      </div>
      <div class="pagination"><button :disabled="busy || page <= 1" @click="movePage(-1)">上一页</button><span>第 {{ page }} 页 · 共 {{ total }} 条</span><button :disabled="busy || page * 10 >= total" @click="movePage(1)">下一页</button></div>
    </section>
    <section class="panel upload-panel">
      <div class="section-title"><h2>分析任务</h2><button class="secondary-button" @click="refreshTasks().catch(reportError)">刷新</button></div>
      <p>任务串行执行，每 3 秒更新状态。仅对限流或服务暂不可用有限重试；超时、断流和截断不自动重试。</p>
      <p v-if="!tasks.length">暂无分析任务</p>
      <div v-for="task in tasks" :key="task.taskId" class="record">
        <div>
          <strong>{{ task.title }}</strong> <span class="task-state" :class="task.status">{{ task.status === 'succeeded' && !task.resultId ? '历史理解已被替换' : taskLabel(task.status) }}</span>
          <p v-if="task.errorMessage">{{ task.errorMessage }}</p>
          <details v-if="task.calls.length"><summary class="control-disclosure">{{ task.calls.length }} 次模型请求</summary>
            <p v-for="call in task.calls" :key="call.callId">第 {{ call.callNo }} 次 · {{ callLabel(call.status) }}<span v-if="call.elapsedMs != null"> · {{ (call.elapsedMs / 1000).toFixed(1) }} 秒</span><span v-if="call.usage?.total_tokens != null"> · {{ call.usage.total_tokens }} tokens</span></p>
          </details>
        </div>
        <div class="teacher-actions"><button v-if="task.resultId" @click="showDraft(task)">播放核对与审核</button><template v-if="['failed', 'interrupted'].includes(task.status)"><button :disabled="analysisBusy" @click="taskAction(task, 'reparse')">重新解析已有响应</button><button :disabled="analysisBusy" @click="taskAction(task, 'retry')">重新请求模型</button></template></div>
      </div>
      <div class="pagination"><button :disabled="taskPage <= 1" @click="taskMove(-1)">上一页</button><span>第 {{ taskPage }} 页 · 共 {{ taskTotal }} 条</span><button :disabled="taskPage * 10 >= taskTotal" @click="taskMove(1)">下一页</button></div>
    </section>
    </div>
    <div v-show="stage === stages[2]">
    <VideoReviewPanel v-if="draft" :key="draft.resultId" :result-id="draft.resultId" :category-id="categoryId"
      :analysis-active="draftAnalysisActive" :reanalyzing="analysisBusy" @bound="showBound" @changed="reviewChanged" @reanalyze="reanalyze" />
    <section v-else class="panel upload-panel"><p>从分析任务选择已经生成草稿的视频。</p><button type="button" class="secondary-button" @click="setStage(stages[1])">查看分析任务</button></section>
    </div>
    <ReanalysisDialog v-if="analysisDialog" :key="analysisDialog.videoId" :video-id="analysisDialog.videoId" :category-id="categoryId"
      :reanalysis="analysisDialog.reanalysis" @close="analysisDialog = null" @created="analysisCreated" />
    </div>
  </div>
</template>

<style scoped>
.upload-page header p,.upload-panel p{color:var(--muted);font-size:13px;line-height:1.8;margin:8px 0}.upload-panel{padding:24px;margin-top:20px}.upload-panel h2{font-size:17px}.upload-panel form{display:grid;gap:16px;margin:20px 0}.upload-panel label{display:grid;gap:8px;font-size:13px}.upload-panel input{max-width:100%;border:1px solid var(--line);border-radius:8px;padding:10px;background:white}.upload-panel form button{justify-self:start}.upload-panel video{width:100%;max-height:440px;background:#111;border-radius:8px;margin-top:12px}.notice{padding:12px;background:#fff7e7;border-radius:8px;line-height:1.8;margin-top:16px}.record{display:flex;justify-content:space-between;align-items:center;gap:14px;padding:16px 0;border-bottom:1px solid var(--line);overflow-wrap:anywhere}.section-title,.pagination{display:flex;justify-content:space-between;gap:12px;align-items:center}.pagination{margin-top:20px;font-size:12px}progress{width:100%}@media(max-width:600px){.record{align-items:flex-start;flex-direction:column}.upload-panel{padding:16px}}
</style>

<style scoped>
.video-stages { margin: 16px 0 12px; }
.task-state { display: inline-block; margin: 4px 0 4px 6px; padding: 2px 6px; border-radius: 5px; background: var(--teacher-quiet); color: var(--muted); font-size: 12px; }
.task-state:is(.failed, .interrupted) { color: #9e3f34; background: #fff0f0; }
.record summary { font-size: 13px; color: var(--muted); }
</style>
