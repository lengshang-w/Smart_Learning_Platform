<script setup>
defineProps({
  points: { type: Array, required: true },
  weakLabel: { type: String, default: '建议复习' },
})
const isWeak = point => ['weak', 'failed'].includes(point.status) || point.weak === true
</script>

<template>
  <ul class="point-grid">
    <li v-for="point in points" :key="(point.courseId || '') + ':' + point.pointId" class="point-card">
      <strong>{{ point.name }}</strong>
      <p :class="{ weak: isWeak(point) }"><b>{{ point.percentage }}%</b> · {{ isWeak(point) ? weakLabel : '达到参考线' }}</p>
      <details v-if="point.evidence?.length">
        <summary class="control-disclosure">查看逐题依据</summary>
        <ul>
          <li v-for="(item, index) in point.evidence" :key="(item.attemptId || item.resultId || '') + ':' + (item.questionId || index)">
            {{ item.questionTitle || '关联得分记录' }} · {{ item.score }} / {{ item.maxScore }}
          </li>
        </ul>
      </details>
    </li>
  </ul>
</template>

<style scoped>
.point-grid { display: grid; grid-template-columns: repeat(3, minmax(0, 1fr)); align-items: start; gap: 10px; padding: 0; margin: 10px 0 0; list-style: none; }
.point-card { padding: 11px 12px; min-width: 0; border: 1px solid var(--line); border-radius: 8px; background: var(--surface); overflow-wrap: anywhere; }
.point-card > strong { display: block; font-size: .9rem; }
p, details { font-size: .83rem; color: var(--muted); }
p { margin: 5px 0; }
.weak { color: #994a22; }
summary { cursor: pointer; color: var(--brand); }

details ul { margin: 5px 0 0; padding-left: 1rem; }
details li + li { margin-top: 5px; }
@media (max-width: 950px) { .point-grid { grid-template-columns: repeat(2, minmax(0, 1fr)); } }
@media (max-width: 560px) { .point-grid { grid-template-columns: 1fr; } }
</style>
