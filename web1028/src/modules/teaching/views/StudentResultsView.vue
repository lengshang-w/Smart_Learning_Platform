<script setup>
import { computed, onBeforeUnmount, ref, watch } from 'vue'
import { useRoute, useRouter } from 'vue-router'
import { learningRequest } from '../../student/learning/api.js'

const route = useRoute()
const router = useRouter()
const data = ref(null), error = ref(''), busy = ref(false)
const pageSize = 12
const page = computed(() => Math.min(100000, Math.max(1, Number.parseInt(route.query.page, 10) || 1)))
const pageCount = computed(() => Math.max(1, Math.ceil((data.value?.total ?? 0) / pageSize)))
let requestVersion = 0

async function load() {
  const turn = ++requestVersion
  busy.value = true
  error.value = ''
  try {
    const result = await learningRequest(`/api/teacher/students?page=${page.value}&pageSize=${pageSize}`)
    if (turn === requestVersion) data.value = result
  } catch (failure) {
    if (turn === requestVersion) { data.value = null; error.value = failure.message }
  } finally {
    if (turn === requestVersion) busy.value = false
  }
}

function changePage(step) {
  const next = page.value + step
  router.replace({ query: next > 1 ? { page: next } : {} })
}

function portraitLocation(studentId) {
  return { path: `/teacher/students/${encodeURIComponent(studentId)}/portrait`,
    query: page.value > 1 ? { page: page.value } : {} }
}

watch(page, load, { immediate: true })
onBeforeUnmount(() => { requestVersion++ })
</script>

<template>
  <div class="page-container">
    <header class="page-heading">
      <div><h1>教学查看</h1><p class="page-description">查看所教课程有效成员的个人学习表现。</p></div>
      <button type="button" class="secondary-button" :disabled="busy" @click="load">刷新</button>
    </header>
    <p v-if="error" role="alert">{{ error }} <button type="button" class="secondary-button" @click="load">重试</button></p>
    <p v-else-if="busy" role="status">正在读取学生名单…</p>
    <section v-else-if="data" class="panel student-list" aria-label="学生列表">
      <div class="section-heading"><h2>学生列表</h2><span>{{ data.total }} 人</span></div>
      <p v-if="!data.total">您的课程中暂无有效学生成员。</p>
      <p v-else-if="!data.items.length">本页暂无学生。</p>
      <div v-else class="table-scroll">
        <table class="teacher-data-table">
          <thead><tr><th scope="col">学生</th><th scope="col">有效学习时长</th><th scope="col">主动完成视频</th><th scope="col">学习证据</th><th scope="col">操作</th></tr></thead>
          <tbody><tr v-for="student in data.items" :key="student.studentId">
            <th scope="row">{{ student.name }}<small>{{ student.username }}</small></th>
            <td>{{ (student.studyDurationMs / 60000).toFixed(1) }} 分钟</td>
            <td>{{ student.completedVideoCount }}</td><td>{{ student.evidenceCount }} 条</td>
            <td><router-link :to="portraitLocation(student.studentId)" class="secondary-button">查看画像</router-link></td>
          </tr></tbody>
        </table>
      </div>
      <nav v-if="data.total || page > 1" class="teacher-actions pagination" aria-label="学生列表分页">
        <span>第 {{ page }} 页 / 共 {{ pageCount }} 页</span>
        <button type="button" class="secondary-button" :disabled="page <= 1" @click="changePage(-1)">上一页</button>
        <button type="button" class="secondary-button" :disabled="page >= pageCount" @click="changePage(1)">下一页</button>
      </nav>
    </section>
  </div>
</template>

<style scoped>
.student-list { padding: 16px; }
.student-list h2 { font-size: 16px; }
.student-list p, small { color: var(--muted); font-size: 13px; font-weight: 400; }
.table-scroll { overflow: auto; padding: 2px; }
table { min-width: 560px; }
small { display: block; margin-top: 3px; }
.pagination { justify-content: flex-end; margin-top: 14px; font-size: 13px; }
</style>
