<script setup>
import { onMounted, ref } from 'vue'
import { teachingRequest } from '../../teaching/api.js'
import { learningRequest } from '../learning/api.js'
import { courseLocation } from '../learning/navigation.js'

const courses = ref([]), progress = ref({}), busy = ref(false), error = ref('')
async function load() {
  busy.value = true
  error.value = ''
  try { courses.value = (await teachingRequest('/api/student/courses')).items }
  catch (failure) { error.value = failure.message }
  finally { busy.value = false }
}
onMounted(() => {
  load()
  learningRequest('/api/student/home').then(result => {
    progress.value = Object.fromEntries(result.courses.map(course => [course.courseId, course]))
  }).catch(() => {})
})
</script>

<template>
  <div class="page-container">
    <header class="page-heading">
      <h1>我的课程</h1>
      <div class="actions">
        <button class="secondary-button" :disabled="busy" @click="load">刷新</button>
        <router-link to="/student/discover-courses" class="primary-button">发现课程</router-link>
      </div>
    </header>
    <p v-if="error" role="alert">{{ error }}</p>
    <p v-else-if="busy" role="status">正在读取课程…</p>
    <section v-else-if="!courses.length" class="panel empty"><h2>还没有加入课程</h2><p>在「发现课程」查看课程并提交加入申请。</p></section>
    <div v-else class="course-grid">
      <section v-for="course in courses" :key="course.courseId" class="panel course-card">
        <div>
          <h2>{{ course.name }}</h2>
          <p v-if="course.teacher">{{ course.teacher }}</p>
          <p v-if="course.status !== 'published'">暂未开放学习</p>
          <template v-else-if="progress[course.courseId]?.completion?.ready">
            <p>必学视频 {{ progress[course.courseId].completedRequiredItems }} / {{ progress[course.courseId].requiredItemCount }}</p>
            <progress :value="progress[course.courseId].completedRequiredItems" :max="progress[course.courseId].requiredItemCount" :aria-label="course.name + '必学进度'"></progress>
          </template>
        </div>
        <router-link :to="courseLocation(course.courseId)" class="secondary-button">{{ course.status === 'published' ? '进入课程' : '查看课程状态' }}</router-link>
      </section>
    </div>
  </div>
</template>

<style scoped>
.actions { display: flex; gap: 8px; flex-wrap: wrap; }
.course-grid { display: grid; grid-template-columns: repeat(3, minmax(0, 1fr)); gap: 16px; }
.course-card, .empty { padding: 22px; }
.course-card { display: flex; flex-direction: column; gap: 16px; align-items: flex-start; justify-content: space-between; }
h2 { margin: 0; font-size: 1.2rem; overflow-wrap: anywhere; }
p { color: var(--muted); font-size: .88rem; }
progress { accent-color: var(--brand); }
@media (max-width: 980px) { .course-grid { grid-template-columns: repeat(2, minmax(0, 1fr)); } }
@media (max-width: 560px) { .course-grid { grid-template-columns: 1fr; } }
</style>
