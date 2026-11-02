<script setup>
import { onMounted, ref } from 'vue'
import { useRouter } from 'vue-router'
import { teachingRequest } from '../../teaching/api.js'
import { playbackLocation } from '../playback/api.js'
import { formatTime } from '../playback/controller.js'

const router = useRouter()
const courses = ref([]), courseId = ref(''), tree = ref(null)
const loading = ref(false), error = ref('')
let requestVersion = 0
async function loadTree() {
  const version = ++requestVersion
  tree.value = null; error.value = ''; loading.value = true
  try {
    if (courseId.value) {
      const result = await teachingRequest(`/api/student/courses/${encodeURIComponent(courseId.value)}/tree`)
      if (version === requestVersion) tree.value = result
    }
  } catch (e) { if (version === requestVersion) error.value = e.message }
  finally { if (version === requestVersion) loading.value = false }
}
async function load() {
  loading.value = true; error.value = ''
  try {
    const result = await teachingRequest('/api/student/courses')
    courses.value = result.items
    if (!courses.value.some(c => c.courseId === courseId.value)) courseId.value = courses.value[0]?.courseId || ''
    await loadTree()
  } catch (e) { error.value = e.message; loading.value = false }
}
function openVideo(week, section, video) {
  router.push(playbackLocation({ videoId: video.videoId, source: 'course', courseId: tree.value.courseId,
    weekId: week.weekId, sectionId: section.sectionId }))
}
onMounted(load)
</script>

<template>
  <div class="page-container course-content-page">
    <div class="page-heading"><div><p class="eyebrow">STUDENT WORKSPACE</p><h1>课程内容</h1><p class="page-description">按周浏览课程，选择小节视频开始学习。</p></div></div>
    <section class="panel course-selector"><label>当前课程<select v-model="courseId" :disabled="loading || !courses.length" @change="loadTree"><option v-if="!courses.length" value="">暂无已发布课程</option><option v-for="course in courses" :key="course.courseId" :value="course.courseId">{{ course.name }}</option></select></label><button class="secondary-button" :disabled="loading" @click="load">刷新</button></section>
    <div v-if="error" class="panel course-state" role="alert"><p>{{ error }}</p><button class="secondary-button" @click="load">重试</button></div>
    <p v-else-if="loading" class="course-state" role="status">正在加载课程目录…</p>
    <section v-else-if="tree" class="panel course-catalog">
      <header class="catalog-heading"><h2>{{ tree.name }}</h2><p v-if="tree.teacher">授课教师：{{ tree.teacher }}</p></header>
      <p v-if="!tree.weeks.length" class="course-state">课程目录尚未配置。</p>
      <details v-for="week in tree.weeks" :key="`${tree.courseId}-${week.weekId}`" class="week-card">
        <summary><strong>{{ week.title }}</strong><span class="week-chevron" aria-hidden="true">⌄</span></summary>
        <div class="week-content"><p v-if="!week.sections.length" class="course-state">本周暂无已发布小节。</p>
          <article v-for="section in week.sections" :key="section.sectionId" class="lesson-card">
            <h3>{{ section.title }}</h3><div class="lesson-resources"><p v-if="!section.videos.length" class="empty-resources">本小节暂未配置视频。</p>
              <button v-for="video in section.videos" :key="video.videoId" class="video-resource" @click="openVideo(week, section, video)"><span class="video-badge">视频</span><span class="video-title">{{ video.title }}</span><span v-if="video.required" class="required-label">必学</span><span class="video-duration">{{ formatTime(video.durationMs) }}</span></button>
            </div>
          </article>
        </div>
      </details>
    </section>
    <div v-else class="panel course-state"><h2>暂无已发布课程</h2><p>教师发布课程后，可在这里查看周、小节和视频。</p></div>
  </div>
</template>

<style scoped>
.course-selector{display:flex;align-items:end;gap:16px;padding:20px 24px;margin-bottom:20px}.course-selector label{display:grid;gap:8px;font-size:13px;flex:1;max-width:460px}.course-selector select{padding:10px 12px;border:1px solid var(--line);border-radius:8px;background:var(--surface,#fff);font:inherit;color:var(--ink);width:100%}.course-catalog{padding:28px}.catalog-heading{margin-bottom:24px}.catalog-heading h2{font-size:21px;margin:0 0 8px}.catalog-heading p{color:var(--muted);font-size:13px}.week-card{background:#f3f6f6;border-radius:18px;margin:14px 0;overflow:hidden}.week-card summary{list-style:none;cursor:pointer;display:flex;justify-content:space-between;align-items:center;padding:22px 24px;gap:16px;line-height:1.6}.week-card summary::-webkit-details-marker{display:none}.week-chevron{font-size:22px;color:#889396;transition:transform .15s}.week-card[open] .week-chevron{transform:rotate(180deg)}.week-content{padding:0 14px 14px}.lesson-card{background:#fff;border-radius:18px;padding:20px 24px;margin-bottom:12px}.lesson-card:last-child{margin-bottom:0}.lesson-card h3{font-size:15px;font-weight:500;margin:0;padding-bottom:18px;border-bottom:1px solid var(--line);line-height:1.6}.lesson-resources{padding-top:8px}.video-resource{border:0;background:transparent;display:flex;align-items:center;gap:12px;padding:14px 0;width:100%;text-align:left;font:inherit;color:var(--ink);cursor:pointer;border-radius:6px}.video-resource:hover{background:#f0f7ff}.video-badge{padding:4px 10px;border-radius:14px;background:#e6faf4;color:#169f7b;font-size:12px;flex-shrink:0}.video-title{font-size:14px;line-height:1.6;overflow-wrap:anywhere}.required-label{font-size:11px;color:#169f7b;flex-shrink:0}.video-duration{margin-left:auto;font-size:12px;color:var(--muted);flex-shrink:0}.course-state{padding:24px;text-align:center;color:var(--muted);line-height:1.8}.course-state h2{font-size:18px;color:var(--ink)}.empty-resources{font-size:13px;color:var(--muted)}@media(max-width:640px){.course-catalog{padding:14px}.week-card summary{padding:18px 16px}.lesson-card{padding:18px 14px}.video-resource{gap:8px;flex-wrap:wrap}.course-selector{padding:16px}}
</style>
