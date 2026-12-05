<script setup>
import { computed } from 'vue'
import { useRoute, useRouter } from 'vue-router'
import { formatTime } from '../playback/controller.js'

const props = defineProps({ schedule: { type: Object, required: true }, today: { type: String, required: true }, pendingCount: { type: Number, default: 0 } })
const route = useRoute(), router = useRouter()
const days = computed(() => props.schedule.days || [])
const selectedIndex = computed(() => Math.max(0, days.value.findIndex(day => day.dayKey === route.query.date)))
const selected = computed(() => days.value[selectedIndex.value])
const pageStart = computed(() => Math.floor(selectedIndex.value / 7) * 7)
const visibleDays = computed(() => days.value.slice(pageStart.value, pageStart.value + 7))
const minutes = items => Math.round(items.reduce((total, item) => total + item.plannedMinutes, 0) * 10) / 10
const dateLabel = key => key === props.today ? '今天' : key.slice(5).replace('-', ' 月 ') + ' 日'
const waiting = computed(() => selected.value?.items.filter(item => item.previewOnly) || [])
const showToday = computed(() => selected.value?.dayKey === props.today)
function select(key) {
  router.push({ query: { ...route.query, date: key === props.today ? undefined : key } })
}
</script>

<template>
  <section class="panel week-schedule" aria-labelledby="week-schedule-heading">
    <header>
      <div><h2 id="week-schedule-heading">阶段排期</h2><p>今天是可执行待办，未来日期是预计安排。</p></div>
      <div v-if="days.length > 7" class="page-buttons">
        <button class="secondary-button" :disabled="pageStart === 0" @click="select(days[pageStart - 7].dayKey)">上一组日期</button>
        <button class="secondary-button" :disabled="pageStart + 7 >= days.length" @click="select(days[pageStart + 7].dayKey)">下一组日期</button>
      </div>
    </header>
    <nav v-if="visibleDays.length" class="date-strip" aria-label="排期日期">
      <button v-for="day in visibleDays" :key="day.dayKey" class="date control-choice" :aria-pressed="day.dayKey === selected?.dayKey" @click="select(day.dayKey)">
        <strong>{{ dateLabel(day.dayKey) }}</strong>
        <small v-if="day.dayKey === today">可做 {{ pendingCount }} 项</small>
        <small v-else>{{ day.items.length ? '预排 ' + day.items.length + ' 项' : '暂无安排' }}</small>
      </button>
    </nav>
    <template v-if="selected">
      <template v-if="showToday">
        <slot name="today" />
        <details v-if="waiting.length" class="schedule-details">
          <summary>等待前序内容 {{ waiting.length }} 项</summary>
          <ul class="forecast">
            <li v-for="item in waiting" :key="item.taskKey">
              <strong>{{ item.title }}</strong>
              <span>{{ item.courseTitle }} · 预计 {{ Number(item.plannedMinutes.toFixed(1)) }} 分钟 · 完成前序内容后开放</span>
            </li>
          </ul>
        </details>
      </template>
      <template v-else>
        <h3>{{ dateLabel(selected.dayKey) }}预计安排</h3>
        <p>预计 {{ minutes(selected.items) }} 分钟 · 当日预算 {{ selected.budgetMinutes }} 分钟。计划随学习进度更新。</p>
        <p v-if="!selected.items.length">这一天暂无安排。</p>
        <ul v-else class="forecast">
          <li v-for="item in selected.items" :key="item.taskKey">
            <strong>{{ item.title }}</strong>
            <span>{{ item.courseTitle }} · 预计 {{ Number(item.plannedMinutes.toFixed(1)) }} 分钟
              <template v-if="item.videoId && Number.isFinite(item.plannedStartMs) && Number.isFinite(item.plannedEndMs)"> · {{ formatTime(item.plannedStartMs) }}–{{ formatTime(item.plannedEndMs) }}</template>
              <template v-if="item.goalRefs?.length"> · {{ item.goalRefs.map(goal => goal.title).join('、') }}</template>
              <template v-if="item.goalDueDate"> · 目标截止 {{ item.goalDueDate }}</template>
            </span>
          </li>
        </ul>
      </template>
    </template>
    <slot v-else name="today" />
    <details v-if="schedule.unscheduled?.length" class="schedule-details">
      <summary>规划期内未排入 {{ schedule.unscheduled.length }} 项</summary>
      <ul class="forecast">
        <li v-for="(item, index) in schedule.unscheduled" :key="index">
          <strong>{{ item.title }}</strong>
          <span>{{ item.courseTitle }} · 尚需约 {{ item.remainingMinutes }} 分钟<template v-if="item.reason"> · {{ item.reason }}</template></span>
        </li>
      </ul>
    </details>
  </section>
</template>

<style scoped>
.week-schedule { padding: 20px; margin-bottom: 16px; min-width: 0; }
header, .page-buttons { display: flex; justify-content: space-between; gap: 8px; align-items: flex-start; flex-wrap: wrap; }
h2 { margin: 0; font-size: 1.25rem; }
h3 { margin: 16px 0 7px; font-size: 1rem; }
p, .forecast span { font-size: .83rem; color: var(--muted); }
.date-strip { display: grid; grid-template-columns: repeat(7, minmax(84px, 1fr)); gap: 7px; overflow-x: auto; padding: 3px 3px 10px; margin-top: 10px; }
.date { flex-direction: column; align-items: flex-start; text-align: left; }
.date small { display: block; margin-top: 4px; color: var(--muted); }
.forecast { list-style: none; padding: 0; }
.forecast li { display: grid; gap: 4px; border-top: 1px solid var(--line); padding: 10px 0; overflow-wrap: anywhere; }
.schedule-details { margin-top: 12px; padding-top: 9px; border-top: 1px solid var(--line); }
summary { cursor: pointer; }
</style>
