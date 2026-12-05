<script setup>
import { onBeforeUnmount, onMounted, ref } from 'vue'
import { documentRequest } from '../documents.js'
const state = ref(null), error = ref(''), starting = ref(false)
let timer, alive = true
async function refresh() {
  clearTimeout(timer)
  try {
    const data = await documentRequest('/api/resources/documents/knowledge-update')
    if (!alive) return
    state.value = data; error.value = ''
    if (data.status === 'running') timer = setTimeout(refresh, 1500)
  } catch (caught) { if (alive) error.value = caught.message }
}
async function start() {
  starting.value = true; error.value = ''
  try { const data = await documentRequest('/api/resources/documents/knowledge-update', { method: 'POST' }); if (!alive) return; state.value = data; await refresh() }
  catch (caught) { if (alive) { await refresh(); error.value = caught.message } }
  finally { if (alive) starting.value = false }
}
onMounted(refresh)
onBeforeUnmount(() => { alive = false; clearTimeout(timer) })
</script>
<template>
  <div class="knowledge-update" aria-label="知识库更新">
    <h2>知识库更新</h2>
    <div><button class="primary-button" :disabled="!state || starting || state.status === 'running'" @click="start">{{ starting || state?.status === 'running' ? '正在处理…' : '更新知识库' }}</button><span>更新全部尚未入库的 PDF，已完成的文件自动跳过。</span></div>
    <p v-if="state && state.status !== 'idle'" role="status">{{ state.message }}<span v-if="state.totalCount">（PDF 已就绪 {{ state.readyCount }} / {{ state.totalCount }}）</span></p>
    <p v-if="state?.knowledgeUpdated && state.result" role="status">共 {{ state.result.paragraphs }} 个知识段，关联 {{ state.result.knowledge_points }} 个正式知识点。</p>
    <details v-if="state?.failedDocumentIds?.length"><summary class="control-disclosure">同步失败的文档</summary><ul><li v-for="id in state.failedDocumentIds" :key="id">{{ id }}</li></ul></details>
    <p v-if="error" class="error" role="alert">{{ error }} <button class="text-link" @click="refresh">刷新状态</button></p>
  </div>
</template>
<style scoped>
h2 { margin-bottom: 10px; font-size: 16px; }
.knowledge-update{border-top:1px solid var(--line);padding-top:20px;margin-top:20px;font-size:13px;line-height:1.7}.knowledge-update>div{display:flex;align-items:center;flex-wrap:wrap;gap:12px}.knowledge-update span,.mode-note{color:var(--muted)}.knowledge-update p{margin:10px 0 0}.error{color:#a22}.text-link{border:0;background:none;color:#246be4;cursor:pointer}.knowledge-update li{overflow-wrap:anywhere}
</style>
