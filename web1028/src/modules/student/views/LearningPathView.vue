<script setup>
import { onMounted, onBeforeUnmount, ref } from 'vue'
import { useRouter } from 'vue-router'
import { getLearningPath, refreshLearningPath, checkLearningTask, setWeeklyLearningGoal, setStageGoal, startPathQuiz } from '../learning-plan/api.js'
import { playbackLocation } from '../playback/api.js'
import TaskExecution from '../components/TaskExecution.vue'
import DeadlineReminders from '../components/DeadlineReminders.vue'
import WeeklyLearningGoals from '../components/WeeklyLearningGoals.vue'
import PathHistory from '../components/PathHistory.vue'
import WeekSchedule from '../components/WeekSchedule.vue'
const plan=ref(null), busy=ref(false), error=ref('')
const router = useRouter(), quizRequestKeys = new Map()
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
function changeGoal(courseId, selected) {
  const week = plan.value.weeklyGoals.weekKey
  run(() => setWeeklyLearningGoal(week, courseId, selected))
}
async function openQuiz(quizId) {
  if (busy.value) return
  busy.value = true
  error.value = ''
  try {
    if (!quizRequestKeys.has(quizId)) quizRequestKeys.set(quizId, crypto.randomUUID())
    const result = await startPathQuiz(quizId, quizRequestKeys.get(quizId))
    quizRequestKeys.delete(quizId)
    await router.push({ path: '/student/quiz', query: { attemptId: result.attemptId } })
  } catch (e) {
    if (alive) error.value = e.message
  } finally {
    if (alive) busy.value = false
  }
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
      <section class="panel summary"><div><h2>每日排期预算 {{plan.budgetMinutes}} 分钟</h2><p>{{plan.budgetSource}} · {{plan.dayKey}} · 第 {{plan.revision}} 版</p></div><router-link to="/student/student-twin">设置每日学习时长目标与查看画像 →</router-link></section>
      <p class="hint">每天自动更新，也可手动刷新。同周保留已勾选项，周一清理；未完成项按最新课程、测验和时间预算重新安排。</p>
      <details v-if="plan.budgetEvidence" class="panel budget-evidence"><summary>每日预算依据：{{plan.budgetSource}}</summary><p>前三个已结束日期的已记录有效时长之和 ÷ 3，与 120 分钟取较大值。当前三日日均 {{plan.budgetEvidence.averageMinutes}} 分钟。</p><p>视频与测验活动的重叠区间只计一次，当天记录从次日开始影响预算。个人每日时长目标用于画像统计。</p><p v-if="plan.budgetEvidence.partialDays">{{plan.budgetEvidence.partialDays}} 天的采集覆盖不完整，均值仅反映已保存的学习记录，可能低估实际学习。</p><ul><li v-for="day in plan.budgetEvidence.days" :key="day.date">{{day.date}}：{{(day.effectiveMs/60000).toFixed(1)}} 分钟 · {{day.coverageKnown ? '采集覆盖完整' : '按已保存记录计算'}}</li></ul></details>
      <p v-if="plan.today" class="hint">今日有效学习 {{ (plan.today.effectiveMs/60000).toFixed(1) }} 分钟 · 距离今日预算还差 {{ (plan.today.remainingMs/60000).toFixed(1) }} 分钟。时长来自已保存的视频与测验活动，勾选不会增加时长。</p>
      <p v-if="plan.missing.length" class="notice">暂缺{{plan.missing.join('、')}}，相应推荐暂不启用；已有成绩和课程内容仍可用于安排学习。</p>
      <p v-if="plan.unavailableVideos" class="notice">{{plan.unavailableVideos}} 项视频依据暂不可用，已跳过；稍后可刷新重试。</p>
      <section v-if="plan.courseSequence" class="panel budget-evidence" aria-label="课程顺序后继">
        <h2>课程顺序后继</h2><p>同一课程按章、小节顺序推进：视频 → 已配置的测验 → 下一小节。测验低分会推荐复习，不阻断后续学习；未配置测验不阻断目录推进。</p>
        <p>这表示教学顺序，不是严格的知识点依赖关系。后续预排不代表已完成；已开始的测验保留原试卷与解锁依据。</p>
        <p v-if="plan.courseSequence.skippedQuizzes.length" class="notice">{{plan.courseSequence.skippedQuizzes.map(q=>q.courseTitle+' · '+q.sectionTitle).join('、')}}：测验尚未配置题目，暂跳过排期；涉及该测验的阶段目标仍提示内容缺失。</p>
        <details v-for="course in plan.courseSequence.courses" :key="course.courseId"><summary>{{course.courseTitle}} · 查看小节顺序</summary>
          <ol><li v-for="section in course.sections" :key="section.sectionId">{{section.chapterTitle}} / {{section.title}} · {{({pending_video:'待完成视频',pending_quiz:'待提交测验',completed:'已完成配置内容',empty:'暂无可执行内容'})[section.state]}}<strong v-if="section.sectionId===course.currentSectionId"> · 当前推进位置</strong><span v-if="!section.assessmentConfigured"> · 暂无配置的测验依据</span><p v-if="section.points.length">相关知识点：{{section.points.map(p=>p.name).join('、')}}</p></li></ol>
        </details>
      </section>
      <DeadlineReminders :plan="plan" />
      <WeeklyLearningGoals v-if="plan.weeklyGoals" :goals="plan.weeklyGoals"
        :options="plan.weeklyGoalOptions" :busy="busy" :today="plan.dayKey" @plan-updated="value => plan=value" @change-goal="changeGoal" @save-stage="(id, data) => run(() => setStageGoal(id, data))" />
      <WeekSchedule v-if="plan.weekSchedule" :schedule="plan.weekSchedule" :today="plan.dayKey" />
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
          <label v-if="!item.quizId && !item.confirmedCompletion"><input type="checkbox" :checked="item.checked" :disabled="busy" @change="toggle(item,$event)"><strong>{{item.title}}</strong></label>
          <strong v-else>{{ item.title }}</strong>
          <p>{{item.courseTitle}} · {{item.scheduleDay || '本周'}} · 安排 {{Number(item.plannedMinutes.toFixed(1))}} 分钟 {{item.durationEstimated?'（预计时长）':''}} <span v-if="item.checked">· {{ item.confirmedCompletion ? (item.quizId ? '已提交' : '已完成') : '已勾选' }}</span><span v-if="item.weeklyGoal"> · 阶段目标</span></p>
          <p v-if="item.deadlineAt">截止 {{ item.deadlineAt.slice(0, 16).replace('T', ' ') }}</p>
          <p>{{item.reason}}</p>
          <TaskExecution :item="item" />
          <button v-if="item.quizId && !item.checked" type="button" class="secondary-button" :disabled="busy" @click="openQuiz(item.quizId)">开始测验 →</button>
          <router-link v-else-if="!item.checked" :to="location(item)">开始学习 →</router-link>
        </article>
      </section><aside class="panel"><h2>课程推荐</h2><p class="hint">优先展示已加入且已发布、能够直接学习的课程。</p><p v-if="!plan.courses.length">还没有可学习的课程。</p><article v-for="course in plan.courses" :key="course.courseId"><h3>{{course.title}}</h3><p>{{course.reason}}</p><router-link :to="{path:'/student/course-content',query:{courseId:course.courseId}}">查看课程 →</router-link></article><router-link to="/student/course-content">查找与加入课程 →</router-link></aside></div>
      <section class="panel videos"><h2>知识点与视频推荐</h2><p class="hint">优先复习测验薄弱点，其次安排阶段目标的视频，后续内容按课程目录顺序推进；不以知识点前置条件封锁学习。</p><p v-if="!plan.videos.length">暂无可推荐视频。</p><div class="video-grid"><article v-for="item in plan.videos" :key="item.taskKey"><h3>{{item.title}}</h3><p>{{item.courseTitle}} · 视频约 {{item.durationMinutes}} 分钟</p><p>{{item.points.map(p=>p.name).join(' / ') || '正式知识点标识尚未提供'}}</p><p>{{item.reason}}</p><router-link :to="location(item)">观看视频 →</router-link></article></div></section>
    </template><p v-else-if="busy" role="status">正在读取你的学习安排…</p>
    <PathHistory />
  </div>
</template>
<style scoped>
.assessments{padding:24px;margin:22px 0}.assessments li{line-height:1.8;font-size:13px}.assessments summary{cursor:pointer;color:var(--brand)}
.budget-evidence{padding:18px;margin:16px 0;font-size:13px;line-height:1.8}.budget-evidence summary{cursor:pointer}

.learning-path p{color:var(--muted);line-height:1.8}.summary{padding:24px;display:flex;align-items:center;justify-content:space-between;gap:20px;background:linear-gradient(110deg,#f1efff,#fff)}h2{font-size:19px}h3{font-size:16px}.columns{display:grid;grid-template-columns:2fr 1fr;gap:22px;margin:22px 0}.columns>.panel,.videos{padding:24px}article{border:1px solid var(--line);border-radius:12px;padding:18px;margin:14px 0;overflow-wrap:anywhere}article p{font-size:13px;margin:8px 0}label{display:flex;gap:12px;align-items:center;cursor:pointer}input{width:18px;height:18px;accent-color:var(--brand)}.checked{background:#f4f8f6}.checked strong{text-decoration:line-through;color:var(--muted)}.hint{font-size:13px}.notice,.error{padding:12px 18px;border-radius:10px;background:#fff6e6}.error{color:#a22}.video-grid{display:grid;grid-template-columns:repeat(3,minmax(0,1fr));gap:16px}button:disabled{opacity:.6;cursor:wait}a:focus-visible,input:focus-visible,button:focus-visible{outline:2px solid var(--brand);outline-offset:4px}@media(max-width:1000px){.columns{grid-template-columns:1fr}.video-grid{grid-template-columns:repeat(2,minmax(0,1fr))}}@media(max-width:600px){.summary{display:block}.video-grid{grid-template-columns:1fr}.page-heading{gap:16px;flex-wrap:wrap}}
</style>
