<script setup>
import { computed } from 'vue'
import { percent } from '../courseProfile.js'

const props = defineProps({
  label: { type: String, required: true },
  points: { type: Array, required: true },
  studentNames: { type: Object, required: true },
})
const sorted = computed(() => [...props.points].sort((a, b) => a.percentage - b.percentage))
</script>

<template>
  <section class="panel profile-panel" :aria-label="label">
    <header class="profile-panel-heading">
      <h2>{{ label }}</h2>
      <span v-if="points.length">{{ points.filter(point => point.weak).length }} 项需关注</span>
    </header>
    <p v-if="!sorted.length" class="profile-empty">当前范围暂无知识点测验依据。</p>
    <div v-else class="profile-table-scroll">
      <table class="profile-table">
        <thead><tr>
          <th scope="col">知识点</th><th scope="col">关联题得分率</th><th scope="col">判定</th>
          <th scope="col">学生数</th><th scope="col">作答数</th><th scope="col">依据</th>
        </tr></thead>
        <tbody>
          <tr v-for="point in sorted" :key="`${point.pointId}-${point.name}`">
            <th scope="row">{{ point.name }}</th>
            <td>{{ percent(point.percentage / 100) }}</td>
            <td><span :class="{ 'profile-warning': point.weak }">{{ point.weak ? '薄弱' : '达标' }}</span></td>
            <td>{{ point.studentCount }}</td><td>{{ point.answerCount }}</td>
            <td>
              <details v-if="point.evidence?.length">
                <summary class="profile-disclosure">查看逐题依据</summary>
                <ul class="profile-evidence-list">
                  <li v-for="item in point.evidence" :key="item.attemptId + ':' + item.questionId">
                    <strong>{{ studentNames[item.studentId] || item.studentId }} · {{ item.score }} / {{ item.maxScore }}</strong>
                    <p>{{ item.questionTitle }}</p>
                  </li>
                </ul>
              </details>
            </td>
          </tr>
        </tbody>
      </table>
    </div>
  </section>
</template>
