<script setup>
import { onMounted, ref } from 'vue'
import { teachingRequest } from '../teaching/api'
const logs = ref({ tasks: [], calls: [] })
const tab = ref('tasks'), busy = ref(false), error = ref('')
const statusLabels = { queued: '排队中', running: '运行中', succeeded: '成功', failed: '失败', interrupted: '已中断' }
async function load() {
  busy.value = true
  error.value = ''
  try { logs.value = await teachingRequest('/api/admin/activity') }
  catch (e) { error.value = e.message }
  finally { busy.value = false }
}
onMounted(load)
</script>
<template>
  <header class="page-heading"><h1>任务与调用记录</h1></header>
  <section class="panel activity">
    <p>查看最近 100 条视频分析任务或模型调用记录。</p>
    <div><button v-for="(label,key) in { tasks:'处理任务', calls:'调用记录' }" :key="key" class="secondary-button" :aria-pressed="tab===key" @click="tab=key">{{ label }}</button>
      <button class="secondary-button" :disabled="busy" @click="load">刷新</button></div>
    <p v-if="error" role="alert">{{ error }}</p><p v-else-if="busy" role="status">正在读取…</p>
    <p v-else-if="!logs[tab].length">暂无记录。</p>
    <table v-else><thead><tr><th>记录编号</th><th>{{ tab==='tasks'?'视频':'模型 / 关联任务' }}</th><th>状态</th><th>时间</th><th>{{ tab==='calls'?'耗时 / 错误码':'错误码' }}</th></tr></thead>
      <tbody><tr v-for="row in logs[tab]" :key="row.id"><td>{{ row.id }}</td><td>{{ row.title || row.model }}<small v-if="row.taskId">{{ row.taskId }}</small></td><td>{{ statusLabels[row.status] || row.status }}</td><td>{{ new Date(row.time).toLocaleString('zh-CN') }}</td><td><span v-if="row.elapsedMs!=null">{{ row.elapsedMs }} ms </span>{{ row.error || '—' }}</td></tr></tbody></table>
  </section>
</template>
<style scoped>
.activity{padding:20px;overflow-x:auto}.activity button{margin:0 8px 12px 0}.activity button[aria-pressed=true]{font-weight:bold;border-color:currentColor}.activity table{width:100%;border-collapse:collapse}.activity td,.activity th{padding:10px;text-align:left;border-bottom:1px solid var(--line);overflow-wrap:anywhere}.activity small{display:block}
</style>
