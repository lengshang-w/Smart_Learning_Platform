<script setup>
import { ref, watch } from 'vue'
import { teachingRequest } from '../api.js'
import JoinRequests from './JoinRequests.vue'
const props=defineProps({courseId:String})
const items=ref([]),studentId=ref(''),error=ref(''),busy=ref(false),requestVersion=ref(0)
let turn=0
const labels={active:'在课',left:'已退出',removed:'已移除'}
async function load(){
 const id=props.courseId,seq=++turn;items.value=[];error.value=''
 if(!id)return
 try{const result=await teachingRequest(`/api/teacher/courses/${encodeURIComponent(id)}/members`);if(seq===turn)items.value=result.items}
 catch(e){if(seq===turn)error.value=e.message}
}
async function change(item,remove=false){
 const id=props.courseId
 if(remove && !window.confirm(`确定移除 ${item.name}？学习记录会保留。`))return
 busy.value=true;error.value=''
 try{
  const base=`/api/teacher/courses/${encodeURIComponent(id)}/members`
  await teachingRequest(remove?`${base}/${encodeURIComponent(item.studentId)}/remove`:base,{method:'POST',body:remove?{revision:item.revision}:{studentId:item?.studentId || studentId.value.trim(),...(item?{revision:item.revision}:{})}})
  if(id===props.courseId){studentId.value='';requestVersion.value++;await load()}
 }catch(e){if(id===props.courseId)error.value=e.message}finally{busy.value=false}
}
watch(()=>props.courseId,()=>{studentId.value='';load()},{immediate:true})
</script>
<template>
 <section aria-label="课程成员管理">
  <h2>课程成员</h2><p class="sub">移除或退出保留学习记录；重新加入后按当前课程安排恢复进度。</p>
  <form @submit.prevent="change(null)"><label>学生 ID<input v-model="studentId" maxlength="128" :disabled="busy" required placeholder="请输入学生 ID" /></label><button class="primary-button" :disabled="busy || !courseId || !studentId.trim()">添加成员</button><button type="button" class="secondary-button" :disabled="busy" @click="load">刷新成员</button></form>
  <p v-if="error" role="alert">{{ error }}</p><p v-if="!items.length">暂无成员关系。</p>
  <article v-for="item in items" :key="item.studentId" class="member-row">
   <div><strong>{{ item.name }}（{{ item.username }}）</strong><p>{{ item.studentId }} · {{ labels[item.status] }}{{ item.accountStatus==='disabled'?' · 账号已停用':'' }}</p></div>
   <router-link v-if="item.status==='active'" class="secondary-button" :to="`/teacher/students/${encodeURIComponent(item.studentId)}/portrait`">查看画像</router-link>
   <button v-if="item.status==='active'" class="secondary-button" :disabled="busy" @click="change(item,true)">移除成员</button>
   <button v-else class="secondary-button" :disabled="busy || item.accountStatus==='disabled'" @click="change(item)">重新添加</button>
  </article>
  <JoinRequests :key="requestVersion" :course-id="courseId" @changed="load" />
 </section>
</template>
<style scoped>
form,.member-row{display:flex;align-items:center;flex-wrap:wrap;gap:16px;margin:16px 0}.member-row{padding:16px 0;border-bottom:1px solid var(--line)}label{display:grid;gap:8px}input{padding:10px;border:1px solid var(--line);border-radius:8px}p{color:var(--muted);font-size:13px}.member-row div{flex:1;min-width:180px}
</style>
