<script setup>
import { computed, onBeforeUnmount, ref } from 'vue'
import { useRouter } from 'vue-router'
import DocumentBrowser from './DocumentBrowser.vue'
import AppIcon from '../../../components/AppIcon.vue'
import { documentRequest, downloadDocument, formatBytes } from '../documents.js'
const props = defineProps({ courseId: String, sectionId: String, categoryId: String, documents: { type: Array, default: () => [] }, editable: Boolean, refresh: Function })
const router = useRouter(), dialog = ref(null), pickerOpen = ref(false), busy = ref(false), error = ref('')
const ids = computed(() => props.documents.map(item => item.documentId))
function open() { pickerOpen.value = true; dialog.value.showModal() }
function close() { dialog.value?.close(); pickerOpen.value = false }
async function save(documentIds) {
  busy.value = true; error.value = ''
  try { await documentRequest(`/api/teacher/sections/${encodeURIComponent(props.sectionId)}/documents`, { method: 'PUT', body: { documentIds } }); await props.refresh?.() }
  catch (caught) { error.value = caught.message }
  finally { busy.value = false }
}
function choose(item) { close(); if (!ids.value.includes(item.documentId)) save([...ids.value, item.documentId]) }
function move(index, offset) { const order = [...ids.value]; [order[index], order[index + offset]] = [order[index + offset], order[index]]; save(order) }
function upload() { router.push({ path: '/teacher/document-intake', query: { courseId: props.courseId, sectionId: props.sectionId, categoryId: props.categoryId } }) }
async function download(item) {
  error.value = ''; busy.value = true
  try { await downloadDocument(`/api/resources/documents/${encodeURIComponent(item.documentId)}/download`) }
  catch (caught) { error.value = caught.message }
  finally { busy.value = false }
}
onBeforeUnmount(close)
</script>
<template>
  <section class="section-documents" aria-label="小节文档资源">
    <header><h3><AppIcon name="book" :size="16" />文档资源</h3><div class="teacher-actions"><button class="secondary-button" :disabled="busy || !editable || !categoryId" @click="upload">上传文档</button><button class="secondary-button" :disabled="busy || !editable || !categoryId" @click="open">选择已有文档</button></div></header>
    <p v-if="!editable" class="muted">课程下架后可调整文档。</p>
    <p v-if="!documents.length" class="muted">尚未绑定文档。</p>
    <ul v-else><li v-for="(item,index) in documents" :key="item.documentId"><div><strong>{{ item.title }}</strong><small>{{ formatBytes(item.sizeBytes) }}</small></div><div class="teacher-actions">
      <button class="secondary-button" :disabled="busy" @click="download(item)">下载</button>
      <button class="text-link" :disabled="busy || !editable || index === 0" :aria-label="`上移文档：${item.title}`" @click="move(index,-1)">上移</button>
      <button class="text-link" :disabled="busy || !editable || index === documents.length-1" :aria-label="`下移文档：${item.title}`" @click="move(index,1)">下移</button>
      <button class="secondary-button danger-button" :disabled="busy || !editable" :aria-label="`移除文档：${item.title}`" @click="save(ids.filter(id => id !== item.documentId))">移除</button>
    </div></li></ul>
    <p v-if="error" class="error" role="alert">{{ error }}</p>
    <Teleport to="body"><dialog ref="dialog" class="teacher-controls document-picker" aria-label="选择已有文档" @cancel.prevent="close"><header><h2>选择已有文档</h2><button class="secondary-button" aria-label="关闭文档选择" @click="close">关闭</button></header><DocumentBrowser v-if="pickerOpen" :category-id="categoryId" selectable :excluded-ids="ids" @select="choose" /></dialog></Teleport>
  </section>
</template>
<style scoped>
h3 { display: flex; align-items: center; gap: 8px; }
.section-documents{border-top:1px solid var(--line);margin-top:24px;padding-top:18px}header{display:flex;align-items:center;justify-content:space-between;flex-wrap:wrap;gap:12px}h3{font-size:15px}header>div{display:flex;gap:8px;flex-wrap:wrap}ul{list-style:none;padding:0;margin:10px 0}li{display:flex;align-items:center;justify-content:space-between;gap:12px;padding:14px 0;border-bottom:1px solid var(--line)}li>div:first-child{min-width:0;display:grid;gap:6px}strong{font-size:14px;font-weight:500;overflow-wrap:anywhere}small,.muted{font-size:12px;color:var(--muted);line-height:1.7;overflow-wrap:anywhere}.actions{display:flex;gap:4px;flex-shrink:0}.text-link{border:0;background:none;color:#246be4;cursor:pointer;padding:5px}.text-link:disabled{opacity:.4;cursor:default}.error{color:#a22}.error{font-size:13px}.document-picker{width:min(940px,calc(100vw - 32px));box-sizing:border-box;max-height:85vh;overflow:auto;border:0;border-radius:16px;padding:24px;color:var(--ink);background:var(--surface,#fff)}.document-picker::backdrop{background:#14243a80}.document-picker h2{font-size:19px}@media(max-width:650px){li{align-items:start;flex-direction:column}.document-picker{padding:16px}}
</style>
