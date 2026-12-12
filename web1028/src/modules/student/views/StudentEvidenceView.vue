<script setup>
import { computed, nextTick, ref, watch } from 'vue'
import { useRoute, useRouter } from 'vue-router'
import { learningRequest } from '../learning/api.js'
import { formatTime } from '../playback/controller.js'

const props = defineProps({ studentId: { type: String, default: '' } })
const route = useRoute(), router = useRouter()
const teacherPath = computed(() => props.studentId ? `/teacher/students/${encodeURIComponent(props.studentId)}` : '')
const evidenceApi = computed(() => teacherPath.value ? `/api${teacherPath.value}/evidence` : '/api/student/evidence')
const list = ref(null), detail = ref(null), listError = ref(''), detailError = ref('')
const detailPanel = ref(null)
const busy = ref(false), detailBusy = ref(false), retry = ref(0), retryDetail = ref(0)
const pageSize = 10
const requestedPage = computed(() => Number(route.query.page))
const page = computed(() => Number.isSafeInteger(requestedPage.value) && requestedPage.value > 0 ? Math.min(requestedPage.value, 1000000) : 1)
const eventId = computed(() => typeof route.query.eventId === 'string' ? route.query.eventId : '')
const back = computed(() => ({ path: teacherPath.value ? teacherPath.value + '/portrait' : '/student/student-twin',
  query: { view: route.query.view, snapshotId: route.query.snapshotId, ...(teacherPath.value ? { page: route.query.listPage } : {}) } }))
const labels = { heartbeat: '有效观看', checkpoint: '位置保存', complete: '主动完成' }
const date = value => new Date(value).toLocaleString('zh-CN', { hour12: false })
const change = query => router.push({ query: { ...route.query, ...query } })
watch([page, retry], async ([value], previous, onCleanup) => {
  let active = true
  onCleanup(() => { active = false })
  busy.value = true
  listError.value = ''
  if (value !== previous?.[0]) list.value = null
  try {
    const result = await learningRequest(evidenceApi.value + '?page=' + value + '&pageSize=' + pageSize)
    if (active) list.value = result
  } catch (failure) { if (active) listError.value = failure.message }
  finally { if (active) busy.value = false }
}, { immediate: true })
watch([eventId, retryDetail], async ([id], previous, onCleanup) => {
  let active = true
  onCleanup(() => { active = false })
  detail.value = null
  detailError.value = ''
  detailBusy.value = Boolean(id)
  if (!id) return
  await nextTick()
  if (!active) return
  detailPanel.value?.focus({ preventScroll: true })
  detailPanel.value?.scrollIntoView({ block: 'nearest' })
  try {
    const result = await learningRequest(evidenceApi.value + '/' + encodeURIComponent(id))
    if (active) detail.value = result
  } catch (failure) { if (active) detailError.value = failure.message }
  finally { if (active) detailBusy.value = false }
}, { immediate: true })
</script>

<template>
  <div class="page-container">
    <header class="page-heading">
      <div><h1>学习证据</h1><p>{{ detail?.kind === 'quiz' ? '测验计时详情' : '视频学习记录' }}<template v-if="route.query.snapshotId"> · 从历史画像进入</template></p></div>
      <router-link class="secondary-button" :to="back">返回学习画像</router-link>
    </header>
    <section v-if="eventId" ref="detailPanel" tabindex="-1" class="panel record" aria-labelledby="evidence-detail-title" :aria-busy="detailBusy">
      <header class="record-heading"><h2 id="evidence-detail-title">证据详情</h2><button class="secondary-button" @click="change({ eventId: undefined })">关闭详情</button></header>
      <p v-if="detailBusy" role="status">正在读取记录…</p>
      <p v-if="detailError" role="alert">{{ detailError }} <button class="secondary-button" @click="retryDetail++">重试</button></p>
      <template v-if="detail?.kind === 'quiz'">
        <h3>{{ detail.title }}</h3>
        <p>本段有效作答时长 {{ (detail.observedDurationMs / 1000).toFixed(1) }} 秒</p>
        <p v-for="range in detail.activeRanges" :key="range.startAt">{{ date(range.startAt) }} – {{ date(range.endAt) }}</p>
        <p>这里只展示一次计时区间，整份测验的有效用时由多个区间去重汇总。</p>
      </template>
      <template v-else-if="detail">
        <h3>{{ detail.title }}</h3>
        <p>{{ labels[detail.kind] || detail.kind }} · {{ date(detail.occurredAt) }} · {{ detail.source === 'course' ? '课程学习' : '独立视频学习' }}</p>
        <p>播放位置 {{ formatTime(detail.positionMs) }} · 本条有效时长 {{ (detail.observedDurationMs / 1000).toFixed(1) }} 秒</p>
        <p v-if="detail.completionFact">已记录本视频完成<template v-if="detail.points?.length"> · 关联知识点掌握待验证</template></p>
        <ul v-if="detail.completionFact && detail.points?.length"><li v-for="point in detail.points" :key="point.id">{{ point.name }}</li></ul>
        <details v-if="detail.activeRanges?.length">
          <summary>查看有效观看区间</summary>
          <p v-for="range in detail.activeRanges" :key="range.startAt">{{ date(range.startAt) }} – {{ date(range.endAt) }}</p>
          <p>{{ detail.note }}</p>
        </details>
      </template>
    </section>
    <section class="panel record" :aria-busy="busy">
      <header class="record-heading"><h2>视频活动记录</h2><span v-if="list">{{ list.total }} 条</span></header>
      <p v-if="listError" role="alert">{{ listError }} <button class="secondary-button" @click="retry++">重试</button></p>
      <p v-else-if="busy" role="status">正在读取列表…</p>
      <p v-else-if="!list?.items.length">这一页暂无学习记录。</p>
      <div v-if="list?.items.length" class="table-scroll">
        <table>
          <thead><tr><th>视频</th><th>行为</th><th>时间</th><th>本条有效时长</th><th>操作</th></tr></thead>
          <tbody><tr v-for="item in list.items" :key="item.eventId">
            <td>{{ item.title }}</td><td>{{ labels[item.kind] || item.kind }}</td><td>{{ date(item.occurredAt) }}</td><td>{{ (item.observedDurationMs / 1000).toFixed(1) }} 秒</td>
            <td><button class="secondary-button" :aria-label="'查看证据：' + item.title" @click="change({ eventId: item.eventId })">查看证据</button></td>
          </tr></tbody>
        </table>
      </div>
      <nav v-if="list && (list.total > pageSize || page > 1)" class="pagination" aria-label="证据分页">
        <button class="secondary-button" :disabled="page <= 1 || busy" @click="change({ page: String(page - 1), eventId: undefined })">上一页</button>
        <span>第 {{ page }} 页 / 共 {{ Math.ceil(list.total / pageSize) }} 页</span>
        <button class="secondary-button" :disabled="page * pageSize >= list.total || busy" @click="change({ page: String(page + 1), eventId: undefined })">下一页</button>
      </nav>
    </section>
  </div>
</template>

<style scoped>
.record { margin-bottom: 16px; padding: 18px 20px; }
.record-heading, .pagination { display: flex; align-items: center; justify-content: space-between; gap: 8px; }
h2 { margin: 0 0 8px; font-size: 1.15rem; }
p, span, td, th, li { color: var(--muted); font-size: .85rem; }
.table-scroll { overflow: auto; }
table { min-width: 540px; width: 100%; border-collapse: collapse; }
td, th { padding: 9px; text-align: left; border-bottom: 1px solid var(--line); }
.pagination { justify-content: flex-end; margin-top: 12px; }
summary { cursor: pointer; }
</style>
