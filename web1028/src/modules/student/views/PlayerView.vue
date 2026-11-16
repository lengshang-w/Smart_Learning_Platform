<script setup>
import { ref, watch } from 'vue'
import { useRoute, useRouter } from 'vue-router'
import PublishedVideoPlayer from '../components/PublishedVideoPlayer.vue'
import TodaySchedule from '../components/TodaySchedule.vue'
import { playbackLocation } from '../playback/api.js'

const route = useRoute(), router = useRouter()
const kind = ref('video'), resourceId = ref(''), inputError = ref('')
const todaySchedule = ref(null)
watch(() => route.fullPath, () => {
  kind.value = typeof route.query.segmentId === 'string' ? 'segment' : 'video'
  resourceId.value = String(route.query.segmentId || route.query.videoId || '')
  inputError.value = ''
}, { immediate: true })
function openResource() {
  inputError.value = ''
  try { router.push(playbackLocation({ [kind.value === 'video' ? 'videoId' : 'segmentId']: resourceId.value, source: 'direct' })) }
  catch (error) { inputError.value = error.message }
}
</script>

<template>
  <div class="page-container student-player-page">
    <div class="page-heading"><div><p class="eyebrow">STUDENT WORKSPACE</p><h1>视频学习</h1><p class="page-description">观看已发布的视频，定位到需要学习的片段。</p></div><router-link to="/student/course-content" class="secondary-button">返回课程内容</router-link></div>
    <TodaySchedule v-if="route.query.source === 'course' && route.query.videoId" ref="todaySchedule" :target="route.query" />
    <PublishedVideoPlayer :target="route.query" @learning-saved="todaySchedule?.reload()" />
    <details class="panel resource-entry" :open="!route.query.videoId && !route.query.segmentId"><summary>通过资源编号打开</summary>
      <p>使用教师提供的视频编号，或资源引用中的片段编号。只有正式发布的资源可以播放。</p>
      <form @submit.prevent="openResource"><label>资源类型<select v-model="kind"><option value="video">完整视频</option><option value="segment">视频片段</option></select></label>
        <label class="resource-id">{{ kind === 'video' ? '视频编号' : '片段编号' }}<input v-model="resourceId" maxlength="256" required :placeholder="kind === 'video' ? '输入视频编号' : '输入片段编号'" /></label>
        <button type="submit" class="primary-button" :disabled="!resourceId.trim()">打开播放</button></form>
      <p v-if="inputError" role="alert">{{ inputError }}</p>
    </details>
  </div>
</template>

<style scoped>
.resource-entry{margin-top:24px;padding:20px 24px}.resource-entry summary{cursor:pointer;font-size:14px;font-weight:600}.resource-entry p{font-size:13px;color:var(--muted);line-height:1.8;margin:14px 0}.resource-entry form{display:flex;gap:14px;align-items:flex-end;flex-wrap:wrap}.resource-entry label{font-size:12px;display:flex;flex-direction:column;gap:8px}.resource-id{flex:1;min-width:180px}.resource-entry input,.resource-entry select{padding:10px 12px;border:1px solid var(--line);border-radius:8px;background:var(--surface,#fff);font:inherit;min-height:40px;color:inherit}.resource-entry input:focus-visible,.resource-entry select:focus-visible{outline:2px solid var(--brand);outline-offset:2px}
</style>
