<script setup>
import { onMounted, onBeforeUnmount, ref } from 'vue'
import { getLearningPath, refreshLearningPath, checkLearningTask } from '../learning-plan/api.js'
import { playbackLocation } from '../playback/api.js'
import TaskExecution from '../components/TaskExecution.vue'
import DeadlineReminders from '../components/DeadlineReminders.vue'
const plan=ref(null), busy=ref(false), error=ref('')
let alive=true, timer
async function run(action) {
  if(busy.value) return
  busy.value=true; error.value=''
  try { const result=await action(); if(alive) plan.value=result }
  catch(e) { if(alive) error.value=e.message }
  finally { if(alive) busy.value=false }
}
const location=item=>item.videoId ? playbackLocation({...item,source:'course'}) : {path:'/student/course-content',query:{courseId:item.courseId}}
function toggle(item,event) {
  const checked=event.target.checked
  event.target.checked=item.checked
  run(()=>checkLearningTask(item.taskKey,checked,plan.value.revision))
}
function wake(){if(document.visibilityState==='visible')run(getLearningPath)}
onMounted(()=>{run(getLearningPath);timer=setInterval(wake,60000);document.addEventListener('visibilitychange',wake)})
onBeforeUnmount(()=>{alive=false;clearInterval(timer);document.removeEventListener('visibilitychange',wake)})
</script>
<template>
  <div class="page-container learning-path" :aria-busy="busy">
    <header class="page-heading"><div><p class="eyebrow">MY LEARNING PATH</p><h1>智能学习路径</h1><p>每天有安排，每一步都有依据。</p></div><button class="primary-button" :disabled="busy" @click="run(refreshLearningPath)">{{busy?'正在更新…':'手动刷新路径'}}</button></header>
    <p v-if="error" class="error" role="alert">{{error}} <button @click="run(getLearningPath)" :disabled="busy">重新读取</button></p>
    <template v-if="plan">
      <section class="panel summary"><div><h2>今天计划学习 {{plan.budgetMinutes}} 分钟</h2><p>{{plan.budgetSource}} · {{plan.dayKey}} · 第 {{plan.revision}} 版</p></div><router-link to="/student/student-twin">调整每日目标与查看画像 →</router-link></section>
      <p class="hint">每天自动更新，也可手动刷新。同周保留已勾选项，周一清理；未完成项按最新课程、测验和时间预算重新安排。</p>
      <details v-if="plan.budgetEvidence" class="panel budget-evidence"><summary>每日预算依据：{{plan.budgetSource}}</summary><p>最近 7 个已结束日期中有 {{plan.budgetEvidence.sampleDays}} 天可用记录，至少 3 天后按平均有效时长安排。当前日均 {{plan.budgetEvidence.averageMinutes ?? '暂无'}} 分钟，个人目标上限 {{plan.budgetEvidence.manualTargetMinutes ?? '未设置'}} 分钟。预算最少 1 分钟，按整分钟取近似值。</p><p>跨页面重叠观看只计一次；当天学习不改变当天预算。无记录且采集不完整的日期不当作零学习日。部分日期仅有实际保存的学习记录，统计可能不完整。</p><ul><li v-for="day in plan.budgetEvidence.days" :key="day.date">{{day.date}}：{{(day.effectiveMs/60000).toFixed(1)}} 分钟 · {{day.included ? (day.coverageKnown?'纳入日均':'按已有记录纳入'):'记录不足，未纳入'}}</li></ul></details>
      <p v-if="plan.today" class="hint">今日有效学习 {{ (plan.today.effectiveMs/60000).toFixed(1) }} 分钟 · 距离今日预算还差 {{ (plan.today.remainingMs/60000).toFixed(1) }} 分钟。时长来自已保存的有效观看，勾选不会增加时长。</p>
      <p v-if="plan.missing.length" class="notice">暂缺{{plan.missing.join('、')}}，相应推荐暂不启用；已有成绩和课程内容仍可用于安排学习。</p>
      <p v-if="plan.unavailableVideos" class="notice">{{plan.unavailableVideos}} 项视频依据暂不可用，已跳过；稍后可刷新重试。</p>
      <DeadlineReminders :plan="plan" />
      <section class="panel assessments"><h2>测验成绩与薄弱点</h2><p class="hint">正式测验取最近一次有效提交，按关联题目的得分率等权平均；未提交的重做不覆盖已有成绩。已有正式成绩的课程停用旧汇总与演示成绩。未关联知识点的题目不参与薄弱点计算。</p>
        <p v-if="!plan.assessmentSummary?.some(c=>c.tests.length)">尚无可用测验成绩，未测不等于薄弱。</p>
        <article v-for="course in (plan.assessmentSummary || []).filter(c=>c.tests.length)" :key="course.courseId">
          <h3>{{course.courseTitle}}</h3><p>薄弱参考线：{{course.threshold}}%。仅表示本组测验表现，不等于完整知识掌握度。</p>
          <p v-if="course.tests.some(t=>t.source==='demo')" class="notice">包含演示成绩，仅用于功能验证，不是真实测验记录。</p>
          <ul><li v-for="test in course.tests" :key="test.resultId">{{test.title}} · 第 {{test.attempt}} 次 · {{test.score}} / {{test.maxScore}} {{test.source==='demo'?'（演示）':''}} <router-link v-if="test.attemptId" :to="{path:'/student/quiz',query:{attemptId:test.attemptId}}">回看作答记录</router-link><span v-if="test.unmappedQuestionCount"> · {{test.unmappedQuestionCount}} 题未关联知识点</span></li></ul>
          <article v-for="point in course.points" :key="point.pointId"><strong>{{point.name}} · {{point.percentage}}% · {{point.status==='failed'?'需优先复习':'达到参考线'}}</strong><p>{{point.source==='demo'?'演示依据':'正式依据'}} · {{point.quizCount}} 个测验<span v-if="point.aggregation==='question_mean'"> · {{point.questionCount}} 题的得分率平均</span><span v-else> · 旧汇总口径 {{point.score}} / {{point.maxScore}}</span></p>
            <p v-if="point.status==='failed' && !point.matchedVideoCount">暂无匹配正式视频，已提供知识点复习待办。</p>
            <details><summary>查看成绩依据</summary><p v-for="e in point.evidence" :key="e.resultId+':'+(e.questionId || '')">{{e.sectionTitle}} · {{e.quizTitle}}（第 {{e.attempt}} 次）：{{e.score}} / {{e.maxScore}}<span v-if="e.questionTitle"> · {{e.questionTitle}}</span> <router-link v-if="e.attemptId" :to="{path:'/student/quiz',query:{attemptId:e.attemptId}}">回看本次作答</router-link></p></details>
          </article>
          <p v-if="course.unmappedQuizzes.length">以下测验存在未关联知识点的题目或仅有总分，未关联部分不作知识点归因：{{course.unmappedQuizzes.join('、')}}</p>
        </article>
      </section>
      <div class="columns"><section class="panel tasks"><h2>学习待办</h2><p class="hint">勾选仅表示这项安排已处理，不等于测验通过或课程完成。长视频可分天学习。</p>
        <p v-if="!plan.tasks.length">暂无待办。可先加入课程，或等待教师发布内容。</p>
        <article v-for="item in plan.tasks" :key="item.taskKey" :class="{checked:item.checked}">
          <label><input type="checkbox" :checked="item.checked" :disabled="busy" @change="toggle(item,$event)"><strong>{{item.title}}</strong></label>
          <p>{{item.courseTitle}} · {{item.scheduleDay || '本周'}} · 安排 {{Number(item.plannedMinutes.toFixed(1))}} 分钟 {{item.durationEstimated?'（复习建议时长）':''}} <span v-if="item.checked">· 已勾选</span></p><p>{{item.reason}}</p>
          <TaskExecution :item="item" />
          <router-link v-if="!item.checked" :to="location(item)">开始学习 →</router-link>
        </article>
      </section><aside class="panel"><h2>课程推荐</h2><p class="hint">优先展示已加入且已发布、能够直接学习的课程。</p><p v-if="!plan.courses.length">还没有可学习的课程。</p><article v-for="course in plan.courses" :key="course.courseId"><h3>{{course.title}}</h3><p>{{course.reason}}</p><router-link :to="{path:'/student/course-content',query:{courseId:course.courseId}}">查看课程 →</router-link></article><router-link to="/student/course-content">查找与加入课程 →</router-link></aside></div>
      <section class="panel videos"><h2>知识点与视频推荐</h2><p class="hint">优先复习未通过的知识点，再学习前置测验已通过的后继知识点，最后接续课程目录。</p><p v-if="!plan.videos.length">暂无可推荐视频。</p><div class="video-grid"><article v-for="item in plan.videos" :key="item.taskKey"><h3>{{item.title}}</h3><p>{{item.courseTitle}} · 视频约 {{item.durationMinutes}} 分钟</p><p>{{item.points.map(p=>p.name).join(' / ') || '正式知识点标识尚未提供'}}</p><p>{{item.reason}}</p><router-link :to="location(item)">观看视频 →</router-link></article></div></section>
    </template><p v-else-if="busy" role="status">正在读取你的学习安排…</p>
  </div>
</template>
<style scoped>
.assessments{padding:24px;margin:22px 0}.assessments li{line-height:1.8;font-size:13px}.assessments summary{cursor:pointer;color:var(--brand)}
.budget-evidence{padding:18px;margin:16px 0;font-size:13px;line-height:1.8}.budget-evidence summary{cursor:pointer}

.learning-path p{color:var(--muted);line-height:1.8}.summary{padding:24px;display:flex;align-items:center;justify-content:space-between;gap:20px;background:linear-gradient(110deg,#f1efff,#fff)}h2{font-size:19px}h3{font-size:16px}.columns{display:grid;grid-template-columns:2fr 1fr;gap:22px;margin:22px 0}.columns>.panel,.videos{padding:24px}article{border:1px solid var(--line);border-radius:12px;padding:18px;margin:14px 0;overflow-wrap:anywhere}article p{font-size:13px;margin:8px 0}label{display:flex;gap:12px;align-items:center;cursor:pointer}input{width:18px;height:18px;accent-color:var(--brand)}.checked{background:#f4f8f6}.checked strong{text-decoration:line-through;color:var(--muted)}.hint{font-size:13px}.notice,.error{padding:12px 18px;border-radius:10px;background:#fff6e6}.error{color:#a22}.video-grid{display:grid;grid-template-columns:repeat(3,minmax(0,1fr));gap:16px}button:disabled{opacity:.6;cursor:wait}a:focus-visible,input:focus-visible,button:focus-visible{outline:2px solid var(--brand);outline-offset:4px}@media(max-width:1000px){.columns{grid-template-columns:1fr}.video-grid{grid-template-columns:repeat(2,minmax(0,1fr))}}@media(max-width:600px){.summary{display:block}.video-grid{grid-template-columns:1fr}.page-heading{gap:16px;flex-wrap:wrap}}
</style>
