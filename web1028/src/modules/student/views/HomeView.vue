<script setup>
import { onMounted, ref } from 'vue'
import { learningRequest } from '../learning/api.js'
import { playbackLocation } from '../playback/api.js'
import { formatTime } from '../playback/controller.js'
import TodaySchedule from '../components/TodaySchedule.vue'
const data = ref(null), error = ref(''), busy = ref(false)
async function load() { busy.value = true; error.value = ''; try { data.value = await learningRequest('/api/student/home') } catch (e) { error.value = e.message } finally { busy.value = false } }
const location = item => playbackLocation({ videoId: item.videoId, source: item.source, courseId: item.courseId, chapterId: item.chapterId, sectionId: item.sectionId })
onMounted(load)
</script>

<template>
  <div class="page-container learning-page" :aria-busy="busy">
    <div class="page-heading"><div><p class="eyebrow">MY LEARNING</p><h1>继续你的学习</h1><p class="page-description">从上次的位置出发，每一步都留下依据。</p></div><router-link to="/student/resources" class="secondary-button">查找学习资源</router-link></div>
    <p v-if="error" class="panel error-box" role="alert">{{ error }} <button @click="load">重试</button></p>
    <p v-if="busy" role="status">正在读取学习记录…</p>
    <TodaySchedule />
    <template v-if="data">
      <div class="summary-grid">
        <section class="panel summary"><span>有效学习时长</span><strong>{{ (data.stats.studyDurationMs / 60000).toFixed(1) }}<small> 分钟</small></strong><p>重叠区间已合并</p></section>
        <section class="panel summary"><span>主动完成的视频</span><strong>{{ data.stats.completedVideoCount }}<small> 个</small></strong><p>完成标记不等于掌握</p></section>
        <section class="panel summary"><span>学习证据</span><strong>{{ data.stats.evidenceCount }}<small> 条</small></strong><p><router-link to="/student/student-twin">查看画像与证据 →</router-link></p></section>
        <section class="panel summary"><span>已加入课程</span><strong>{{ data.courses?.length || 0 }}<small> 门</small></strong><p><router-link to="/student/course-content">查看各课程进度 →</router-link></p></section>
      </div>
      <section class="panel recent" aria-label="我的课程进度"><h2>我的课程进度</h2><p v-if="!data.courses?.length">尚未加入课程，可先申请加入。</p><div v-for="course in data.courses" :key="course.courseId" class="recent-row"><div><strong>{{ course.name }}</strong><p v-if="course.completion.ready">已完成 {{ course.completedRequiredItems }}/{{ course.requiredItemCount }} 项 · {{ (course.completion.value*100).toFixed(1) }}%</p><p v-else>{{ course.completion.reason }}</p><progress v-if="course.completion.ready" :value="course.completedRequiredItems" :max="course.requiredItemCount" :aria-label="course.name+'完成进度'"></progress></div><router-link class="secondary-button" :to="{path:'/student/course-content',query:{courseId:course.courseId}}">{{ course.courseStatus==='published'?'查看课程':'查看课程状态' }}</router-link></div></section>
      <section class="panel resume-card" v-if="data.learningPosition"><div><p class="eyebrow">LAST POSITION</p><h2>{{ data.learningPosition.title }}</h2><p>上次停在 {{ formatTime(data.learningPosition.positionMs) }} / {{ formatTime(data.learningPosition.videoDurationMs) }}</p><p>{{ data.learningPosition.completed ? '已主动标记完成，仍可回看。' : '播放位置已保存，打开后可继续。' }}</p></div><router-link class="primary-button" :to="location(data.learningPosition)">继续学习</router-link></section>
      <section v-else class="panel resume-card"><div><h2>还没有学习记录</h2><p>打开教师提供的正式视频，播放后这里会显示继续学习入口。</p></div><router-link class="primary-button" to="/student/course-content">查看我的课程</router-link></section>
      <section class="panel recent"><h2>最近学习</h2><p v-if="!data.recent.length">暂无视频记录。</p><div v-for="item in data.recent" :key="item.videoId" class="recent-row"><div><strong>{{ item.title }}</strong><p>{{ formatTime(item.positionMs) }} / {{ formatTime(item.videoDurationMs) }} · {{ item.source === 'course' ? '课程视频' : '独立视频' }} · {{ item.completed ? '已标记完成' : '学习中' }}</p></div><router-link :to="location(item)" class="secondary-button">继续观看</router-link></div></section>
    </template>
  </div>
</template>

<style scoped>
.summary-grid{display:grid;grid-template-columns:repeat(4,minmax(0,1fr));gap:16px}.summary{padding:22px}.summary>span{font-size:13px;color:var(--muted)}.summary strong{display:block;font-size:30px;margin-top:18px}.summary small{font-size:13px;font-weight:400}.summary p,.resume-card p,.recent p{font-size:13px;color:var(--muted);line-height:1.8}.summary .unavailable{font-size:23px;color:var(--muted)}.resume-card{padding:28px;margin:24px 0;display:flex;justify-content:space-between;align-items:center;gap:20px}.resume-card h2{font-size:23px;overflow-wrap:anywhere}.resume-card .primary-button{flex-shrink:0}.recent{padding:24px}.recent h2{font-size:18px;margin-top:0}.recent-row{display:flex;align-items:center;justify-content:space-between;gap:20px;padding:18px 0;border-top:1px solid var(--line)}.recent-row strong{overflow-wrap:anywhere}.recent-row .secondary-button{flex-shrink:0}.error-box{padding:20px}@media(max-width:1100px){.summary-grid{grid-template-columns:repeat(2,minmax(0,1fr))}}@media(max-width:600px){.summary-grid{grid-template-columns:1fr}.resume-card,.recent-row{align-items:flex-start;flex-direction:column}}
</style>
