<script setup>
import {computed} from 'vue'
import { courseLocation } from '../learning/navigation.js'
const props=defineProps({plan:{type:Object,required:true}})
const pending=computed(()=>(props.plan.deadlines || []).filter(t=>!t.completed))
const handled=computed(()=>(props.plan.deadlines || []).filter(t=>t.completed))
const labels={overdue:'已逾期',soon:'48 小时内截止',upcoming:'待处理',unknown:'截止时间待补充'}
const due=value=>value?new Intl.DateTimeFormat('zh-CN',{timeZone:'Asia/Shanghai',year:'numeric',month:'2-digit',day:'2-digit',hour:'2-digit',minute:'2-digit',hour12:false}).format(new Date(value)):'教师尚未提供有效截止时间'
const scheduled=id=>props.plan.tasks.some(t=>t.teacherTaskId===id && !t.checked && t.scheduleDay===props.plan.dayKey)
</script>
<template>
 <section class="deadline-reminders panel" aria-label="任务截止提醒">
  <h2>任务截止提醒 <span>（{{pending.length}} 项待处理）</span></h2>
  <p>已逾期与 48 小时内截止任务优先安排。提醒列表包含未排入今日预算的任务；时间均为北京时间。</p>
  <p v-if="!pending.length">暂无待处理的教师任务。截止时间以教师发布的数据为准。</p>
  <article v-for="task in pending" :key="task.taskId" :class="task.urgency">
   <strong>{{labels[task.urgency]}} · {{task.title}}</strong>
   <p>{{task.courseTitle}} · 截止：{{due(task.dueAt)}}</p>
   <p>预计 {{task.estimatedMinutes}} 分钟 · {{scheduled(task.taskId)?'已排入今日安排（可能只安排部分时长）':'尚未排入今日预算，仍需关注截止时间'}}</p>
   <details><summary>查看任务要求</summary><p class="instructions">{{task.instructions || '教师尚未补充任务说明。'}}</p><router-link class="secondary-button" :to="courseLocation(task.courseId)">查看所属课程</router-link></details>
  </article>
  <details v-if="handled.length"><summary>本人标记已处理（{{handled.length}}）</summary><p v-for="task in handled" :key="task.taskId">{{task.title}} · 截止：{{due(task.dueAt)}}</p></details>
  <p>在今日待办中勾选仅表示本人已处理，不代表提交作业、教师验收或获得成绩。页面可见时定期更新，也可手动刷新路径。</p>
 </section>
</template>
<style scoped>
.deadline-reminders{padding:24px;margin:20px 0;overflow-wrap:anywhere}.deadline-reminders h2{font-size:19px}.deadline-reminders h2 span{font-size:14px}.deadline-reminders p{font-size:13px;color:var(--muted);line-height:1.8}.deadline-reminders article{padding:16px;margin:12px 0;border:1px solid var(--line);border-left:4px solid #8795b0;border-radius:10px}.deadline-reminders .soon{border-left-color:#b97808;background:#fffaf0}.deadline-reminders .overdue{border-left-color:#b33030;background:#fff5f5}.deadline-reminders summary{cursor:pointer}.instructions{white-space:pre-wrap}
</style>
