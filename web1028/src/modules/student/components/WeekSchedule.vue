<script setup>
defineProps({
  schedule: { type: Object, required: true },
  today: { type: String, required: true },
})
const label = day => day.slice(5).replace('-', ' 月 ') + ' 日'
const minutes = items => Math.round(items.reduce((total, item) => total + item.plannedMinutes, 0) * 10) / 10
const deadline = value => value?.slice(5, 16).replace('T', ' ')
const timecode = ms => {
  const seconds = Math.floor(ms / 1000)
  return Math.floor(seconds / 60) + ':' + String(seconds % 60).padStart(2, '0')
}
</script>

<template>
  <section class="panel week-schedule" aria-labelledby="week-schedule-heading">
    <h2 id="week-schedule-heading">阶段排期</h2>
    <p>每门课按目录推进。可排视频每连续让位 5 次，优先权加 1，分到时长后重新计数。同级目标优先考虑较早的截止日期。48 小时内截止或已逾期的教师任务、已解锁的测验仍优先。测验预计每题 2 分钟。</p>
    <details v-for="day in schedule.days" :key="day.dayKey" :open="day.dayKey === today">
      <summary>{{ label(day.dayKey) }}{{ day.dayKey === today ? '（今天）' : '' }} · {{ day.items.length }} 项 · {{ minutes(day.items) }} / {{ day.budgetMinutes }} 分钟</summary>
      <ul v-if="day.items.length">
        <li v-for="item in day.items" :key="item.taskKey">
          <strong>{{ item.title }}</strong><span v-if="item.goalRefs?.length">目标来源：{{item.goalRefs.map(g=>(g.source==='teacher'?'教师：':'自主：')+g.title).join('；')}}</span>
          <span>
            {{ item.sectionTitle || item.courseTitle }} · {{ Number(item.plannedMinutes.toFixed(1)) }} 分钟
            <template v-if="item.videoId"> · 视频 {{ timecode(item.plannedStartMs) }}–{{ timecode(item.plannedEndMs) }}</template>
            <template v-if="item.competitionBonus"> · 已连续让位 {{ item.competitionLosses }} 次，优先权 +{{ item.competitionBonus }}</template>
            <template v-if="item.quizId"> · 测验</template><template v-if="item.weeklyGoal"> · 阶段目标</template>
            <template v-if="item.previewOnly"> · 完成前序内容后开放</template>
          </span>
          <span :class="{ late: item.overdue }">{{ item.overdue ? '已逾期 · ' : '' }}截止 {{ deadline(item.deadlineAt) }}</span>
        </li>
      </ul>
      <p v-else>这一天暂无安排。</p>
    </details>
    <details v-if="schedule.unscheduled.length" class="overflow">
      <summary>规划期内未排入 {{ schedule.unscheduled.length }} 项</summary>
      <ul>
        <li v-for="(item, index) in schedule.unscheduled" :key="index">
          <strong>{{ item.courseTitle }} · {{ item.title }}</strong>
          <span>{{ item.weeklyGoal ? '阶段目标 · ' : '' }}<template v-if="item.remainingMinutes">尚需约 {{ item.remainingMinutes }} 分钟 · </template>截止 {{ deadline(item.deadlineAt) }}</span>
          <span v-if="item.reason">{{ item.reason }}</span>
        </li>
      </ul>
    </details>
  </section>
</template>

<style scoped>
.week-schedule { padding: 24px; margin: 20px 0; }
h2 { margin: 0; font-size: 19px; }
p, li span { font-size: 13px; color: var(--muted); }
details { padding: 10px 0; border-top: 1px solid var(--line); }
summary { cursor: pointer; font-weight: 600; }
ul { padding-left: 20px; margin-bottom: 0; overflow-wrap: anywhere; }
li { margin: 8px 0; font-size: 14px; }
li span { display: block; }
.overflow summary { color: #925313; }
.late { color: #a33; }
</style>
