<script setup>
import { formatTime } from '../playback/controller.js'
defineProps({ item: { type: Object, required: true } })
const minutes = ms => (ms / 60000).toFixed(1)
</script>
<template>
  <div v-if="item.execution" class="task-execution">
    <template v-if="item.quizId"><p>本测验今日有效作答 {{ minutes(item.execution.effectiveMs || 0) }} 分钟。预计时长按每题2分钟安排；完成以正式提交为准，达到时长不会自动完成。</p></template>
    <template v-else-if="item.execution.trackingAvailable">
      <p v-if="item.scheduleDay === item.execution.dayKey">今日建议范围 {{ formatTime(item.plannedStartMs) }}—{{ formatTime(item.plannedEndMs) }} <span>（按 1 倍速估算，不限制播放）</span></p>
      <p>视频续播位置 {{ formatTime(item.execution.positionMs) }} · 本小节此视频今日有效观看 <strong>{{ minutes(item.execution.effectiveMs) }} 分钟</strong></p>
      <template v-if="!item.checked && item.execution.remainingMs != null">
        <progress :value="Math.min(item.execution.effectiveMs, item.plannedMinutes * 60000)" :max="item.plannedMinutes * 60000" :aria-label="item.title + '有效学习时长进度'"></progress>
        <p v-if="item.execution.budgetReached" class="reached" role="status">已达到安排时长，可自行勾选已处理；课程完成仍需在播放器中单独确认。</p>
        <p v-else>距离安排时长还差 {{ minutes(item.execution.remainingMs) }} 分钟。拖动进度条不会增加有效时长。</p>
      </template>
      <p v-if="item.courseCompleted">本课程小节的视频已标记完成。</p>
      <p v-if="item.execution.positionMs >= item.durationMs">续播位置已到视频末尾；需要复习时可在播放器点击“回到视频开头”。</p>
    </template>
    <p v-else>资料复习暂不自动计时，请学习后手动勾选。</p>
  </div>
</template>
<style scoped>
.task-execution p{font-size:13px;line-height:1.8;color:var(--muted);margin:8px 0}.task-execution progress{width:100%;height:8px;accent-color:var(--brand)}.task-execution .reached{color:#27634d}.task-execution span{font-size:12px}
</style>
