<script setup>
import { onMounted, ref } from 'vue'
import { teachingRequest } from '../api.js'
const props = defineProps({ courseId: String, chapters: Array })
const items=ref([]), busy=ref(false), error=ref(''), report=ref(null), reportId=ref('')
const id=ref(crypto.randomUUID()), title=ref(''), dueDate=ref(''), selected=ref([]), revision=ref(1)
const today=new Intl.DateTimeFormat('sv-SE',{timeZone:'Asia/Shanghai'}).format(new Date())
const base=()=>`/api/teacher/courses/${encodeURIComponent(props.courseId)}/stage-goals`
const labels={completed:'已完成',blocked:'内容暂不可用',overdue:'已逾期',at_risk:'有延期风险',on_track:'按计划推进'}
function reset(){id.value=crypto.randomUUID();title.value='';dueDate.value='';selected.value=(props.chapters||[]).map(c=>c.chapterId);revision.value=1}
async function run(fn){if(busy.value)return;busy.value=true;error.value='';try{await fn()}catch(e){error.value=e.message;report.value=null}finally{busy.value=false}}
async function load(){items.value=(await teachingRequest(base())).items}
function edit(item){id.value=item.goalId;title.value=item.title;dueDate.value=item.dueDate;selected.value=[...item.chapterIds];revision.value=item.revision+1}
async function save(){await run(async()=>{await teachingRequest(base()+'/'+encodeURIComponent(id.value),{method:'PUT',body:{title:title.value,chapterIds:selected.value,dueDate:dueDate.value,revision:revision.value,status:'active'}});await load();report.value=null;reset()})}
async function cancel(item){await run(async()=>{await teachingRequest(base()+'/'+encodeURIComponent(item.goalId),{method:'PUT',body:{title:item.title,chapterIds:item.chapterIds,dueDate:item.dueDate,revision:item.revision+1,status:'cancelled'}});await load();report.value=null;reset()})}
async function show(item, page=1){await run(async()=>{reportId.value=item.goalId;report.value=await teachingRequest(base()+'/'+encodeURIComponent(item.goalId)+'/students?page='+page)})}
onMounted(()=>{reset();run(load)})
</script>
<template>
  <section class="stage-goals" aria-label="教师阶段目标" :aria-busy="busy">
    <h2>课程阶段目标</h2>
    <p>选择截止日期前应完成的章节。已发布课程的有效成员会收到要求，学生端与自主目标合并排期，同一内容只安排一次。</p>
    <p>完成要求：所选章节全部视频完成、测验有效提交。章节内内容按当前目录计算；新增章节需另行选择。</p>
    <p v-if="error" role="alert">{{error}}</p>
    <form @submit.prevent="save">
      <label>目标名称 <input v-model="title" required maxlength="150" :disabled="busy"></label>
      <label>截止日期 <input v-model="dueDate" type="date" required :min="today" :disabled="busy"></label>
      <fieldset :disabled="busy">
        <legend>目标章节</legend>
        <label v-for="chapter in chapters" :key="chapter.chapterId" class="chapter-option">
          <input type="checkbox" v-model="selected" :value="chapter.chapterId">
          <span>{{ chapter.title }}</span>
        </label>
        <p v-if="!chapters?.length">请先建立课程章节。</p>
      </fieldset>
      <p>截止按北京时间当日结束计算，支持未来365天。系统不会替学生增加每日预算。</p>
      <button class="primary-button" :disabled="busy || !selected.length">{{revision===1?'发布阶段目标':'保存修改'}}</button>
      <button type="button" class="secondary-button" :disabled="busy" @click="reset">新建目标</button>
    </form>
    <p v-if="!items.length">尚未布置阶段目标。</p>
    <article v-for="item in items" :key="item.goalId">
      <h3>{{item.title}}</h3><p>{{item.chapterIds.length}} 章 · 截止 {{item.dueDate}} · {{item.status==='active'?'有效':'已撤回'}} · 第 {{item.revision}} 版</p>
      <button v-if="item.status==='active'" class="secondary-button" :disabled="busy" @click="edit(item)">修改目标</button>
      <button v-if="item.status==='active'" class="secondary-button danger-button" :disabled="busy" @click="cancel(item)">撤回目标</button>
      <button class="secondary-button" :disabled="busy" @click="show(item)">查看学生进度</button>
    </article>
    <section v-if="report" aria-label="阶段目标学生进度">
      <h3>{{report.goal.title}} · 学生进度</h3><p>当前有效成员 {{report.total}} 人</p>
      <article v-for="student in report.items" :key="student.studentId">
        <strong>{{student.name}}</strong>
        <p v-if="student.progress">{{labels[student.progress.status]}} · 视频 {{student.progress.completedVideos}}/{{student.progress.videoCount}} · 测验 {{student.progress.completedQuizzes}}/{{student.progress.quizCount}}<span v-if="student.progress.shortfallMinutes"> · 截止前预计缺少 {{student.progress.shortfallMinutes}} 分钟</span></p>
        <p v-else>目标已撤回或课程尚未发布，当前不参与学生排期。</p>
        <router-link class="secondary-button" :to="`/teacher/students/${encodeURIComponent(student.studentId)}/portrait`">查看画像</router-link>
      </article>
      <button class="secondary-button" :disabled="busy || report.page<=1" @click="show({goalId:reportId},report.page-1)">上一页</button>
      <span>第 {{report.page}} 页</span>
      <button class="secondary-button" :disabled="busy || report.page*report.pageSize>=report.total" @click="show({goalId:reportId},report.page+1)">下一页</button>
    </section>
  </section>
</template>
<style scoped>
.stage-goals{min-width:0}p{color:var(--muted);font-size:13px;line-height:1.7}form>label{display:block;margin:12px 0}input:not([type=checkbox]){padding:8px;max-width:100%;box-sizing:border-box;border:1px solid var(--line);border-radius:6px}fieldset{min-width:0;border:1px solid var(--line)}article{padding:16px 0;border-top:1px solid var(--line);overflow-wrap:anywhere}button{margin:6px 8px 6px 0}h3{font-size:16px}
.chapter-option { display: grid; grid-template-columns: 16px minmax(0, 1fr); align-items: start; gap: 10px; margin: 12px 0; }
.chapter-option span { overflow-wrap: anywhere; }
</style>
