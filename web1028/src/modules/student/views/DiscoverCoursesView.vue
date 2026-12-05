<script setup>
import { computed, onMounted, ref } from 'vue'
import { teachingRequest } from '../../teaching/api.js'
import { courseLocation } from '../learning/navigation.js'

const courses = ref([]), query = ref(''), pendingOnly = ref(false), busy = ref(false), error = ref('')
const visible = computed(() => courses.value.filter(course =>
  (!pendingOnly.value || course.requestStatus === 'pending') && course.name.toLowerCase().includes(query.value.trim().toLowerCase())))
function status(course) {
  if (course.membership === 'joined') return course.status === 'published' ? '已加入' : '已加入 · 暂未开放学习'
  if (course.requestStatus === 'pending') return '待教师审核'
  if (course.memberStatus === 'left') return '已退出，可重新申请'
  if (course.memberStatus === 'removed') return '已被移除，可重新申请'
  return { rejected: '申请已拒绝', cancelled: '申请已撤回', approved: '历史申请已通过' }[course.requestStatus] || '尚未加入'
}
async function run(action) {
  if (busy.value) return
  busy.value = true
  error.value = ''
  try {
    if (action) await action()
    courses.value = (await teachingRequest('/api/student/course-catalog')).items
  } catch (failure) { error.value = failure.message }
  finally { busy.value = false }
}
function apply(course, cancel = false) {
  const base = '/api/student/courses/' + encodeURIComponent(course.courseId) + '/join-requests'
  const path = cancel ? base + '/' + encodeURIComponent(course.requestId) + '/cancel' : base
  run(() => teachingRequest(path, { method: 'POST' }))
}
onMounted(() => run())
</script>

<template>
  <div class="page-container">
    <header class="page-heading"><h1>发现课程</h1><router-link class="secondary-button" to="/student/course-content">返回我的课程</router-link></header>
    <section class="panel discovery" :aria-busy="busy">
      <div class="filters">
        <label>搜索课程 <input v-model="query" type="search" placeholder="输入课程名"></label>
        <label><input v-model="pendingOnly" type="checkbox"> 仅看申请中</label>
        <button class="secondary-button" :disabled="busy" @click="run()">刷新</button>
      </div>
      <p v-if="error" role="alert">{{ error }}</p>
      <p v-if="busy && !courses.length" role="status">正在读取课程…</p>
      <p v-else-if="!visible.length">暂无符合条件的课程。</p>
      <article v-for="course in visible" :key="course.courseId">
        <div><h2>{{ course.name }}</h2><p>{{ [course.teacher, status(course)].filter(Boolean).join(' · ') }}</p></div>
        <router-link v-if="course.membership === 'joined'" class="secondary-button" :to="courseLocation(course.courseId)">进入课程</router-link>
        <button v-else-if="course.requestStatus === 'pending'" class="secondary-button danger-button" :disabled="busy" @click="apply(course, true)">撤回申请</button>
        <button v-else class="secondary-button" :disabled="busy || course.status !== 'published'" @click="apply(course)">{{ course.status === 'published' ? '申请加入' : '暂未开放申请' }}</button>
      </article>
    </section>
  </div>
</template>

<style scoped>
.discovery { padding: 22px; }
.filters, article { display: flex; align-items: center; gap: 12px; flex-wrap: wrap; }
.filters { margin-bottom: 12px; }
article { border-top: 1px solid var(--line); padding: 14px 0; justify-content: space-between; }
h2 { margin: 0; font-size: 1rem; overflow-wrap: anywhere; }
p { margin: 6px 0; color: var(--muted); font-size: .85rem; }
</style>
