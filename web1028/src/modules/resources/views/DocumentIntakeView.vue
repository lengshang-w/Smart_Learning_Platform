<script setup>
import { computed, onBeforeUnmount, ref, watch } from 'vue'
import { useRoute, useRouter } from 'vue-router'
import DocumentBrowser from '../components/DocumentBrowser.vue'
import KnowledgeUpdatePanel from '../components/KnowledgeUpdatePanel.vue'
import { documentRequest, formatBytes } from '../documents.js'
import { teacherSelection } from '../../../auth/session.js'
const selectionMemory = teacherSelection('document-intake')

const route = useRoute(), router = useRouter()
const categories = ref([]), categoryId = ref(''), config = ref(null), target = ref(null)
const file = ref(null), title = ref(''), fileInput = ref(null), browser = ref(null)
const loading = ref(false), busy = ref(false), error = ref(''), contextError = ref(''), message = ref('')
const receipt = ref(null), pending = ref([]), pendingError = ref(''), uploadId = ref(''), recoverId = ref('')
const contextual = computed(() => !!(route.query.courseId || route.query.sectionId))
const canUpload = computed(() => categoryId.value && file.value && !loading.value && !busy.value && !contextError.value)
const pendingInCategory = computed(() => pending.value.filter(item => item.categoryId === categoryId.value))
let generation = 0, alive = true
function clearFile() { file.value = null; uploadId.value = ''; recoverId.value = ''; if (fileInput.value) fileInput.value.value = '' }
async function loadPending() {
  try { pending.value = (await documentRequest('/api/resources/documents/uploads/pending')).items; pendingError.value = '' }
  catch (caught) { if (alive) pendingError.value = caught.message }
}
async function initialize() {
  const current = ++generation
  loading.value = true; contextError.value = ''; error.value = ''; categoryId.value = ''; target.value = null
  receipt.value = null; message.value = ''; clearFile()
  try {
    const [cats, settings] = await Promise.all([documentRequest('/api/teacher/course-categories'), documentRequest('/api/resources/documents/upload-config')])
    if (!alive || current !== generation) return
    categories.value = cats.items; config.value = settings
    if (contextual.value) {
      if (typeof route.query.courseId !== 'string' || typeof route.query.sectionId !== 'string') throw new Error('上传目标不完整，请从课程小节重新进入。')
      const tree = await documentRequest(`/api/teacher/courses/${encodeURIComponent(route.query.courseId)}/tree`)
      if (!alive || current !== generation) return
      const chapter = tree.chapters.find(c => c.sections.some(s => s.sectionId === route.query.sectionId))
      const section = chapter?.sections.find(s => s.sectionId === route.query.sectionId)
      if (!section || !tree.categoryId) throw new Error('目标小节或课程类别不存在，请返回课程组织。')
      target.value = { courseId: tree.courseId, sectionId: section.sectionId, courseName: tree.name, chapterTitle: chapter.title, sectionTitle: section.title }
      categoryId.value = tree.categoryId
      if (tree.status === 'published') throw new Error('课程已发布，请先下架课程，再从小节上传文档。')
    } else categoryId.value = selectionMemory.category(route.query, categories.value)
  } catch (caught) { if (current === generation) contextError.value = caught.message }
  finally { if (current === generation) loading.value = false }
  await loadPending()
}
function choose(event) {
  error.value = ''; message.value = ''; receipt.value = null; recoverId.value = ''; uploadId.value = ''
  const chosen = event.target.files[0]
  if (!chosen) { file.value = null; return }
  if (!/\.pdf$/i.test(chosen.name)) { clearFile(); error.value = '请选择 PDF 文件。'; return }
  if (config.value && chosen.size > config.value.maxBytes) { clearFile(); error.value = '文档超过上传大小上限。'; return }
  file.value = chosen; title.value = chosen.name.replace(/\.pdf$/i, '')
}
async function saved(result) {
  receipt.value = result; clearFile()
  message.value = result.bindingError ? '文档已保存，自动绑定尚未完成。' : result.boundTarget ? '文档已保存并绑定到目标小节。' : '文档已保存到当前类别资源库。'
  await Promise.all([browser.value?.reload(), loadPending()])
}
async function upload() {
  if (!canUpload.value) return
  if (!title.value.trim()) { error.value = '请填写文档标题。'; return }
  busy.value = true; error.value = ''; message.value = ''; recoverId.value = ''
  uploadId.value ||= crypto.randomUUID()
  const form = new FormData()
  form.append('file', file.value); form.append('title', title.value.trim()); form.append('categoryId', categoryId.value)
  form.append('confirmed', 'true'); form.append('uploadId', uploadId.value)
  if (target.value) { form.append('courseId', target.value.courseId); form.append('sectionId', target.value.sectionId) }
  try { await saved(await documentRequest('/api/resources/documents/uploads', { method: 'POST', body: form })) }
  catch (caught) {
    error.value = caught.message
    if (caught.uploadId || !caught.status || ['PENDING_UPLOAD_EXISTS', 'PENDING_REGISTRATION', 'OSS_UPLOAD_UNCONFIRMED'].includes(caught.code)) recoverId.value = caught.uploadId || uploadId.value
    await loadPending()
  } finally { if (alive) busy.value = false }
}
async function recover(id) {
  busy.value = true; error.value = ''
  try { await saved(await documentRequest(`/api/resources/documents/uploads/${encodeURIComponent(id)}/recover`, { method: 'POST' })) }
  catch (caught) { error.value = caught.message }
  finally { if (alive) busy.value = false }
}
async function abandon(id) {
  busy.value = true; error.value = ''
  try {
    await documentRequest(`/api/resources/documents/uploads/${encodeURIComponent(id)}/abandon`, { method: 'POST' })
    recoverId.value = ''; uploadId.value = ''; message.value = '已放弃未完成上传，可重新选择文件上传。'
    await loadPending()
  } catch (caught) { error.value = caught.message }
  finally { if (alive) busy.value = false }
}
async function retryBinding() {
  if (!receipt.value) return
  busy.value = true; error.value = ''
  try {
    const result = await documentRequest(`/api/resources/documents/${encodeURIComponent(receipt.value.documentId)}/retry-section-binding`, { method: 'POST' })
    receipt.value = { ...receipt.value, boundTarget: result.boundTarget, bindingError: '', pendingSectionId: null }
    message.value = '文档绑定已完成。'; await browser.value?.reload()
  } catch (caught) { error.value = caught.message }
  finally { if (alive) busy.value = false }
}
function returnToCourse() {
  const context = receipt.value?.boundTarget || target.value
  router.push({ path: '/teacher/courses', query: { courseId: context?.courseId || route.query.courseId, sectionId: context?.sectionId || route.query.sectionId } })
}
watch([title, categoryId], () => { uploadId.value = ''; recoverId.value = '' })
watch(categoryId, id => {
  if (!loading.value && !contextError.value) {
    selectionMemory.save({ categoryId: id })
    if (!contextual.value && route.query.categoryId !== undefined && route.query.categoryId !== id) {
      router.replace({ query: { ...route.query, categoryId: id || undefined } })
    }
  }
})
watch(() => [route.query.courseId, route.query.sectionId, route.query.categoryId], initialize, { immediate: true })
onBeforeUnmount(() => { alive = false; ++generation })
</script>

<template>
  <div class="page-container document-intake">
    <header class="page-heading"><div><h1>上传文档</h1><p v-if="target" class="page-description">{{ target.courseName }} / {{ target.chapterTitle }} / {{ target.sectionTitle }}</p></div><button v-if="contextual" class="secondary-button" @click="returnToCourse">返回课程小节</button></header>
    <section class="panel upload-panel" aria-label="上传文档">
      <p v-if="loading" role="status">正在读取上传设置…</p>
      <p v-if="contextError" class="error" role="alert">{{ contextError }} <button class="text-link" @click="initialize">重试</button></p>
      <p v-if="target" class="target-note">保存后自动绑定到当前小节。</p>
      <form @submit.prevent="upload">
        <label>课程类别<select v-model="categoryId" aria-label="课程类别" :disabled="busy || loading || contextual"><option value="">请选择课程类别</option><option v-for="category in categories" :key="category.categoryId" :value="category.categoryId">{{ category.name }}</option></select></label>
        <template v-if="categoryId && !contextError">
          <label>选择 PDF<input ref="fileInput" type="file" accept=".pdf,application/pdf" aria-describedby="document-file-hint" :disabled="busy" @change="choose"></label>
          <p id="document-file-hint" class="muted">仅支持非加密 PDF<span v-if="config">，最大 {{ formatBytes(config.maxBytes) }}</span>。<span v-if="file">已选：{{ file.name }} · {{ formatBytes(file.size) }}</span></p>
          <label>文档标题<input v-model="title" maxlength="200" :disabled="busy" placeholder="填写文档标题"></label>
          <p v-if="!contextual" class="muted">保存到当前类别资源库，不自动绑定课程小节。</p>
          <button class="primary-button" type="submit" :disabled="!canUpload">{{ busy ? '正在处理…' : '上传并保存' }}</button>
        </template>
      </form>
      <p v-if="message" role="status" class="success">{{ message }}</p>
      <p v-if="receipt" class="receipt-id">文档 ID：{{ receipt.documentId }}</p>
      <p v-if="receipt?.bindingError" class="error" role="alert">{{ receipt.bindingError }} <button class="text-link" :disabled="busy" @click="retryBinding">重试绑定</button></p>
      <p v-if="error" class="error" role="alert">{{ error }}</p>
      <button v-if="recoverId" class="secondary-button" :disabled="busy" @click="recover(recoverId)">恢复上传登记</button>
      <div v-if="pendingInCategory.length" class="pending-uploads"><h3>待恢复的上传</h3><div v-for="item in pendingInCategory" :key="item.uploadId" class="pending-row">
        <strong>{{ item.title }}</strong><div class="teacher-actions"><button class="secondary-button" :disabled="busy" @click="recover(item.uploadId)">恢复登记</button><button class="secondary-button danger-button" :disabled="busy" @click="abandon(item.uploadId)">放弃上传</button></div>
      </div><p class="muted">确认上传未完成时可放弃后重传，系统会先核验对象。</p></div>
      <p v-if="pendingError" class="error">上传恢复列表：{{ pendingError }} <button class="text-link" @click="loadPending">重试</button></p>
    </section>
    <section class="panel saved-panel" aria-label="已保存文档"><h2>已保存文档</h2><DocumentBrowser ref="browser" :category-id="categoryId" simple manage-pending /></section>
    <section class="panel saved-panel" aria-label="知识库更新"><KnowledgeUpdatePanel /></section>
  </div>
</template>

<style scoped>
.pending-row { display: flex; flex-wrap: wrap; align-items: center; justify-content: space-between; gap: 8px; padding: 8px 0; border-bottom: 1px solid var(--line); }
.document-intake{max-width:1200px}.page-heading{display:flex;justify-content:space-between;align-items:start;gap:16px}.upload-panel,.saved-panel{padding:24px;margin-bottom:22px}.upload-panel form{display:grid;gap:16px;max-width:680px}.upload-panel label{display:grid;gap:8px;font-size:13px}.upload-panel input,.upload-panel select{box-sizing:border-box;width:100%;min-width:0;padding:11px 12px;border:1px solid var(--line);border-radius:8px;font:inherit;background:var(--surface,#fff);color:var(--ink)}.upload-panel .primary-button{justify-self:start}.muted{font-size:13px;color:var(--muted);line-height:1.7;margin:0}.target-note{background:#eef6ff;color:#22558b;padding:13px;border-radius:8px;line-height:1.7;font-size:13px}.error{color:#a22;font-size:13px;line-height:1.7}.success{color:#147951;font-size:14px}.receipt-id{font-family:monospace;font-size:12px;overflow-wrap:anywhere}.text-link{border:0;background:none;color:#246be4;font:inherit;cursor:pointer}.pending-uploads{border-top:1px solid var(--line);margin-top:20px;padding-top:12px;font-size:13px}.saved-panel h2,.pending-uploads h3{font-size:17px;margin:0 0 16px}@media(max-width:550px){.upload-panel,.saved-panel{padding:17px}.page-heading{flex-wrap:wrap}}
</style>
