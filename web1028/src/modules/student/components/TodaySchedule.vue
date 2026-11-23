<script setup>
import { computed, onMounted, onBeforeUnmount, ref, watch } from 'vue'
import { getLearningPath, checkLearningTask } from '../learning-plan/api.js'
import { playbackLocation } from '../playback/api.js'
import TaskExecution from './TaskExecution.vue'
import DeadlineReminders from './DeadlineReminders.vue'

const props = defineProps({ target: { type: Object, default: null } })
const plan = ref(null), error = ref(''), busy = ref(false)
let alive = true, timer
const items = computed(() => (plan.value?.tasks || []).filter(t => {
  if (t.scheduleDay !== plan.value.dayKey && t.checkedDay !== plan.value.dayKey) return false
  if (props.target) return t.videoId === props.target.videoId && t.courseId === props.target.courseId && t.sectionId === props.target.sectionId && props.target.source === 'course'
  return true
}))
async function run(action) {
  if (busy.value) return
  busy.value = true
  try { const result = await action(); if (alive) { plan.value = result; error.value = '' } }
  catch (e) {
    if (alive) error.value = e.message
    if (e.status === 409) { try { const result = await getLearningPath(); if (alive) plan.value = result } catch {} }
  } finally { if (alive) busy.value = false }
}
const reload = () => run(getLearningPath)
function wake() { if (document.visibilityState === 'visible') reload() }
function toggle(item, event) {
  const checked = event.target.checked
  event.target.checked = item.checked
  run(() => checkLearningTask(item.taskKey, checked, plan.value.revision))
}
const location = item => item.videoId ? playbackLocation({ ...item, source: 'course' }) : { path: '/student/course-content', query: { courseId: item.courseId } }
onMounted(() => { reload(); timer = setInterval(wake, props.target ? 15000 : 60000); document.addEventListener('visibilitychange', wake) })
watch(() => props.target, reload)
onBeforeUnmount(() => { alive = false; clearInterval(timer); document.removeEventListener('visibilitychange', wake) })
defineExpose({ reload })
</script>
<template>
  <section v-if="!target || items.length || error" class="panel today-schedule" aria-label="今日安排" :aria-busy="busy">
    <header><div><p class="eyebrow">TODAY'S PLAN</p><h2>{{ target ? '当前视频的今日安排' : '今日安排' }}</h2></div><router-link to="/student/learning">查看完整学习路径 →</router-link></header>
    <p v-if="error" role="alert">安排读取或保存失败：{{ error }} <button @click="reload" :disabled="busy">重试</button></p>
    <template v-if="plan">
      <DeadlineReminders v-if="!target" :plan="plan" />
      <p v-if="!target" class="today-summary">{{ plan.dayKey }} · 每日排期预算 {{ plan.budgetMinutes }} 分钟（{{plan.budgetSource}}） · 今日有效学习 <strong>{{ (plan.today.effectiveMs / 60000).toFixed(1) }} 分钟</strong> · 还差 {{ (plan.today.remainingMs / 60000).toFixed(1) }} 分钟</p>
      <p v-if="!target">安排 {{ plan.today.scheduledMinutes }} 分钟 · {{ plan.today.pendingCount }} 项待处理 · {{ plan.today.checkedCount }} 项已勾选。勾选不会增加学习时长，也不代表掌握。</p>
      <p v-if="!items.length">今天暂无安排，可先加入课程，或查看完整学习路径。</p>
      <article v-for="item in items" :key="item.taskKey" :class="{ checked: item.checked }">
        <label v-if="!item.quizId && !item.confirmedCompletion"><input type="checkbox" :checked="item.checked" :disabled="busy" @change="toggle(item, $event)"><strong>{{ item.title }}</strong></label>
        <strong v-else>{{ item.title }}<template v-if="item.quizId"> · 测验</template></strong>
        <p>{{ item.courseTitle }} · 安排 {{ Number(item.plannedMinutes.toFixed(1)) }} 分钟 <template v-if="item.checked">· {{ item.confirmedCompletion ? (item.quizId ? '已提交' : '已完成') : '已勾选' }}</template></p>
        <p v-if="item.deadlineAt">截止 {{ item.deadlineAt.slice(0, 16).replace('T', ' ') }}</p>
        <TaskExecution :item="item" />
        <router-link v-if="!target && item.quizId && !item.checked" to="/student/learning">前往学习路径作答 →</router-link>
        <router-link v-else-if="!target && !item.checked" :to="location(item)">{{ item.videoId ? (item.execution.positionMs > 0 ? '继续学习 →' : '开始学习 →') : '查看复习资料 →' }}</router-link>
      </article>
      <p class="note">有效时长取已保存的视频与测验活动区间的并集，约每15秒同步。视频位置跨课程共享，任务时长按课程、小节和视频分别统计。</p>
    </template>
    <p v-else-if="busy" role="status">正在读取今日安排…</p>
  </section>
</template>
<style scoped>
.today-schedule{padding:24px;margin:24px 0;min-width:0}.today-schedule header{display:flex;justify-content:space-between;align-items:center;gap:16px;flex-wrap:wrap}.today-schedule h2{margin:8px 0;font-size:20px}.today-schedule p{font-size:13px;color:var(--muted);line-height:1.8}.today-schedule article{border-top:1px solid var(--line);padding:18px 0;overflow-wrap:anywhere}.today-schedule label{display:flex;gap:12px;align-items:center;cursor:pointer}.today-schedule input{width:18px;height:18px;flex-shrink:0;accent-color:var(--brand)}.checked strong{color:var(--muted);text-decoration:line-through}.today-schedule a{font-size:13px}.today-summary strong{color:var(--ink)}.today-schedule .note{font-size:12px}.today-schedule :focus-visible{outline:2px solid var(--brand);outline-offset:3px}
</style>
