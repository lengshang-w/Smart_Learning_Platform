<script setup>
import { ref, watch } from 'vue'
import { teachingRequest } from '../api.js'
const props = defineProps({ courseId: String })
const emit = defineEmits(['changed'])
const items=ref([]), error=ref(''), busy=ref(false)
let turn=0
async function load() {
  const id=props.courseId, seq=++turn; items.value=[]; error.value=''
  if (!id) return
  try { const result=await teachingRequest(`/api/teacher/courses/${encodeURIComponent(id)}/join-requests`); if(seq===turn) items.value=result.items }
  catch(e) { if(seq===turn) error.value=e.message }
}
async function review(item,decision) {
  const id=props.courseId; busy.value=true; error.value=''
  try { await teachingRequest(`/api/teacher/courses/${encodeURIComponent(id)}/join-requests/${item.requestId}`,{method:'POST',body:{decision}}); if(id===props.courseId){ await load(); emit('changed') } }
  catch(e){error.value=e.message} finally{busy.value=false}
}
watch(()=>props.courseId,load,{immediate:true})
</script>
<template><section class="requests"><h3>学生加入申请</h3><button class="secondary-button" :disabled="busy" @click="load">刷新申请</button><p v-if="error" role="alert">{{ error }}</p><p v-if="!items.length">暂无加入申请。</p><article v-for="item in items" :key="item.requestId"><strong>{{ item.name }}（{{ item.username }}）</strong><span>{{ {pending:'待审核',approved:'已通过',rejected:'已拒绝',cancelled:'已撤回'}[item.status] }}</span><template v-if="item.status==='pending'"><button class="primary-button" :disabled="busy" @click="review(item,'approved')">通过</button><button class="secondary-button" :disabled="busy" @click="review(item,'rejected')">拒绝</button></template></article></section></template>
<style scoped>.requests{border-top:1px solid var(--line);margin-top:24px;padding-top:16px}.requests article{display:flex;align-items:center;gap:16px;flex-wrap:wrap;padding:16px 0;border-bottom:1px solid var(--line)}.requests p,.requests span{font-size:13px;color:var(--muted)}</style>
