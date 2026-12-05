<script setup>
import { onBeforeUnmount, ref, watch } from 'vue'
import { documentRequest, downloadDocument, formatBytes } from '../documents.js'
import { sessionUser } from '../../../auth/session.js'

const props = defineProps({ categoryId: { type: String, default: '' }, selectable: Boolean, simple: Boolean, managePending: Boolean, excludedIds: { type: Array, default: () => [] } })
const emit = defineEmits(['select'])
const documentId = ref(''), uploadedBy = ref(''), items = ref([]), uploaders = ref([])
const page = ref(1), total = ref(0), loading = ref(false), error = ref(''), downloading = ref('')
const notice = ref('')
const pageSize = 10
let generation = 0, controller
async function load() {
  const current = ++generation
  controller?.abort(); controller = new AbortController()
  items.value = []; error.value = ''; total.value = 0
  if (!props.categoryId) { loading.value = false; return }
  loading.value = true
  const query = new URLSearchParams({ categoryId: props.categoryId, page: String(page.value), pageSize: String(pageSize) })
  if (documentId.value.trim()) query.set('documentId', documentId.value.trim())
  if (uploadedBy.value) query.set('uploadedBy', uploadedBy.value)
  try {
    const data = await documentRequest(`/api/resources/documents?${query}`, { signal: controller.signal })
    if (current !== generation) return
    if (!Array.isArray(data.items) || !Number.isInteger(data.total) || data.total < 0) throw new Error('文档列表响应格式异常，请重试。')
    items.value = data.items; total.value = data.total; uploaders.value = Array.isArray(data.uploaders) ? data.uploaders : []
  } catch (caught) { if (current === generation && caught.name !== 'AbortError') error.value = caught.message }
  finally { if (current === generation) loading.value = false }
}
function search() { page.value = 1; return load() }
function reset() { documentId.value = ''; uploadedBy.value = ''; return search() }
function move(offset) { page.value += offset; load() }
async function download(item) {
  downloading.value = item.documentId; error.value = ''
  try { await downloadDocument(`/api/resources/documents/${encodeURIComponent(item.documentId)}/download`) }
  catch (caught) { error.value = caught.message }
  finally { downloading.value = '' }
}
async function retry(item) {
  downloading.value = item.documentId; error.value = ''; notice.value = ''
  try { await documentRequest(`/api/resources/documents/${encodeURIComponent(item.documentId)}/retry-section-binding`, { method: 'POST' }); notice.value = '小节绑定已完成。'; await load() }
  catch (caught) { error.value = caught.message }
  finally { downloading.value = '' }
}
watch(() => props.categoryId, () => { uploaders.value = []; reset() }, { immediate: true })
onBeforeUnmount(() => { ++generation; controller?.abort() })
defineExpose({ reload: search })
</script>

<template>
  <div class="document-browser" :aria-busy="loading">
    <p v-if="!categoryId" class="muted">请选择课程类别后浏览文档。</p>
    <template v-else>
      <form v-if="!simple" class="document-filters" @submit.prevent="search">
        <label>文档 ID<input v-model="documentId" maxlength="128" placeholder="输入完整或部分 ID"></label>
        <label>上传者<select v-model="uploadedBy" aria-label="上传者" @change="search"><option value="">全部上传者</option><option v-for="person in uploaders" :key="person.userId" :value="person.userId">{{ person.name }}（{{ person.userId }}）</option></select></label>
        <button class="secondary-button" type="submit" :disabled="loading">筛选</button><button class="secondary-button" type="button" :disabled="loading" @click="reset">重置</button>
      </form>
      <div v-if="error" class="document-error" role="alert">{{ error }} <button type="button" class="text-link" @click="load">重试</button></div>
      <p v-if="notice" role="status">{{ notice }}</p>
      <p v-if="loading" role="status" class="muted">正在读取文档…</p>
      <p v-else-if="!items.length && !error" class="muted">当前条件下暂无已保存文档。</p>
      <div v-if="items.length" class="document-table-wrap"><table class="teacher-data-table">
        <thead><tr><th scope="col">文档标题</th><th scope="col">大小</th><th v-if="!simple" scope="col">上传者</th><th scope="col">操作</th></tr></thead>
        <tbody><tr v-for="item in items" :key="item.documentId"><th scope="row">{{ item.title }}<small class="document-id">{{ item.documentId }}</small></th><td class="file-size">{{ formatBytes(item.sizeBytes) }}</td><td v-if="!simple">{{ item.uploaderName || item.uploadedBy }}</td><td class="document-actions">
          <button v-if="selectable" type="button" class="secondary-button" :disabled="excludedIds.includes(item.documentId)" @click="emit('select', item)">{{ excludedIds.includes(item.documentId) ? '已绑定' : '选择' }}</button>
          <button type="button" class="secondary-button" :disabled="!!downloading" @click="download(item)">{{ downloading === item.documentId ? '获取中…' : '下载 PDF' }}</button>
          <button v-if="managePending && item.pendingSectionId && item.uploadedBy === sessionUser?.id" type="button" class="text-link" :disabled="!!downloading" @click="retry(item)">重试小节绑定</button>
        </td></tr></tbody>
      </table></div>
      <nav class="document-pagination" aria-label="文档分页"><span>共 {{ total }} 份 · 第 {{ page }} 页</span><div><button class="secondary-button" :disabled="loading || page <= 1" @click="move(-1)">上一页</button><button class="secondary-button" :disabled="loading || page * pageSize >= total" @click="move(1)">下一页</button></div></nav>
    </template>
  </div>
</template>

<style scoped>
.document-id { display: block; margin-top: 4px; color: var(--muted); font-weight: 400; }
.document-table-wrap .teacher-data-table :is(th, td) { background: var(--surface); }
.document-actions > button + button { margin-inline-start: 4px; }
.document-browser{min-width:0}.document-filters{display:flex;align-items:end;flex-wrap:wrap;gap:12px;margin:14px 0 20px}.document-filters label{display:grid;gap:7px;font-size:13px;flex:1;min-width:180px}.document-filters input,.document-filters select{width:100%;min-width:0;box-sizing:border-box;padding:10px;border:1px solid var(--line);border-radius:8px;background:var(--surface,#fff);color:var(--ink);font:inherit}.document-table-wrap{overflow-x:auto}table{width:100%;border-collapse:collapse;font-size:13px;text-align:left}th{color:var(--muted);font-weight:500;white-space:nowrap;background:#f7f9fc}td,th{padding:13px 12px;border-bottom:1px solid var(--line);overflow-wrap:anywhere}.document-id{font-family:monospace;font-size:12px;min-width:130px;max-width:240px}.file-size{white-space:nowrap}.document-actions{white-space:nowrap}.text-link{background:none;border:0;color:#246be4;font:inherit;cursor:pointer;padding:5px}.text-link:disabled{opacity:.5;cursor:default}.document-pagination{display:flex;justify-content:space-between;align-items:center;gap:12px;margin-top:18px;font-size:12px;color:var(--muted)}.document-pagination>div{display:flex;gap:8px}.muted{font-size:13px;color:var(--muted);line-height:1.7}.document-error{color:#a22;font-size:13px;margin:12px 0}@media(max-width:550px){.document-filters label{min-width:100%;flex-basis:100%}.document-pagination{flex-wrap:wrap}td,th{padding:11px 8px}}
</style>
