<script setup>
import { ref, watch } from 'vue'
import { teachingRequest } from '../api.js'
import JoinRequests from './JoinRequests.vue'
import CoursePeoplePages from './CoursePeoplePages.vue'
const props=defineProps({courseId:String})
const items=ref([]),studentId=ref(''),error=ref(''),busy=ref(false),requestVersion=ref(0)
let turn=0
const labels={active:'在课',left:'已退出',removed:'已移除'}
async function load(){
 const id=props.courseId,seq=++turn;error.value=''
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
watch(()=>props.courseId,()=>{studentId.value='';items.value=[];load()},{immediate:true})
</script>
<template>
 <section aria-label="课程成员管理">
  <h2>课程成员</h2><p class="sub">移除或退出保留学习记录；重新加入后按当前课程安排恢复进度。</p>
  <form @submit.prevent="change(null)"><label>学生 ID<input v-model="studentId" maxlength="128" :disabled="busy" required placeholder="请输入学生 ID" /></label><button class="primary-button" :disabled="busy || !courseId || !studentId.trim()">添加成员</button><button type="button" class="secondary-button" :disabled="busy" @click="load">刷新成员</button></form>
  <p v-if="error" role="alert">{{ error }}</p><p v-if="!items.length">暂无成员关系。</p>
  <CoursePeoplePages :key="courseId" :items="items" label="课程成员分页" v-slot="{ rows }">
   <div class="table-scroll">
    <table class="teacher-data-table">
     <thead><tr><th scope="col">学生</th><th scope="col">学生 ID</th><th scope="col">状态</th><th scope="col" class="people-actions">操作</th></tr></thead>
     <tbody><tr v-for="item in rows" :key="item.studentId">
      <th scope="row">{{ item.name }}<small>{{ item.username }}</small></th>
      <td>{{ item.studentId }}</td>
      <td>{{ labels[item.status] }}<template v-if="item.accountStatus === 'disabled'"> · 账号已停用</template></td>
      <td class="people-actions"><div class="teacher-actions">
       <template v-if="item.status === 'active'">
        <router-link class="secondary-button" :to="`/teacher/students/${encodeURIComponent(item.studentId)}/portrait`">查看画像</router-link>
        <button type="button" class="secondary-button danger-button" :disabled="busy" @click="change(item, true)">移除成员</button>
       </template>
       <button v-else type="button" class="secondary-button" :disabled="busy || item.accountStatus === 'disabled'" @click="change(item)">重新添加</button>
      </div></td>
     </tr></tbody>
    </table>
   </div>
  </CoursePeoplePages>
  <JoinRequests :course-id="courseId" :refresh-key="requestVersion" @changed="load" />
 </section>
</template>
<style scoped>
form { display: flex; align-items: flex-end; flex-wrap: wrap; gap: 12px; margin: 16px 0; }
label { display: grid; gap: 6px; }
p, small { color: var(--muted); font-size: 13px; font-weight: 400; }
small { display: block; margin-top: 3px; }
.table-scroll { overflow: auto; padding: 2px; }
table { min-width: 560px; }
td { overflow-wrap: anywhere; }
</style>
