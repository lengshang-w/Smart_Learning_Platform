<script setup>
import { computed, onMounted, onBeforeUnmount, ref, watch } from 'vue'
import { useRoute, useRouter } from 'vue-router'
import { getLearningPath, checkLearningTask } from '../learning-plan/api.js'
import { useTaskQuiz } from '../learning-plan/taskActions.js'
import LearningTaskList from './LearningTaskList.vue'
import DeadlineReminders from './DeadlineReminders.vue'

const props = defineProps({ target: { type: Object, default: null }, resumeVideoId: { type: String, default: '' }, resumeCourseId: { type: String, default: '' }, resumeSectionId: { type: String, default: '' } })
const route = useRoute(), router = useRouter()
const plan = ref(null), error = ref(''), busy = ref(false)
const { openQuiz, starting, quizError } = useTaskQuiz()
const expanded = computed(() => route.query.tasks === 'all')
let alive = true, timer
const items = computed(() => (plan.value?.tasks || []).filter(task => {
  if (task.scheduleDay !== plan.value.dayKey && task.checkedDay !== plan.value.dayKey) return false
  if (!props.target) return true
  return task.videoId === props.target.videoId && task.courseId === props.target.courseId &&
    task.sectionId === props.target.sectionId && props.target.source === 'course'
}))
const pending = computed(() => items.value.filter(item => !item.checked))
const handled = computed(() => items.value.filter(item => item.checked))
const nextTask = computed(() => pending.value[0] || null)
const preview = computed(() => {
  const resume = props.resumeVideoId
  if (!resume) return pending.value.slice(1, 4)
  return pending.value.filter(item => item.videoId !== resume ||
    item.courseId !== props.resumeCourseId || item.sectionId !== props.resumeSectionId).slice(0, 3)
})
const urgent = computed(() => (plan.value?.deadlines || []).filter(item => !item.completed && ['soon', 'overdue'].includes(item.urgency)))

async function run(action) {
  if (busy.value) return
  busy.value = true
  try {
    const result = await action()
    if (alive) { plan.value = result; error.value = '' }
  } catch (failure) {
    if (alive) error.value = failure.message
    if (failure.status === 409) {
      const result = await getLearningPath().catch(() => null)
      if (alive && result) plan.value = result
    }
  } finally { if (alive) busy.value = false }
}
const reload = () => run(getLearningPath)
function wake() { if (document.visibilityState === 'visible') reload() }
function toggle(item, checked) { run(() => checkLearningTask(item.taskKey, checked, plan.value.revision)) }
function expand() {
  router.replace({ query: { ...route.query, tasks: expanded.value ? undefined : 'all' } })
}
onMounted(() => {
  reload()
  timer = setInterval(wake, props.target ? 15000 : 60000)
  document.addEventListener('visibilitychange', wake)
})
watch(() => props.target, reload)
onBeforeUnmount(() => { alive = false; clearInterval(timer); document.removeEventListener('visibilitychange', wake) })
defineExpose({ reload })
</script>

<template>
  <template v-if="!target">
    <div class="today-hero">
      <slot :next-task="nextTask" :starting="starting" :open-quiz="openQuiz" :loading-plan="busy && !plan" />
      <section class="panel today-progress">
        <h2>今日进度</h2>
        <template v-if="plan?.today">
          <p class="minutes"><strong>{{ (plan.today.effectiveMs / 60000).toFixed(1) }}</strong> 分钟有效学习</p>
          <p>{{ pending.length }} 项待办 · {{ handled.length }} 项已处理</p>
          <small>已安排 {{ plan.today.scheduledMinutes }} 分钟 · 预算 {{ plan.budgetMinutes }} 分钟</small>
        </template>
        <p v-else>{{ busy ? '正在读取…' : '暂无法读取今日进度' }}</p>
      </section>
    </div>
    <details v-if="urgent.length" class="panel reminders">
      <summary>{{ urgent.length }} 项教师任务即将截止或已逾期</summary>
      <DeadlineReminders :plan="{ ...plan, deadlines: urgent }" />
    </details>
    <section class="panel today-schedule" aria-label="今日待办" :aria-busy="busy">
      <header>
        <h2>今日待办</h2>
        <div class="actions">
          <button v-if="items.length" type="button" class="secondary-button" aria-controls="today-tasks" :aria-expanded="expanded" @click="expand">
            {{ expanded ? '收起完整待办' : '查看全部 ' + items.length + ' 项' }}
          </button>
          <router-link class="secondary-button" to="/student/learning">查看阶段排期</router-link>
        </div>
      </header>
      <p v-if="error || quizError" role="alert">{{ error || quizError }} <button class="secondary-button" v-if="error" @click="reload">重试</button></p>
      <div id="today-tasks">
        <p v-if="!plan && busy" role="status">正在读取今日安排…</p>
        <template v-if="plan">
          <p v-if="!pending.length">今天暂无待处理的安排。</p>
          <p v-else-if="!expanded && !preview.length">当前待办已在上方的继续学习卡片中显示。</p>
          <LearningTaskList :items="expanded ? pending : preview" :cards="!expanded" :compact="!expanded"
            :busy="busy || starting" :from="route.fullPath" @toggle="toggle" @quiz="openQuiz" />
          <details v-if="expanded && handled.length" open>
            <summary>已处理 {{ handled.length }} 项</summary>
            <LearningTaskList :items="handled" :busy="busy || starting" :from="route.fullPath" @toggle="toggle" />
          </details>
        </template>
      </div>
    </section>
  </template>
  <details v-else-if="items.length || error" class="panel today-schedule">
    <summary>当前视频的今日安排<template v-if="items.length"> · {{ items[0].plannedMinutes.toFixed(1) }} 分钟</template></summary>
    <p v-if="error" role="alert">{{ error }} <button class="secondary-button" @click="reload">重试</button></p>
    <LearningTaskList :items="items" :busy="busy" playback @toggle="toggle" />
  </details>
</template>

<style scoped>
.today-hero { display: grid; grid-template-columns: minmax(0, 2fr) minmax(230px, 1fr); gap: 16px; }
.today-progress, .today-schedule, .reminders { padding: 20px; min-width: 0; }
.today-schedule, .reminders { margin: 16px 0; }
header, .actions { display: flex; align-items: center; gap: 12px; flex-wrap: wrap; }
header { justify-content: space-between; margin-bottom: 12px; }
h2 { font-size: 1.1rem; margin: 0; }
.today-progress strong { font-size: 1.85rem; line-height: 1; color: var(--ink); }
p, small { font-size: .86rem; color: var(--muted); }
.minutes { margin-bottom: 6px; }
summary { cursor: pointer; }
@media (max-width: 720px) { .today-hero { grid-template-columns: 1fr; } }
</style>
