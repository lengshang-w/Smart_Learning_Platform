<script setup>
import { computed, nextTick, ref, watch } from 'vue'
import { courseLocation } from '../learning/navigation.js'
import GoalAdjustment from './GoalAdjustment.vue'
import AppIcon from '../../../components/AppIcon.vue'

const props = defineProps({
  plan: { type: Object, required: true },
  busy: Boolean,
})
const emit = defineEmits(['change-goal', 'save-stage', 'plan-updated'])
const goals = computed(() => props.plan.weeklyGoals)
const options = computed(() => props.plan.weeklyGoalOptions || [])
const days = computed(() => props.plan.weekSchedule?.days || [])
const planEnd = computed(() => days.value.at(-1)?.dayKey || goals.value?.planEnd || '')
const courses = computed(() => {
  const included = new Map()
  function include(item) {
    if (!item.courseId) return
    if (!included.has(item.courseId)) included.set(item.courseId, {
      courseId: item.courseId,
      courseTitle: item.courseTitle || item.courseId,
      goals: [],
    })
    return included.get(item.courseId)
  }
  for (const goal of goals.value?.items || []) include(goal)?.goals.push(goal)
  for (const day of days.value) for (const item of day.items || []) include(item)
  for (const item of props.plan.tasks || []) include(item)
  for (const item of props.plan.weekSchedule?.unscheduled || []) include(item)
  return [...included.values()]
})

const selection = ref(''), chapterIds = ref([]), dueDate = ref(''), goalId = ref(crypto.randomUUID())
const pending = ref(false), showForm = ref(false), coursePicker = ref(null), addButton = ref(null)
const course = computed(() => options.value.find(item => item.courseId === selection.value))
watch(selection, () => { chapterIds.value = (course.value?.chapters || []).map(chapter => chapter.chapterId) })
watch(goals, () => {
  if (pending.value && goals.value?.items.some(goal => goal.goalId === goalId.value && goal.revision === 1)) closeForm()
})
function reset() {
  selection.value = ''
  chapterIds.value = []
  dueDate.value = ''
  goalId.value = crypto.randomUUID()
  pending.value = false
}
async function openForm() {
  adjustment.value = null
  showForm.value = true
  await nextTick()
  coursePicker.value?.focus()
}
async function closeForm() {
  showForm.value = false
  reset()
  await nextTick()
  addButton.value?.focus({ preventScroll: true })
}
function save() {
  pending.value = true
  emit('save-stage', goalId.value, { courseId: selection.value, chapterIds: chapterIds.value, dueDate: dueDate.value, revision: 1, selected: true })
}
const adjustment = ref(null), adjustmentPanel = ref(null), cancelAdjustment = ref(false), communication = ref(''), copyStatus = ref('')
async function edit(goal, cancel = false) {
  showForm.value = false
  reset()
  adjustment.value = goal
  cancelAdjustment.value = cancel
  await nextTick()
  adjustmentPanel.value?.focus()
}
function adjusted(plan) {
  adjustment.value = null
  emit('plan-updated', plan)
}
async function explain(goal) {
  communication.value = '教师阶段目标：' + (goal.title || goal.courseTitle) + '；课程：' + goal.courseTitle + '；截止：' + goal.dueDate +
    '。剩余视频' + goal.remainingVideos + '项、测验' + goal.remainingQuizzes + '项，预计还需' + goal.remainingMinutes +
    '分钟；截止前时间缺口' + goal.shortfallMinutes + '分钟，预计完成日期' + (goal.estimatedFinishDate || '暂无法确定') +
    '。' + goal.unavailableItems.map(item => item.title + '：' + item.reason).join('；') + '。希望协商截止日期或目标范围。'
  try {
    await navigator.clipboard.writeText(communication.value)
    copyStatus.value = '已复制说明，请自行发送给教师。'
  } catch { copyStatus.value = '未能自动复制，请从下方文本框手动复制。' }
}
const statuses = { completed: '已完成', blocked: '内容暂不可用', overdue: '已逾期', at_risk: '有延期风险', on_track: '按计划推进' }
</script>

<template>
  <section class="panel weekly-goals" aria-label="阶段学习目标">
    <header class="goals-heading">
      <div>
        <h2>路径课程与阶段目标</h2>
        <p v-if="planEnd">当前排期至 <strong>{{ planEnd }}</strong></p>
      </div>
      <button v-if="goals && !showForm" ref="addButton" type="button" class="primary-button" :disabled="busy" @click="openForm">新建阶段目标</button>
    </header>
    <p v-if="!courses.length">当前路径暂无课程安排。</p>

    <form v-if="showForm" class="goal-form" @submit.prevent="save">
      <h3>新建阶段目标</h3>
      <p class="goal-help">选择课程章节和截止日期。教师目标会合入同一份排期，重叠内容只安排一次。</p>
      <div class="goal-picker">
        <label for="stage-course">选择课程</label>
        <select id="stage-course" ref="coursePicker" v-model="selection" :disabled="busy" required>
          <option value="">请选择已加入的课程</option>
          <option v-for="item in options" :key="item.courseId" :value="item.courseId">{{ item.courseTitle }}</option>
        </select>
      </div>
      <p v-if="!options.length">暂无可设置目标的课程。</p>
      <fieldset v-if="course" :disabled="busy">
        <legend>目标章节</legend>
        <button class="secondary-button" type="button" @click="chapterIds = course.chapters.map(chapter => chapter.chapterId)">选择整门课</button>
        <label v-for="chapter in course.chapters" :key="chapter.chapterId" class="chapter-option">
          <input type="checkbox" v-model="chapterIds" :value="chapter.chapterId">{{ chapter.title }}
        </label>
      </fieldset>
      <div class="goal-actions">
        <label>截止日期 <input type="date" v-model="dueDate" :min="plan.dayKey" :disabled="busy" required></label>
        <button class="secondary-button" type="button" :disabled="busy" @click="dueDate = goals.weekEnd">本周日截止</button>
      </div>
      <p class="goal-help">截止时间为所选日期 23:59，支持未来 365 天内的目标。</p>
      <div class="goal-actions">
        <button type="submit" class="primary-button" :disabled="busy || !chapterIds.length">添加阶段目标</button>
        <button type="button" class="secondary-button" :disabled="busy" @click="closeForm">取消</button>
      </div>
    </form>

    <div v-if="adjustment" ref="adjustmentPanel" tabindex="-1">
      <GoalAdjustment :key="adjustment.goalId + ':' + cancelAdjustment" :goal="goals?.items.find(item => item.goalId === adjustment.goalId) || adjustment"
        :options="options" :today="plan.dayKey" :cancel="cancelAdjustment" @saved="adjusted" @close="adjustment = null" />
    </div>
    <div v-if="communication" class="communication">
      <p role="status">{{ copyStatus }}</p>
      <textarea aria-label="教师沟通说明" readonly :value="communication" rows="4" />
    </div>

    <div class="course-grid">
      <article v-for="item in courses" :key="item.courseId" class="course-card">
        <h3><router-link class="text-link" :to="courseLocation(item.courseId)">{{ item.courseTitle }}</router-link></h3>
        <p v-if="!item.goals.length">常规排期 · 暂无单独的阶段目标截止日期</p>
        <ul v-else class="goal-list">
          <li v-for="goal in item.goals" :key="goal.goalId || goal.courseId">
            <div class="goal-heading">
              <div>
                <p v-if="goal.title" class="goal-name">{{ goal.title }}</p>
                <p class="goal-deadline"><AppIcon name="calendar" :size="17" /><span>截止</span><time :datetime="goal.dueDate">{{ goal.dueDate }}</time></p>
              </div>
              <span class="goal-status" :data-status="goal.status">{{ statuses[goal.status] || '进行中' }}</span>
            </div>
            <p class="goal-scope">{{ goal.source === 'teacher' ? '教师布置' : '自主目标' }} · {{ goal.chapterIds ? goal.chapterIds.length + ' 章' : '整门课' }}</p>
            <dl class="goal-metrics">
              <div>
                <dt>视频</dt><dd><strong>{{ goal.completedVideos }}</strong> / {{ goal.videoCount }}</dd>
                <progress v-if="goal.videoCount > 0" :value="goal.completedVideos" :max="goal.videoCount" aria-label="视频完成进度" />
              </div>
              <div>
                <dt>测验</dt><dd><strong>{{ goal.completedQuizzes }}</strong> / {{ goal.quizCount }}</dd>
                <progress v-if="goal.quizCount > 0" :value="goal.completedQuizzes" :max="goal.quizCount" aria-label="测验完成进度" />
              </div>
            </dl>
            <dl v-if="goal.status !== 'completed'" class="goal-forecast">
              <div><dt>剩余</dt><dd>约 {{ goal.remainingMinutes }} 分钟</dd></div>
              <div><dt>每日需学</dt><dd>{{ goal.requiredDailyMinutes === null ? '期限已过' : '约 ' + goal.requiredDailyMinutes + ' 分钟' }}</dd></div>
              <div><dt>预计完成</dt><dd>{{ goal.estimatedFinishDate || '暂无法确定' }}</dd></div>
            </dl>
            <p v-if="goal.shortfallMinutes" class="goal-warning">截止前预计缺少 {{ goal.shortfallMinutes }} 分钟。</p>
            <p v-if="goal.contentChanged">目标内课程内容已变化，进度和排期已按当前目录重新计算。</p>
            <p v-for="(blocked, index) in goal.unavailableItems" :key="index">{{ blocked.title }} · {{ blocked.reason }}</p>
            <p v-if="goal.recoveryForecastEnd">完成日期来自额外预测，原截止日期 {{ goal.dueDate }}。</p>
            <div class="goal-actions">
              <button v-if="goal.source === 'teacher' && goal.status !== 'completed'" class="secondary-button" type="button" :disabled="busy" @click="explain(goal)">复制延期沟通说明</button>
              <button v-if="goal.goalId && goal.source === 'student'" class="secondary-button" type="button" :disabled="busy" @click="edit(goal)">调整目标</button>
              <button v-if="goal.source === 'student'" class="secondary-button danger-button" type="button" :disabled="busy" @click="goal.goalId ? edit(goal, true) : emit('change-goal', goal.courseId, false)">{{ goal.status === 'completed' ? '归档' : '取消目标' }}</button>
            </div>
          </li>
        </ul>
      </article>
    </div>
  </section>
</template>

<style scoped>
.weekly-goals { padding: 18px 20px; margin: 0 0 16px; min-width: 0; }
.goals-heading, .goal-actions { display: flex; align-items: center; justify-content: space-between; flex-wrap: wrap; gap: 8px 12px; }
.goal-actions { justify-content: flex-start; }
h2 { margin: 0; font-size: 19px; }
h3 { margin: 0 0 6px; font-size: 1rem; }
p { margin: 5px 0; font-size: .84rem; color: var(--muted); }
.course-grid { display: grid; grid-template-columns: repeat(auto-fit, minmax(min(100%, 285px), 1fr)); align-items: start; gap: 10px; }
.course-card, .goal-form { border: 1px solid var(--line); border-radius: 8px; padding: 12px; margin-top: 8px; overflow-wrap: anywhere; }
.goal-list { padding: 0; margin: 0; list-style: none; }
.goal-list li { padding: 8px 0 0; margin-top: 8px; border-top: 1px solid var(--line); }
.goal-heading { display: flex; align-items: flex-start; justify-content: space-between; gap: 8px; flex-wrap: wrap; }
.goal-name { color: var(--ink); font-weight: 650; }
.goal-deadline { display: flex; align-items: center; gap: 6px; margin: 0; }
.goal-deadline svg { color: var(--control-accent); }
.goal-deadline time { color: var(--ink); font-size: 1.13rem; font-weight: 750; font-variant-numeric: tabular-nums; }
.goal-status { padding: 4px 8px; border-radius: 999px; background: #eef1f6; color: #48566c; font-size: .78rem; font-weight: 650; }
.goal-status:is([data-status='on_track'], [data-status='completed']) { background: #e7f6ef; color: #226749; }
.goal-status:is([data-status='at_risk'], [data-status='overdue'], [data-status='blocked']), .goal-warning { color: #93451d; }
.goal-status:is([data-status='at_risk'], [data-status='overdue'], [data-status='blocked']) { background: #fff1e3; }
.goal-warning { font-weight: 650; }
.goal-metrics, .goal-forecast { display: grid; gap: 8px; margin: 10px 0; }
.goal-metrics { grid-template-columns: repeat(2, minmax(0, 1fr)); }
.goal-forecast { grid-template-columns: repeat(3, minmax(0, 1fr)); }
.goal-metrics > div, .goal-forecast > div { padding: 7px 8px; background: #f6f7fb; border-radius: 7px; }
dt { color: var(--muted); font-size: .78rem; }
dd { margin: 3px 0 0; color: var(--ink); font-size: .88rem; font-weight: 650; font-variant-numeric: tabular-nums; }
dd strong { color: var(--control-accent); font-size: 1.1rem; }
progress { display: block; width: 100%; height: 5px; margin-top: 6px; accent-color: var(--control-accent); }
@media (max-width: 410px) { .goal-forecast { grid-template-columns: repeat(2, minmax(0, 1fr)); } }
.goal-picker { display: grid; grid-template-columns: max-content minmax(0, 1fr); align-items: center; gap: 12px; margin: 12px 0; }
fieldset { min-width: 0; border: 1px solid var(--line); margin: 12px 0; }
.chapter-option { display: flex; align-items: center; gap: 7px; margin: 8px 0; }
.communication textarea { width: 100%; box-sizing: border-box; }
@media (max-width: 600px) { .goal-picker { grid-template-columns: 1fr; } }
</style>
