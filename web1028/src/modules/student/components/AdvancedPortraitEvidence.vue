<script setup>
import { computed, ref, watch } from 'vue'
import { teachingRequest } from '../../teaching/api.js'
import StudentHelpDialog from './StudentHelpDialog.vue'

const props = defineProps({ knowledge: Object, inquiry: Object, compact: Boolean, readOnly: Boolean })
const opened = ref(false), filter = ref('all'), courseId = ref(''), courses = ref([])
const names = computed(() => new Map(courses.value.map(course => [course.courseId, course.name])))
const listed = computed(() => (props.knowledge?.points || []).filter(point =>
  (!courseId.value || point.courseId === courseId.value) &&
  (filter.value === 'all' || point.ready === (filter.value === 'ready'))))
const availableCourses = computed(() => courses.value.filter(course => props.knowledge?.points.some(point => point.courseId === course.courseId)))
watch(opened, async value => {
  if (!value || props.readOnly || courses.value.length || !props.knowledge) return
  const result = await teachingRequest('/api/student/courses').catch(() => null)
  if (result) courses.value = result.items
})
const defaultWeights = { question: .25, plan: .25, evidence: .30, reflection: .20 }
const labels = { question: '问题', plan: '方案', evidence: '证据', reflection: '反思' }
</script>
<template>
  <section class="panel advanced-evidence">
    <header class="evidence-heading">
      <h2>{{ compact ? (knowledge ? '知识点证据' : '探究评分依据') : '知识掌握与探究评分依据' }}</h2>
      <StudentHelpDialog v-if="compact && knowledge" title="知识点证据门槛">
        <p>{{ knowledge.scopeLabel }}。</p>
        <ul>
          <li>同一道题取近 90 天的最新有效结果。</li>
          <li>每个知识点需 3 道不同题目，来自至少 2 次评估。</li>
          <li>至少 3 个知识点证据充分，且覆盖率达到 60%，才计算知识掌握总分。</li>
        </ul>
      </StudentHelpDialog>
    </header>
    <p v-if="!compact">以下门槛和量规权重为课设拟定参数。</p>
    <template v-if="compact && knowledge">
      <p class="coverage"><strong>{{ knowledge.readyPointCount }} / {{ knowledge.scopeCount }}</strong> 个知识点证据充分 · 覆盖率 <strong>{{ knowledge.coverage === null ? '待确定' : (knowledge.coverage * 100).toFixed(1) + '%' }}</strong></p>
      <details v-if="knowledge.points.length" @toggle="opened = $event.target.open">
        <summary>查看全部 {{ knowledge.points.length }} 个知识点</summary>
        <div class="filters">
          <label v-if="availableCourses.length > 1">课程 <select v-model="courseId"><option value="">全部课程</option><option v-for="course in availableCourses" :key="course.courseId" :value="course.courseId">{{ course.name }}</option></select></label>
          <label>证据状态 <select v-model="filter"><option value="all">全部</option><option value="ready">证据充分</option><option value="pending">待验证</option></select></label>
        </div>
        <p v-if="!listed.length">暂无符合条件的知识点。</p>
        <details v-for="point in listed" :key="point.courseId + ':' + point.pointId">
          <summary>{{ point.name }} · {{ point.ready ? (point.mastery * 100).toFixed(1) + '分' : '待验证' }}</summary>
          <p><template v-if="names.has(point.courseId)">{{ names.get(point.courseId) }} · </template>{{ point.reason }}</p>
          <ul v-if="point.evidence.length"><li v-for="item in point.evidence" :key="item.attemptId + ':' + item.questionId">{{ item.title }} · {{ item.score }} / {{ item.maxScore }}<template v-if="item.knowledgePointCount > 1"> · 整题得分，关联 {{ item.knowledgePointCount }} 个知识点</template> · {{ item.submittedAt }}</li></ul>
        </details>
      </details>
    </template>
    <template v-else-if="knowledge">
      <h3>知识掌握</h3>
      <p>{{ knowledge.scopeLabel }}</p>
      <p>{{ knowledge.readyPointCount }} / {{ knowledge.scopeCount }} 个知识点证据充分，覆盖率 {{ knowledge.coverage === null ? '待确定' : (knowledge.coverage * 100).toFixed(1) + '%' }}。同题取近90天最新有效结果，重做只更新分数、不增加证据数。每点需3道不同题目证据，来自至少2次评估；至少3点且覆盖60%才聚合。</p>
      <p>{{ knowledge.axis.reason }}</p>
      <details v-for="point in knowledge.points" :key="point.courseId + point.pointId">
        <summary>{{ point.name }} · {{ point.ready ? (point.mastery * 100).toFixed(1) + '分' : '证据不足' }}</summary>
        <p>{{ point.reason }}</p>
        <ul><li v-for="e in point.evidence" :key="e.attemptId + e.questionId">{{ e.title }} · {{ e.score }} / {{ e.maxScore }}<template v-if="e.knowledgePointCount > 1"> · 整题得分，关联 {{ e.knowledgePointCount }} 个知识点</template> · {{ e.submittedAt }} · 作答编号 {{ e.attemptId }}</li></ul>
      </details>
    </template>
    <template v-if="inquiry">
      <h3 v-if="!compact">探究深度</h3>
      <p>按探究过程记录完整度评分。近 90 天取最近 3 个探究任务，至少需要 2 个不同任务的提交。</p>
      <div class="rubric">
        <h3>评分量规 <small>各项 0–4 级</small></h3>
        <dl>
          <div v-for="(label, key) in labels" :key="key">
            <dt>{{ label }}</dt><dd>{{ Math.round((inquiry.weights?.[key] ?? defaultWeights[key]) * 100) }}%</dd>
          </div>
        </dl>
      </div>
      <p>{{ inquiry.axis.reason }}</p>
      <details v-for="task in inquiry.tasks" :key="task.courseId + task.taskId">
        <summary>{{ task.title }} · {{ task.value }}分</summary>
        <p>记录版本 {{ task.revision }} · {{ task.submittedAt || task.confirmedAt }}</p>
        <p><span v-for="(score, key) in task.scores" :key="key">{{ labels[key] }} {{ score }}/4　</span></p>
        <ul><li v-for="ref in task.evidenceRefs" :key="ref">{{ ref }}</li></ul>
        <div v-for="(items, key) in task.responses" :key="key"><strong>{{ labels[key] }}</strong><ul><li v-for="(text, index) in items" :key="index">{{ text || '未填写' }}</li></ul></div>
      </details>
    </template>
  </section>
</template>
<style scoped>
.evidence-heading { display: flex; align-items: center; justify-content: space-between; gap: 8px; }
.evidence-heading h2 { margin: 0; }
.coverage { margin: 9px 0; }
.coverage strong { color: var(--ink); font-size: .96rem; font-variant-numeric: tabular-nums; }
.rubric { margin: 12px 0; }
.rubric h3 { margin: 0 0 6px; }
.rubric small { margin-left: 4px; color: var(--muted); font-size: .78rem; font-weight: 400; }
.rubric dl { display: grid; grid-template-columns: repeat(4, minmax(0, 1fr)); gap: 7px; margin: 0; }
.rubric dl > div { display: flex; align-items: baseline; justify-content: space-between; flex-wrap: wrap; gap: 4px 8px; padding: 8px; border: 1px solid var(--line); border-radius: 7px; }
.rubric dt { color: var(--muted); font-size: .82rem; }
.rubric dd { margin: 0; color: var(--control-accent, var(--brand)); font-weight: 700; }
@media (max-width: 560px) { .rubric dl { grid-template-columns: repeat(2, minmax(0, 1fr)); } }
.filters { display: flex; gap: 12px; flex-wrap: wrap; padding: 8px 0; }
.advanced-evidence { padding:24px; margin-top:22px; overflow-wrap:anywhere; }
h2 { font-size:18px; } h3 { font-size:15px; } p,li { font-size:13px; line-height:1.8; color:var(--muted); }
details { padding:10px 0; border-top:1px solid var(--line); } summary { cursor:pointer; }
</style>
