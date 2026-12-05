<script setup>
import { computed, onMounted, ref } from 'vue'
import { useRoute } from 'vue-router'
import { learningRequest } from '../learning/api.js'
import { playbackLocation } from '../playback/api.js'
import { fromStudentPage, taskLocation } from '../learning/navigation.js'
import { formatTime } from '../playback/controller.js'
import TodaySchedule from '../components/TodaySchedule.vue'

const route = useRoute()
const data = ref(null), error = ref(''), busy = ref(false)
const resume = computed(() => data.value?.learningPosition?.completed ? null : data.value?.learningPosition)
const recent = computed(() => (data.value?.recent || []).filter(item => item.videoId !== resume.value?.videoId).slice(0, 3))
const location = item => fromStudentPage(playbackLocation(item), route.fullPath)
async function load() {
  busy.value = true
  error.value = ''
  try { data.value = await learningRequest('/api/student/home') }
  catch (failure) { error.value = failure.message }
  finally { busy.value = false }
}
onMounted(load)
</script>

<template>
  <div class="page-container">
    <header class="page-heading"><h1>今日学习</h1><router-link to="/student/resources" class="secondary-button">查找学习资源</router-link></header>
    <p v-if="error" role="alert">{{ error }} <button class="secondary-button" @click="load">重试</button></p>
    <TodaySchedule :resume-video-id="resume?.videoId" :resume-course-id="resume?.courseId" :resume-section-id="resume?.sectionId">
      <template #default="{ nextTask, starting, openQuiz, loadingPlan }">
        <section class="panel resume-card">
          <div v-if="resume">
            <span>继续学习</span>
            <h2>{{ resume.title }}</h2>
            <p>上次看到 {{ formatTime(resume.positionMs) }} / {{ formatTime(resume.videoDurationMs) }}</p>
            <progress :value="resume.positionMs" :max="resume.videoDurationMs || 1" aria-label="视频播放位置"></progress>
          </div>
          <router-link v-if="resume" class="primary-button" :to="location(resume)">继续学习</router-link>
          <template v-else-if="nextTask">
            <div><span>下一项学习</span><h2>{{ nextTask.title }}</h2><p>{{ nextTask.courseTitle }} · 预计 {{ Number(nextTask.plannedMinutes.toFixed(1)) }} 分钟</p></div>
            <button v-if="nextTask.quizId" class="secondary-button" :disabled="starting" @click="openQuiz(nextTask.quizId, route.fullPath)">开始作答</button>
            <router-link v-else :to="taskLocation(nextTask, route.fullPath)" class="primary-button">{{ nextTask.videoId ? '开始学习' : '查看所属课程' }}</router-link>
          </template>
          <p v-else-if="busy || loadingPlan" role="status">正在读取学习记录…</p>
          <template v-else>
            <div><h2>{{ data?.courses?.length ? '选择课程继续学习' : '加入一门课程，开始学习' }}</h2></div>
            <router-link class="primary-button" :to="data?.courses?.length ? '/student/course-content' : '/student/discover-courses'">{{ data?.courses?.length ? '我的课程' : '发现课程' }}</router-link>
          </template>
        </section>
      </template>
    </TodaySchedule>
    <section v-if="recent.length" class="panel recent">
      <h2>最近学习</h2>
      <article v-for="item in recent" :key="item.videoId">
        <div><strong>{{ item.title }}</strong><p>{{ formatTime(item.positionMs) }} / {{ formatTime(item.videoDurationMs) }} · {{ item.completed ? '已完成' : '学习中' }}</p></div>
        <router-link :to="location(item)" class="secondary-button">{{ item.completed ? '回看' : '继续观看' }}</router-link>
      </article>
    </section>
  </div>
</template>

<style scoped>
.resume-card { padding: clamp(18px, 3vw, 32px); display: flex; justify-content: space-between; align-items: center; gap: 18px; color: var(--ink); background: linear-gradient(120deg, #edebff, #f9f8ff); }
.resume-card span { color: var(--brand); font-size: .9rem; font-weight: 650; }
.resume-card h2 { margin: 7px 0; font-size: clamp(1.35rem, 2.4vw, 2rem); line-height: 1.3; overflow-wrap: anywhere; }
.resume-card :is(.primary-button, .secondary-button) { flex-shrink: 0; }
progress { width: min(100%, 320px); accent-color: var(--brand); }
p { font-size: .84rem; color: var(--muted); }
.recent { padding: 20px; }
.recent h2 { margin-top: 0; font-size: 1.1rem; }
article { display: flex; align-items: center; justify-content: space-between; gap: 12px; border-top: 1px solid var(--line); padding: 12px 0; }
article p { margin: 3px 0; }
@media (max-width: 600px) { .resume-card { flex-wrap: wrap; } }
</style>
