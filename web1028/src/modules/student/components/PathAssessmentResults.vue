<script setup>
import { fromStudentPage } from '../learning/navigation.js'
import QuizPointEvidenceGrid from './QuizPointEvidenceGrid.vue'

defineProps({
  attempts: { type: Array, required: true },
  selectedId: { type: String, default: '' },
  open: Boolean,
  from: { type: String, required: true },
})
const quizLink = (attemptId, from) => fromStudentPage({ path: '/student/quiz', query: { attemptId } }, from)
const recordLabel = test => [
  test.attemptId && test.attempt ? '第 ' + test.attempt + ' 次作答' : '',
  test.source === 'demo' ? '演示成绩' : test.attemptId ? '正式测验' : '历史成绩记录',
].filter(Boolean).join(' · ')
</script>

<template>
  <details v-if="attempts.length || selectedId" class="panel assessments" :open="open">
    <summary>测验成绩与薄弱点依据<span v-if="attempts.length">{{ attempts.length }} 份结果</span></summary>
    <p v-if="selectedId && !attempts.some(item => item.test.attemptId === selectedId)" class="history-note">
      当前排期使用各测验最新有效作答。<router-link class="secondary-button" :to="quizLink(selectedId, from)">回看所选作答</router-link>
    </p>
    <p v-if="attempts.length" class="assessment-note">每张卡对应一份测验结果，知识点得分只采用该份结果的关联题。</p>
    <article v-for="{ course, test, points } in attempts" :key="course.courseId + ':' + test.resultId"
      class="attempt-card" :class="{ current: selectedId === test.attemptId }">
      <header class="attempt-heading">
        <div>
          <p>{{ course.courseTitle }} · {{ recordLabel(test) }}<template v-if="selectedId === test.attemptId"> · 所选作答</template></p>
          <h3>{{ test.title }}</h3>
        </div>
        <div class="attempt-result">
          <strong>{{ test.score }} / {{ test.maxScore }}</strong>
          <router-link v-if="test.attemptId" class="secondary-button" :to="quizLink(test.attemptId, from)">查看作答与解析</router-link>
        </div>
      </header>
      <p v-if="test.unmappedQuestionCount">{{ test.unmappedQuestionCount }} 题未关联知识点。</p>
      <section v-if="points.length" class="point-breakdown">
        <header>
          <h4>{{ test.attemptId ? '本次作答的知识点依据' : '本份结果的知识点依据' }}<span>（{{ points.length }} 项）</span></h4>
          <p>薄弱参考线 {{ course.threshold }}%</p>
        </header>
        <QuizPointEvidenceGrid :points="points" />
      </section>
      <p v-else>暂无可归到此份结果的知识点依据。</p>
    </article>
  </details>
</template>

<style scoped>
.assessments { padding: 18px 20px; margin-bottom: 16px; }
summary { cursor: pointer; }
.assessments > summary { font-size: 1rem; font-weight: 650; }
.assessments > summary span { margin-left: 10px; color: var(--muted); font-size: .82rem; font-weight: 400; }
p { font-size: .85rem; color: var(--muted); }
.attempt-card { margin-top: 12px; padding: 14px; border: 1px solid var(--line); border-radius: 10px; overflow-wrap: anywhere; }
.attempt-card.current { border-color: var(--brand); }
.attempt-heading, .attempt-result { display: flex; align-items: center; justify-content: space-between; gap: 12px; flex-wrap: wrap; }
.attempt-heading { background: #f6f5ff; border-radius: 8px; padding: 12px; }
.attempt-heading p { margin: 0 0 5px; }
h3 { margin: 0; font-size: 1.12rem; }
.attempt-result strong { color: var(--brand); font-size: 1.15rem; }
.point-breakdown { margin-top: 14px; }
.point-breakdown header { display: flex; justify-content: space-between; align-items: baseline; gap: 4px 10px; flex-wrap: wrap; }
.point-breakdown h4 { margin: 0; font-size: .94rem; }
.point-breakdown h4 span { color: var(--muted); font-weight: 400; }
.point-breakdown p { margin: 0; }
.history-note { padding: 8px 0; }
</style>
