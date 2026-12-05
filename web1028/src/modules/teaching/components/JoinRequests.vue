<script setup>
import { ref, watch } from 'vue'
import { teachingRequest } from '../api.js'
import CoursePeoplePages from './CoursePeoplePages.vue'
const props = defineProps({ courseId: String, refreshKey: Number })
const emit = defineEmits(['changed'])
const items=ref([]), error=ref(''), busy=ref(false), loading=ref(false)
const labels = { pending: '待审核', approved: '已通过', rejected: '已拒绝', cancelled: '已撤回' }
let turn=0
async function load() {
  const id=props.courseId, seq=++turn; error.value=''; loading.value=Boolean(id)
  if (!id) return
  try { const result=await teachingRequest(`/api/teacher/courses/${encodeURIComponent(id)}/join-requests`); if(seq===turn) items.value=result.items }
  catch(e) { if(seq===turn) error.value=e.message }
  finally { if (seq === turn) loading.value = false }
}
async function review(item,decision) {
  const id=props.courseId; busy.value=true; error.value=''
  try { await teachingRequest(`/api/teacher/courses/${encodeURIComponent(id)}/join-requests/${item.requestId}`,{method:'POST',body:{decision}}); if(id===props.courseId){ await load(); emit('changed') } }
  catch(e){if(id===props.courseId) error.value=e.message} finally{busy.value=false}
}
watch([()=>props.courseId, ()=>props.refreshKey], ([id], [previousId]) => {
  if (id !== previousId) items.value = []
  load()
}, {immediate:true})
</script>
<template>
  <section class="requests" aria-label="学生加入申请" :aria-busy="loading">
    <header><h3>学生加入申请</h3><button type="button" class="secondary-button" :disabled="busy || loading" @click="load">刷新申请</button></header>
    <p v-if="error" role="alert">{{ error }}</p>
    <p v-else-if="loading" role="status">正在读取申请…</p>
    <p v-else-if="!items.length">暂无加入申请。</p>
    <CoursePeoplePages :key="courseId" :items="items" label="加入申请分页" v-slot="{ rows }">
      <div class="table-scroll">
        <table class="teacher-data-table">
          <thead><tr><th scope="col">学生</th><th scope="col">状态</th><th scope="col" class="people-actions">操作</th></tr></thead>
          <tbody><tr v-for="item in rows" :key="item.requestId">
            <th scope="row">{{ item.name }}<small>{{ item.username }}</small></th>
            <td>{{ labels[item.status] }}</td>
            <td class="people-actions"><div v-if="item.status === 'pending'" class="teacher-actions">
              <button type="button" class="primary-button" :disabled="busy || loading" @click="review(item, 'approved')">通过</button>
              <button type="button" class="secondary-button danger-button" :disabled="busy || loading" @click="review(item, 'rejected')">拒绝</button>
            </div></td>
          </tr></tbody>
        </table>
      </div>
    </CoursePeoplePages>
  </section>
</template>

<style scoped>
.requests { border-top: 1px solid var(--line); margin-top: 24px; padding-top: 16px; }
header { display: flex; align-items: center; justify-content: space-between; gap: 12px; margin-bottom: 8px; }
p, small { font-size: 13px; color: var(--muted); font-weight: 400; }
small { display: block; margin-top: 3px; }
.table-scroll { overflow: auto; padding: 2px; }
table { min-width: 420px; }
</style>
