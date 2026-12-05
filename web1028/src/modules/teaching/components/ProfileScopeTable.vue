<script setup>
import AppIcon from '../../../components/AppIcon.vue'
import { metricValue, minutes, profileLocation, profileRowId, sectionSubmission } from '../courseProfile.js'

defineProps({
  courseId: { type: String, required: true },
  chapterId: { type: String, default: '' },
  rows: { type: Array, required: true },
  quizById: { type: Object, required: true },
})
</script>

<template>
  <section class="panel profile-panel" :aria-label="chapterId ? '小节概况' : '各章概况'">
    <header class="profile-panel-heading">
      <h2>{{ chapterId ? '小节概况' : '各章概况' }}</h2>
      <span>{{ rows.length }} {{ chapterId ? '节' : '章' }}</span>
    </header>
    <p v-if="!rows.length" class="profile-empty">{{ chapterId ? '本章暂无小节。' : '这门课暂无章节。' }}</p>
    <div v-else class="profile-table-scroll">
      <table class="profile-table profile-scope-table">
        <thead><tr>
          <th scope="col">{{ chapterId ? '小节' : '章' }}</th>
          <th scope="col">必学项</th>
          <th scope="col">参与率</th>
          <th scope="col">平均学习时长</th>
          <th scope="col">平均进度</th>
          <th scope="col">测验得分率</th>
          <th scope="col">{{ chapterId ? '已提交 / 应提交' : '有成绩 / 已发布测验' }}</th>
        </tr></thead>
        <tbody>
          <tr v-for="row in rows" :key="row.sectionId || row.chapterId">
            <th scope="row">
              <router-link :id="profileRowId(row.sectionId || row.chapterId)" class="profile-object-link"
                :to="profileLocation(courseId, row.chapterId, row.sectionId)">
                {{ row.title }}<AppIcon name="chevron" :size="14" />
              </router-link>
            </th>
            <td>{{ row.requiredItemCount ?? '—' }}</td>
            <td>{{ metricValue(row.participation) }}</td>
            <td>{{ metricValue(row.averageDurationMs, minutes) }}</td>
            <td>{{ metricValue(row.completion) }}</td>
            <td>{{ metricValue(row.quiz, undefined, '暂无成绩') }}</td>
            <td v-if="chapterId">{{ sectionSubmission(quizById[row.sectionId]) }}</td>
            <td v-else>{{ quizById[row.chapterId]?.submission?.gradedQuizzes ?? 0 }} / {{ quizById[row.chapterId]?.submission?.publishedQuizzes ?? 0 }}</td>
          </tr>
        </tbody>
      </table>
    </div>
  </section>
</template>
