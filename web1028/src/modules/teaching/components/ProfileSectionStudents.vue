<script setup>
import { computed, nextTick, ref, useId } from 'vue'
import { dateTime, metricValue, minutes, percent, quizTitle, sectionStudentRows } from '../courseProfile.js'

const props = defineProps({
  section: { type: Object, required: true },
  quiz: { type: Object, default: null },
  courseStudents: { type: Array, required: true },
})

const rows = computed(() => sectionStudentRows(props.section, props.quiz))
const selected = ref(null)
const dialog = ref(null)
const headingId = useId()
let trigger
const required = computed(() => (props.courseStudents.find(student => student.studentId === selected.value?.studentId)
  ?.requiredItems || []).filter(item => item.sectionId === props.section.sectionId))
const questionEvidence = computed(() => {
  const attemptId = selected.value?.attempt?.attemptId
  if (!attemptId) return []
  const items = new Map()
  for (const point of props.quiz?.points || []) {
    for (const answer of point.evidence || []) {
      if (answer.attemptId !== attemptId) continue
      if (!items.has(answer.questionId)) items.set(answer.questionId, { ...answer, points: new Set() })
      items.get(answer.questionId).points.add(point.name)
    }
  }
  return [...items.values()]
})

async function openEvidence(student, event) {
  trigger = event.currentTarget
  selected.value = student
  await nextTick()
  dialog.value?.showModal()
}

function closeEvidence() {
  selected.value = null
  trigger?.focus()
  trigger = null
}
</script>

<template>
  <section class="panel profile-panel" aria-label="本小节学生情况">
    <header class="profile-panel-heading"><h2>本小节学生情况</h2><span>{{ rows.length }} 人</span></header>
    <p v-if="!rows.length" class="profile-empty">当前课程暂无有效学生成员。</p>
    <div v-else class="profile-table-scroll">
      <table class="profile-table profile-student-table">
        <thead><tr>
          <th scope="col">学生</th><th scope="col">参与状态</th><th scope="col">有效学习时长</th>
          <th scope="col">必学完成</th><th scope="col">学习进度</th><th scope="col">测验结果</th><th scope="col">详情</th>
        </tr></thead>
        <tbody><tr v-for="student in rows" :key="student.studentId">
          <th scope="row">{{ student.name }}</th>
          <td>{{ student.started ? '已参与' : '未参与' }}</td>
          <td>{{ minutes(student.studyDurationMs) }}</td>
          <td>{{ student.completedRequiredItems == null ? '暂无必学项' : `${student.completedRequiredItems} / ${student.requiredItemCount}` }}</td>
          <td>{{ metricValue(student.completion) }}</td>
          <td v-if="student.attempt"><strong>{{ student.attempt.score }} / {{ student.attempt.maxScore }}</strong> · {{ percent(student.attempt.rate) }}</td>
          <td v-else-if="quizTitle(quiz)" class="profile-warning">未提交</td>
          <td v-else>暂无测验</td>
          <td><button type="button" class="secondary-button" aria-haspopup="dialog" :aria-label="`查看${student.name}的依据`"
            @click="openEvidence(student, $event)">查看依据</button></td>
        </tr></tbody>
      </table>
    </div>
    <dialog ref="dialog" class="profile-dialog" :aria-labelledby="headingId" @close="closeEvidence">
      <template v-if="selected">
        <header class="profile-panel-heading">
          <div><h2 :id="headingId">{{ selected.name }} · 小节学习依据</h2><p class="profile-muted">{{ section.title }}</p></div>
          <button type="button" class="secondary-button" autofocus @click="dialog.close()">关闭</button>
        </header>
        <div class="profile-dialog-block">
          <h3>学习记录</h3>
          <p>有效学习 {{ minutes(selected.studyDurationMs) }} · 近 7 日 {{ minutes(selected.recent7DurationMs) }}</p>
          <ul v-if="required.length" class="profile-evidence-list">
            <li v-for="item in required" :key="item.videoId">{{ item.title }} · {{ item.completed ? '已完成' : '未完成' }}</li>
          </ul>
          <p v-else class="profile-muted">本小节暂无有效必学项。</p>
        </div>
        <div v-if="quizTitle(quiz)" class="profile-dialog-block">
          <h3>{{ selected.attempt?.title || quizTitle(quiz) }}</h3>
          <template v-if="selected.attempt">
            <p><strong>{{ selected.attempt.score }} / {{ selected.attempt.maxScore }}</strong> · {{ dateTime(selected.attempt.submittedAt) }} 提交</p>
            <h4>本次作答的知识点依据</h4>
            <ul v-if="questionEvidence.length" class="profile-evidence-list">
              <li v-for="answer in questionEvidence" :key="answer.questionId">
                <strong>{{ answer.score }} / {{ answer.maxScore }} · {{ [...answer.points].join('、') }}</strong>
                <p>{{ answer.questionTitle }}</p>
              </li>
            </ul>
            <p v-else class="profile-muted">本次作答暂无关联知识点的题目记录。</p>
          </template>
          <p v-else class="profile-warning">未提交</p>
        </div>
      </template>
    </dialog>
  </section>
</template>
