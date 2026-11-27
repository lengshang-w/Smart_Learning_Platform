<script setup>
import { onBeforeUnmount, onMounted, ref } from 'vue'
import { learningRequest } from '../learning/api.js'
import { playbackLocation } from '../playback/api.js'
import { formatTime } from '../playback/controller.js'

const keyword = ref(''), point = ref(''), kind = ref('segment'), maxMinutes = ref('')
const mode = ref('all'), data = ref(null), points = ref([]), busy = ref(false), error = ref('')
let request
async function load(page = 1) {
  request?.abort()
  const controller = new AbortController()
  request = controller
  busy.value = true
  error.value = ''
  try {
    const query = new URLSearchParams({ keyword: keyword.value.trim(), point: point.value,
      kind: kind.value, mode: mode.value, page })
    if (maxMinutes.value) query.set('maxMinutes', maxMinutes.value)
    const result = await learningRequest('/api/student/resources?' + query, undefined,
      { signal: AbortSignal.any([controller.signal, AbortSignal.timeout(10000)]) })
    if (request !== controller) return
    data.value = result
    points.value = result.knowledgePoints
  } catch (failure) {
    if (request === controller && !controller.signal.aborted) {
      data.value = null
      error.value = failure.status ? failure.message : '暂时无法读取资源，请检查连接后重试。'
    }
  } finally {
    if (request === controller) busy.value = false
  }
}
function switchMode(value) {
  mode.value = value
  load()
}
function changeKind() {
  point.value = ''
  load()
}
function playback(item) {
  return playbackLocation(item.segmentId ? { segmentId: item.segmentId, source: 'resource' }
    : { videoId: item.videoId, source: 'resource' })
}
onMounted(() => load())
onBeforeUnmount(() => { const active = request; request = null; active?.abort() })
</script>

<template>
  <div class="page-container">
    <header class="page-heading">
      <div><h1>资源中心</h1><p class="page-description">搜索正式发布的视频和片段，或按测验薄弱点选择复习材料。</p></div>
    </header>
    <section class="panel resource-filters" aria-label="资源筛选">
      <div class="mode-buttons" aria-label="资源视图">
        <button class="secondary-button" :aria-pressed="mode === 'all'" @click="switchMode('all')">全部资源</button>
        <button class="secondary-button" :aria-pressed="mode === 'recommended'" @click="switchMode('recommended')">薄弱点推荐</button>
      </div>
      <form @submit.prevent="load()">
        <label>关键词<input v-model="keyword" maxlength="200" placeholder="搜索标题、摘要或知识点"></label>
        <label>资源类型<select v-model="kind" @change="changeKind"><option value="segment">视频片段</option><option value="video">完整视频</option></select></label>
        <label>知识点<select v-model="point" @change="load()"><option value="">全部知识点</option><option v-for="name in points" :key="name">{{ name }}</option></select></label>
        <label>最长时长<select v-model="maxMinutes" @change="load()"><option value="">不限</option><option value="3">3 分钟</option><option value="5">5 分钟</option><option value="15">15 分钟</option></select></label>
        <button class="primary-button" type="submit">搜索</button>
      </form>
    </section>
    <section class="resource-results" aria-label="学习资源列表" :aria-busy="busy">
      <p v-if="error" role="alert">{{ error }} <button class="secondary-button" @click="load()">重试</button></p>
      <p v-else-if="busy" role="status">正在读取学习资源…</p>
      <template v-else-if="data">
        <p role="status">找到 {{ data.total }} 项资源。<span v-if="data.unavailableCount"> 另有 {{ data.unavailableCount }} 个发布文件暂不可读。</span></p>
        <p v-if="!data.total && mode === 'recommended'">当前没有与近期测验薄弱点匹配的正式资源。<button class="text-link" @click="switchMode('all')">查看全部资源</button></p>
        <p v-else-if="!data.total">暂无符合筛选条件的资源。</p>
        <div class="resource-grid">
          <article v-for="item in data.items" :key="item.segmentId || item.videoId" class="panel resource-card">
            <div class="resource-meta">{{ item.categoryName || '已发布资源' }} · {{ formatTime(item.durationMs) }}</div>
            <h2>{{ item.title }}</h2>
            <p v-if="item.segmentId">{{ item.videoTitle }} · {{ formatTime(item.startMs) }}–{{ formatTime(item.endMs) }}</p>
            <p v-if="item.summary">{{ item.summary }}</p>
            <p v-if="item.knowledgePoints.length">{{ item.knowledgePoints.join(' · ') }}</p>
            <p v-if="item.teachingRoles.length">{{ item.teachingRoles.join(' · ') }}</p>
            <p v-if="item.reason" class="recommendation">{{ item.reason }} 规则优先分 {{ item.score }}（100 − 得分率百分值）。</p>
            <router-link class="secondary-button" :to="playback(item)">{{ item.segmentId ? '播放片段' : '观看视频' }}</router-link>
          </article>
        </div>
        <div v-if="data.total > data.pageSize" class="resource-pages">
          <button class="secondary-button" :disabled="data.page === 1" @click="load(data.page - 1)">上一页</button>
          <span>第 {{ data.page }} 页</span>
          <button class="secondary-button" :disabled="data.page * data.pageSize >= data.total" @click="load(data.page + 1)">下一页</button>
        </div>
      </template>
    </section>
  </div>
</template>

<style scoped>
.resource-filters, .resource-card { padding: 20px; }
.mode-buttons, form, .resource-pages { display: flex; flex-wrap: wrap; gap: 12px; align-items: end; }
.mode-buttons { margin-bottom: 16px; }
.mode-buttons [aria-pressed="true"] { border-color: var(--brand); color: var(--brand); }
label { display: grid; gap: 6px; min-width: 0; font-size: 13px; }
input, select { min-width: 0; max-width: 100%; min-height: 38px; padding: 6px 10px; border: 1px solid var(--line); border-radius: 7px; background: white; }
.resource-grid { display: grid; grid-template-columns: repeat(auto-fit, minmax(min(285px, 100%), 1fr)); gap: 16px; }
.resource-card { overflow-wrap: anywhere; }
.resource-card h2 { margin: 8px 0; font-size: 17px; }
.resource-results p, .resource-meta { color: var(--muted); font-size: 13px; line-height: 1.65; }
.resource-card .recommendation { color: var(--brand); }
.resource-pages { margin-top: 16px; }
</style>
