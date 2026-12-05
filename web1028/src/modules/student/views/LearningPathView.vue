<script setup>
import { computed, nextTick, onMounted, onBeforeUnmount, ref, watch } from 'vue'
import { useRoute } from 'vue-router'
import { getLearningPath, refreshLearningPath, checkLearningTask, setWeeklyLearningGoal, setStageGoal } from '../learning-plan/api.js'
import { useTaskQuiz } from '../learning-plan/taskActions.js'
import { courseLocation, fromStudentPage, taskLocation } from '../learning/navigation.js'
import LearningTaskList from '../components/LearningTaskList.vue'
import DeadlineReminders from '../components/DeadlineReminders.vue'
import WeeklyLearningGoals from '../components/WeeklyLearningGoals.vue'
import PathHistory from '../components/PathHistory.vue'
import WeekSchedule from '../components/WeekSchedule.vue'
import PathAssessmentResults from '../components/PathAssessmentResults.vue'
import PathScheduleExplanation from '../components/PathScheduleExplanation.vue'
import { assessmentAttempts } from '../learning-plan/assessmentAttempts.js'

const route = useRoute()
const plan = ref(null), busy = ref(false), error = ref('')
const { openQuiz, starting, quizError } = useTaskQuiz()
let alive = true, timer
const todayTasks = computed(() => (plan.value?.tasks || []).filter(item =>
  item.scheduleDay === plan.value.dayKey || item.checkedDay === plan.value.dayKey))
const pending = computed(() => todayTasks.value.filter(item => !item.checked))
const handled = computed(() => (plan.value?.tasks || []).filter(item => item.checked))
const reminders = computed(() => (plan.value?.deadlines || []).filter(item => !item.completed))
const reviewFocus = computed(() => route.query.view === 'review')
const attemptId = computed(() => typeof route.query.attemptId === 'string' ? route.query.attemptId : '')
const assessments = computed(() => (plan.value?.assessmentSummary || []).filter(course =>
  !route.query.courseId || course.courseId === route.query.courseId))
const attempts = computed(() => {
  const items = assessmentAttempts(assessments.value)
  const selected = attemptId.value && items.find(item => item.test.attemptId === attemptId.value)
  return selected ? [selected] : items
})
const reviews = computed(() => {
  const sources = attemptId.value
    ? attempts.value.filter(item => item.test.attemptId === attemptId.value && item.test.source === 'official')
    : assessments.value.map(course => ({ course, points: course.points }))
  return sources.flatMap(({ course, points, test }) => points
    .filter(point => point.status === 'failed' && (test || point.source === 'official'))
    .map(point => ({
      course, point,
      video: (plan.value?.videos || []).find(item => item.kind === 'review' && item.courseId === course.courseId && item.focusPointIds?.includes(point.pointId)),
    }))).sort((a, b) => a.point.percentage - b.point.percentage).slice(0, 3)
})
const quizLink = attempt => fromStudentPage({ path: '/student/quiz', query: { attemptId: attempt } }, route.fullPath)
function evidenceLabel(point) {
  const ids = new Set(point.evidence.map(row => row.attemptId || row.resultId).filter(Boolean))
  if (ids.size > 1) return '综合 ' + ids.size + ' 次作答'
  const row = point.evidence[0]
  return row?.quizTitle ? row.quizTitle + (row.attempt ? ' · 第 ' + row.attempt + ' 次作答' : '') : ''
}
const reviewPanel = ref(null)
watch([reviewFocus, () => Boolean(plan.value)], async ([focus, ready]) => {
  if (!focus || !ready) return
  await nextTick()
  reviewPanel.value?.focus()
})
async function run(action) {
  if (busy.value) return
  busy.value = true
  error.value = ''
  try {
    const result = await action()
    if (alive) plan.value = result
  } catch (failure) {
    if (alive) error.value = failure.message
    if (failure.status === 409) {
      const result = await getLearningPath().catch(() => null)
      if (alive && result) plan.value = result
    }
  } finally { if (alive) busy.value = false }
}
function toggle(item, checked) { run(() => checkLearningTask(item.taskKey, checked, plan.value.revision)) }
function changeGoal(courseId, selected) {
  run(() => setWeeklyLearningGoal(plan.value.weeklyGoals.weekKey, courseId, selected))
}
function wake() { if (document.visibilityState === 'visible') run(getLearningPath) }
onMounted(() => {
  run(getLearningPath)
  timer = setInterval(wake, 60000)
  document.addEventListener('visibilitychange', wake)
})
onBeforeUnmount(() => { alive = false; clearInterval(timer); document.removeEventListener('visibilitychange', wake) })
</script>

<template>
  <div class="page-container learning-path">
    <header class="page-heading">
      <h1>个性化路径</h1>
      <div class="actions">
        <button class="secondary-button" :disabled="busy" @click="run(refreshLearningPath)">手动刷新路径</button>
      </div>
    </header>
    <p v-if="error || quizError" class="notice" role="alert">{{ error || quizError }} <button class="secondary-button" v-if="error" @click="run(getLearningPath)">重新读取</button></p>
    <p v-if="!plan && busy" role="status">正在读取学习路径…</p>
    <template v-if="plan">
      <WeeklyLearningGoals :plan="plan" :busy="busy"
        @plan-updated="value => plan = value" @change-goal="changeGoal" @save-stage="(id, data) => run(() => setStageGoal(id, data))" />
      <WeekSchedule :schedule="plan.weekSchedule || { days: [], unscheduled: [] }" :today="plan.dayKey" :pending-count="pending.length">
        <template #today>
          <h3>今天可以做</h3>
          <p v-if="!pending.length">今天暂无待处理安排。</p>
          <LearningTaskList cards :items="pending" :busy="busy || starting" :from="route.fullPath" @toggle="toggle" @quiz="openQuiz" />
          <details v-if="handled.length" class="secondary-details">
            <summary>已处理 {{ handled.length }} 项</summary>
            <LearningTaskList :items="handled" :busy="busy || starting" :from="route.fullPath" @toggle="toggle" />
          </details>
          <details v-if="reminders.length" class="secondary-details">
            <summary>教师任务截止提醒（{{ reminders.length }}）</summary>
            <DeadlineReminders :plan="plan" />
          </details>
        </template>
      </WeekSchedule>
      <section v-if="reviewFocus || reviews.length" class="panel review-panel" ref="reviewPanel" tabindex="-1">
        <h2>复习建议</h2>
        <p v-if="!reviews.length">当前范围内暂无基于正式成绩的复习建议。</p>
        <div v-else class="review-grid">
          <article v-for="{ course, point, video } in reviews" :key="course.courseId + ':' + point.pointId">
            <h3>{{ point.name }}</h3>
            <p>{{ course.courseTitle }} · 关联题得分率 {{ point.percentage }}%</p>
            <p v-if="evidenceLabel(point)" class="review-evidence">{{ evidenceLabel(point) }}</p>
            <router-link class="secondary-button" v-if="video" :to="taskLocation(video, route.fullPath)">观看复习视频</router-link>
            <router-link class="secondary-button" v-else-if="point.evidence[0]?.attemptId" :to="quizLink(point.evidence[0].attemptId)">查看作答与解析</router-link>
            <router-link class="secondary-button" :to="courseLocation(course.courseId)">查看所属课程</router-link>
          </article>
        </div>
      </section>

      <PathAssessmentResults :attempts="attempts" :selected-id="attemptId" :open="reviewFocus" :from="route.fullPath" />
      <PathScheduleExplanation :plan="plan" />
      <PathHistory />
    </template>
  </div>
</template>

<style scoped>
.page-heading { flex-wrap: wrap; gap: 12px; }
.actions { display: flex; gap: 8px; flex-wrap: wrap; }
.notice { background: #fff4e6; padding: 12px; border-radius: 8px; }
.review-panel { padding: 18px 20px; margin-bottom: 16px; }
h2 { font-size: 1.2rem; margin: 0 0 12px; }
h3 { font-size: 1rem; margin: 14px 0 6px; }
p, li { color: var(--muted); font-size: .85rem; }
summary { cursor: pointer; }
.secondary-details { border-top: 1px solid var(--line); padding-top: 9px; margin-top: 12px; }
article { min-width: 0; overflow-wrap: anywhere; }
article a { margin: 3px 7px 0 0; }
.review-grid { display: grid; grid-template-columns: repeat(3, minmax(0, 1fr)); gap: 12px; }
.review-grid article { border: 1px solid var(--line); border-radius: 10px; padding: 12px; }
.review-grid h3 { margin: 0; }
.review-evidence { margin-top: 4px; }
@media (max-width: 720px) { .review-grid { grid-template-columns: 1fr; } }
</style>
