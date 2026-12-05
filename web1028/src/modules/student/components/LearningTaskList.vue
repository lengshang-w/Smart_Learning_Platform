<script setup>
import { ref, useId } from 'vue'
import { taskLocation } from '../learning/navigation.js'
import TaskExecution from './TaskExecution.vue'
import AppIcon from '../../../components/AppIcon.vue'

defineProps({
  items: { type: Array, required: true },
  busy: Boolean,
  cards: Boolean,
  compact: Boolean,
  playback: Boolean,
  from: { type: String, default: '/student/home' },
})
const emit = defineEmits(['toggle', 'quiz'])
const expanded = ref(new Set())
const listId = useId()
const label = item => item.quizId ? '测验' : ({ review: '复习', 'teacher-task': '教师任务' }[item.kind] || '视频')
const taskIcon = item => item.quizId ? 'list' : item.videoId ? 'video' : item.kind === 'teacher-task' ? 'calendar' : 'book'
const action = item => item.videoId ? (item.execution?.positionMs > 0 ? '继续学习' : '开始学习') : '查看所属课程'
const state = item => item.confirmedCompletion ? (item.quizId ? '已提交' : '课程视频已完成') : '已处理'
const deadline = item => item.dueAt
  ? new Intl.DateTimeFormat('zh-CN', { timeZone: 'Asia/Shanghai', month: 'numeric', day: 'numeric', hour: '2-digit', minute: '2-digit', hourCycle: 'h23' }).format(new Date(item.dueAt))
  : ''
function toggle(item, event) {
  const checked = event.target.checked
  event.target.checked = item.checked
  emit('toggle', item, checked)
}
function toggleDetails(key) {
  if (expanded.value.has(key)) expanded.value.delete(key)
  else expanded.value.add(key)
}
</script>

<template>
  <ul class="task-list" :class="{ cards }">
    <li v-for="(item, index) in items" :key="item.taskKey" class="task" :class="{ handled: item.checked }">
      <div class="task-body">
        <strong>{{ item.title }}</strong>
        <p class="task-meta"><span class="task-kind"><AppIcon :name="taskIcon(item)" :size="14" />{{ label(item) }} · {{ Number(item.plannedMinutes.toFixed(1)) }} 分钟</span><span>{{ item.courseTitle }}</span><span v-if="item.checked && (item.quizId || item.confirmedCompletion)">{{ state(item) }}</span></p>
        <p v-if="item.urgency === 'overdue' || item.urgency === 'soon'" class="deadline">{{ item.urgency === 'overdue' ? '已逾期' : '即将截止' }} · {{ deadline(item) }}</p>
      </div>
      <div class="task-actions">
        <template v-if="!playback && !item.checked">
          <button v-if="item.quizId" class="secondary-button" :disabled="busy" @click="emit('quiz', item.quizId, from)">开始作答</button>
          <router-link v-else class="secondary-button" :to="taskLocation(item, from)">{{ action(item) }}</router-link>
        </template>
        <button v-if="!compact && (item.execution || item.reason || item.dueAt || item.goalDueDate)"
          class="secondary-button" :aria-label="'任务详情：' + item.title" :aria-controls="expanded.has(item.taskKey) ? listId + '-' + index : undefined"
          :aria-expanded="expanded.has(item.taskKey)" @click="toggleDetails(item.taskKey)">
          {{ expanded.has(item.taskKey) ? '收起' : '详情' }}
        </button>
        <label v-if="!item.quizId && !item.confirmedCompletion" class="task-status">
          <input type="checkbox" :checked="item.checked" :disabled="busy" :aria-label="'标记已处理 ' + item.title" @change="toggle(item, $event)">
          <span>已处理</span>
        </label>
      </div>
      <div v-if="!compact && expanded.has(item.taskKey)" :id="listId + '-' + index" class="task-detail">
        <p v-if="item.dueAt">教师截止 {{ deadline(item) }}</p>
        <p v-else-if="item.goalDueDate">目标截止 {{ item.goalDueDate }}</p>
        <p v-if="item.reason">{{ item.reason }}</p>
        <TaskExecution :item="item" />
      </div>
    </li>
  </ul>
</template>

<style scoped>
.task-list { list-style: none; margin: 0; padding: 0; }
.task { min-width: 0; padding: 12px 0; border-top: 1px solid var(--line); display: grid; grid-template-columns: minmax(0, 1fr) auto; gap: 9px 12px; align-items: start; }
.task-body { min-width: 0; overflow-wrap: anywhere; }
strong { display: block; }
p { margin: 4px 0; font-size: .8rem; color: var(--muted); }
.task-meta { display: flex; align-items: baseline; flex-wrap: wrap; gap: 3px 8px; }
.task-kind { display: inline-flex; align-items: center; gap: 4px; color: var(--control-accent); font-weight: 600; }
.deadline { color: #994a22; }
.task-actions { display: flex; gap: 5px 9px; align-items: center; flex-wrap: wrap; }
.task-status { display: inline-flex; align-items: center; gap: 6px; min-height: var(--control-height); padding-inline: 9px 2px; margin-left: auto; border-inline-start: 1px solid var(--line); font-size: .8rem; color: var(--muted); cursor: pointer; }
.task-status:has(input:checked) { color: #226749; font-weight: 600; }
.task-detail { grid-column: 1 / -1; border-top: 1px solid var(--line); padding-top: 7px; font-size: .84rem; }
.cards { display: grid; grid-template-columns: repeat(3, minmax(0, 1fr)); gap: 10px; align-items: start; }
.cards .task { padding: 12px; border: 1px solid var(--line); border-radius: 10px; background: var(--surface); grid-template-columns: 1fr; }
@media (max-width: 1000px) { .cards { grid-template-columns: repeat(2, minmax(0, 1fr)); } }
@media (max-width: 630px) { .cards, .task { grid-template-columns: 1fr; } }
</style>
