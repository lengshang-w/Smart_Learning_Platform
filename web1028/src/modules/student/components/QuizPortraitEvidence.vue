<script setup>
import { computed } from 'vue'
import { fromStudentPage } from '../learning/navigation.js'
import QuizPointEvidenceGrid from './QuizPointEvidenceGrid.vue'
import AppIcon from '../../../components/AppIcon.vue'

const props = defineProps({ summary: { type: Object, required: true }, readOnly: Boolean, compact: Boolean, from: String })
const isWeak = point => ['weak', 'failed'].includes(point.status) || point.weak === true
const suggested = computed(() => props.summary.points.filter(isWeak).sort((a, b) => a.percentage - b.percentage).slice(0, 3))
const link = id => fromStudentPage({ path: '/student/quiz', query: { attemptId: id } }, props.from)
</script>

<template>
  <section class="panel quiz-evidence" aria-label="正式测验证据">
    <h2>{{ compact ? '测验依据' : '正式测验与薄弱点依据' }}</h2>
    <p v-if="!summary.tests.length">本窗口暂无有效正式成绩。</p>
    <template v-if="compact && suggested.length">
      <h3>建议复习</h3>
      <div class="suggestions">
        <article v-for="point in suggested" :key="point.courseId + ':' + point.pointId">
          <strong>{{ point.name }}</strong><p>关联题得分率 {{ point.percentage }}%</p>
          <router-link v-if="!readOnly" class="secondary-button" :to="{ path: '/student/learning', query: { view: 'review', courseId: point.courseId } }">查看复习建议</router-link>
        </article>
      </div>
    </template>
    <section v-if="summary.tests.length" class="test-results">
      <h3>测验成绩</h3>
      <p>近 30 天，每个测验取最近一次有效提交。</p>
      <article v-for="test in summary.tests" :key="test.attemptId" class="test-result">
        <div class="test-title"><AppIcon name="list" :size="18" /><strong>{{ test.title }}</strong></div>
        <div class="test-score">
          <strong>{{ test.score }} / {{ test.maxScore }} · {{ (test.rate * 100).toFixed(1) }}%</strong>
          <router-link v-if="!readOnly" class="secondary-button" :to="link(test.attemptId)">查看本次作答与解析</router-link>
        </div>
      </article>
    </section>
    <section v-if="summary.points.length" class="knowledge-results">
      <h3>知识点依据</h3>
      <p>汇总上述测验中关联题目的得分率。</p>
      <QuizPointEvidenceGrid :points="summary.points" weak-label="需优先复习" />
    </section>
    <p v-if="!readOnly && !compact"><router-link class="secondary-button" to="/student/learning">查看复习安排</router-link></p>
  </section>
</template>

<style scoped>
.quiz-evidence { padding: 18px 22px; margin: 12px 0; overflow-wrap: anywhere; }
h2 { margin: 0 0 8px; font-size: 1.15rem; }
h3 { font-size: 1rem; }
p { font-size: .83rem; color: var(--muted); }
.test-results, .knowledge-results { margin-top: 15px; }
.test-results h3, .knowledge-results h3 { margin: 0 0 5px; }
.test-results p, .knowledge-results p { margin: 4px 0; }
.test-result, .test-score { display: flex; align-items: baseline; justify-content: space-between; gap: 5px 14px; flex-wrap: wrap; }
.test-result { align-items: center; padding: 10px 12px; margin-top: 7px; border: 1px solid var(--line); border-radius: 8px; background: var(--surface); }
.test-title { display: flex; align-items: center; gap: 8px; min-width: 0; }
.test-title svg { flex: 0 0 auto; color: var(--muted); }
.test-score { align-items: center; font-size: .85rem; }
.test-score strong { color: var(--ink); font-variant-numeric: tabular-nums; }
.knowledge-results { padding-top: 12px; border-top: 1px solid var(--line); }
.suggestions { display: grid; grid-template-columns: repeat(3, minmax(0, 1fr)); gap: 10px; margin-bottom: 12px; }
.suggestions article { border: 1px solid var(--line); border-radius: 9px; padding: 10px; }
@media (max-width: 700px) { .suggestions { grid-template-columns: 1fr; } }
</style>
