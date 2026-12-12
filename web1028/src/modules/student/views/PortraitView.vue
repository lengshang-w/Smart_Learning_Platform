<script setup>
import { computed, ref, watch } from 'vue'
import { useRoute, useRouter } from 'vue-router'
import { learningRequest } from '../learning/api.js'
import { AXES, supportsPortraitDetails } from '../learning/radar.js'
import LearningTarget from '../components/LearningTarget.vue'
import InquiryWorkspace from '../components/InquiryWorkspace.vue'
import PortraitRadar from '../components/PortraitRadar.vue'
import QuizPortraitEvidence from '../components/QuizPortraitEvidence.vue'
import AdvancedPortraitEvidence from '../components/AdvancedPortraitEvidence.vue'
import StudentHelpDialog from '../components/StudentHelpDialog.vue'
import AppIcon from '../../../components/AppIcon.vue'

const props = defineProps({ studentId: { type: String, default: '' }, returnTo: Object })
const readOnly = computed(() => Boolean(props.studentId))
const teacherPath = computed(() => `/teacher/students/${encodeURIComponent(props.studentId)}`)
const teacherApi = computed(() => `/api${teacherPath.value}`)
const route = useRoute(), router = useRouter()
const portrait = ref(null), error = ref(''), busy = ref(false), refresh = ref(0)
const versions = ref(null), historyBusy = ref(false), historyError = ref('')
const inquiryOpen = ref(false)
const views = [{ key: 'overview', label: '概览' }, ...AXES]
const view = computed(() => views.some(item => item.key === route.query.view) ? route.query.view : 'overview')
const snapshotId = computed(() => typeof route.query.snapshotId === 'string' ? route.query.snapshotId : '')
const legacy = computed(() => portrait.value && !supportsPortraitDetails(portrait.value.ruleVersion))
const axes = computed(() => (legacy.value ? portrait.value?.radar || [] : AXES.map(axis =>
  ({ ...axis, ...portrait.value?.radar?.find(item => item.key === axis.key) }))))
const current = computed(() => axes.value.find(item => item.key === view.value))
const videoRef = computed(() => portrait.value?.latestEvidence?.video ?? current.value?.evidenceRefs?.filter(id => !id.startsWith('quiz:')).at(-1))
const quizRef = computed(() => portrait.value?.latestEvidence?.quiz ?? current.value?.evidenceRefs?.filter(id => id.startsWith('quiz:')).at(-1))
const title = computed(() => views.find(item => item.key === view.value)?.label)
const peak = computed(() => Math.max(1, ...(portrait.value?.trend || []).map(day => day.studyDurationMs)))
const date = value => value ? new Date(value).toLocaleString('zh-CN', { hour12: false }) : '暂无记录'
const minutes = value => (Number(value || 0) / 60000).toFixed(1)
const score = item => item?.ready && Number.isFinite(item.value) ? item.value.toFixed(1) + ' / 100' : '待验证'
const dimensionIcons = { knowledge: 'book', quiz: 'list', engagement: 'chart', stability: 'calendar', inquiry: 'edit' }

function hint(item) {
  const value = portrait.value
  if (item.key === 'knowledge' && value.knowledgeSummary) return value.knowledgeSummary.readyPointCount + ' / ' + value.knowledgeSummary.scopeCount + ' 个知识点证据充分'
  if (item.key === 'quiz' && value.quizSummary) return value.quizSummary.tests.length + ' 次有效测验'
  if (item.key === 'engagement') return '今日有效学习 ' + minutes(value.stats.todayDurationMs) + ' 分钟'
  if (item.key === 'stability' && value.stats.activeDays7 != null) return '近 7 个完整日 · ' + value.stats.activeDays7 + ' 天有记录'
  if (item.key === 'inquiry' && value.inquirySummary) return value.inquirySummary.tasks.length + ' 项探究记录'
  return ''
}
function select(key) {
  router.push({ query: { ...route.query, view: key === 'overview' ? undefined : key } })
}
function evidenceLink(eventId) {
  return { path: readOnly.value ? teacherPath.value + '/evidence' : '/student/student-twin/evidence',
    query: { view: view.value, snapshotId: snapshotId.value || undefined, eventId,
      ...(readOnly.value ? { listPage: route.query.page } : {}) } }
}
function rerun() { refresh.value += 1 }
function afterWrite() {
  versions.value = null
  if (snapshotId.value) pickVersion('')
  else rerun()
}
function pickVersion(id) {
  router.push({ query: { ...route.query, snapshotId: id || undefined } })
}
async function readHistory() {
  if (historyBusy.value || versions.value) return
  historyBusy.value = true
  historyError.value = ''
  try { versions.value = (await learningRequest(readOnly.value ? teacherApi.value + '/portrait-history' : '/api/student/portrait-history')).items }
  catch (failure) { historyError.value = failure.message }
  finally { historyBusy.value = false }
}
watch([snapshotId, refresh], async ([id], previous, onCleanup) => {
  let active = true
  onCleanup(() => { active = false })
  if (id !== previous?.[0]) portrait.value = null
  if (id) inquiryOpen.value = false
  busy.value = true
  error.value = ''
  try {
    const path = readOnly.value ? teacherApi.value + '/portrait' : '/api/student/student-twin'
    const result = await learningRequest(path + (id ? '?snapshotId=' + encodeURIComponent(id) : ''))
    if (active) portrait.value = result
  } catch (failure) { if (active) error.value = failure.message }
  finally { if (active) busy.value = false }
}, { immediate: true })
</script>

<template>
  <div class="page-container portrait-page" :class="{ 'teacher-portrait': readOnly }">
    <header class="page-heading">
      <div>
        <div class="portrait-title">
          <h1>{{ readOnly ? (portrait?.studentName ? portrait.studentName + '的学习画像' : '学生学习画像') : '我的学习画像' }}</h1>
          <StudentHelpDialog v-if="portrait" title="画像说明">
            <p>画像 V{{ portrait.version }} · 规则 {{ portrait.ruleVersion }} · 计算于 {{ date(portrait.computedAt) }}</p>
            <p>{{ portrait.scopeLabel }}</p>
            <p>{{ portrait.diagnosis?.text }}</p>
            <p v-if="portrait.risk?.reasons?.length">学习风险待评估 · {{ portrait.risk.reasons.join('；') }}</p>
            <ul v-if="portrait.limitations?.length"><li v-for="item in portrait.limitations" :key="item">{{ item }}</li></ul>
          </StudentHelpDialog>
        </div>
        <p v-if="portrait">{{ snapshotId ? '历史画像' : '当前画像' }} · 证据截至 {{ date(portrait.asOf) }}</p>
      </div>
      <div class="header-actions">
        <router-link v-if="returnTo" class="secondary-button" :to="returnTo">返回学生列表</router-link>
        <router-link class="secondary-button" :to="evidenceLink()">学习证据</router-link>
        <button class="secondary-button" :disabled="busy" @click="rerun">刷新画像</button>
        <details class="history" @toggle="$event.target.open && readHistory()">
          <summary>历史画像</summary>
          <p v-if="historyBusy" role="status">正在读取版本…</p>
          <p v-if="historyError" role="alert">{{ historyError }} <button class="secondary-button" @click="readHistory">重试</button></p>
          <label v-if="versions">画像版本 <select :value="snapshotId" @change="pickVersion($event.target.value)">
            <option value="">当前画像</option>
            <option v-for="item in versions" :key="item.snapshotId" :value="item.snapshotId">V{{ item.version }} · {{ date(item.computedAt) }}</option>
          </select></label>
        </details>
      </div>
    </header>
    <p v-if="error" class="notice" role="alert">{{ error }} <button class="secondary-button" @click="rerun">重试</button> <button class="secondary-button" v-if="snapshotId" @click="pickVersion('')">返回当前画像</button></p>
    <p v-if="busy && !portrait" role="status">正在读取画像…</p>
    <template v-if="portrait">
      <section v-if="legacy" class="panel portrait-panel">
        <h2>旧规则历史快照</h2>
        <p>此版本保留当时的规则与结果，请按本版本的说明理解各项数值。</p>
        <div class="axis-list">
          <div v-for="axis in axes" :key="axis.key" class="axis-row"><strong>{{ axis.label }}</strong><span>{{ score(axis) }}</span><small>{{ axis.reason }}</small></div>
        </div>
      </section>
      <template v-else>
        <nav class="portrait-tabs" aria-label="画像维度">
          <button v-for="item in views" :key="item.key" class="secondary-button" :aria-pressed="item.key === view" @click="select(item.key)">{{ item.label }}</button>
        </nav>
        <section v-if="view === 'overview'" class="panel portrait-panel">
          <h2>学习概览</h2>
          <p>今天有效学习 {{ minutes(portrait.stats.todayDurationMs) }} 分钟 · 累计完成 {{ portrait.stats.completedVideoCount }} 个视频</p>
          <div class="axis-list">
            <button v-for="axis in axes" :key="axis.key" class="axis-row control-row teacher-row" :data-dimension="axis.key" @click="select(axis.key)">
              <span class="axis-name"><AppIcon :name="dimensionIcons[axis.key]" :size="18" /><strong>{{ axis.label }}</strong></span>
              <span class="axis-score" :class="{ 'score-pending': !axis.ready }">{{ score(axis) }}</span>
              <small>{{ hint(axis) }}</small><AppIcon name="chevron" :size="15" />
            </button>
          </div>
          <details open>
            <summary>查看五维图</summary>
            <PortraitRadar :metrics="portrait.radar.map(item => ({ ...item, isDefault: false }))" :version="'V' + portrait.version" :show-defaults="false" />
          </details>
        </section>
        <template v-else>
          <section class="panel portrait-panel">
            <header class="axis-heading"><div><h2>{{ title }}</h2><p>{{ hint(current) }}</p></div><strong class="axis-score" :class="{ 'score-pending': !current?.ready }">{{ score(current) }}</strong></header>
            <LearningTarget v-if="!readOnly && !snapshotId && (view === 'engagement' || view === 'stability')" @changed="afterWrite" />
            <p v-else-if="snapshotId && (view === 'engagement' || view === 'stability')">此版本使用统计当时的学习目标。</p>
            <p v-if="current?.reason">{{ current.reason }}</p>
            <p v-if="current?.windowStart && current?.windowEnd" class="muted">{{ date(current.windowStart) }} 至 {{ date(current.windowEnd) }}</p>
            <template v-if="view === 'engagement' || view === 'stability'">
              <h3>{{ view === 'engagement' ? '近 30 天学习时长' : '近 7 个完整日的学习记录' }}</h3>
              <p v-if="view === 'stability'">有效学习日 {{ portrait.stats.activeDays7 ?? '待验证' }} 天<template v-if="portrait.stats.activeDayThresholdMinutes != null"> · 每天至少 {{ portrait.stats.activeDayThresholdMinutes }} 分钟</template></p>
              <div v-if="view === 'engagement' && portrait.trend?.length" class="trend" aria-hidden="true">
                <span v-for="day in portrait.trend" :key="day.date" :title="day.date + ' · ' + minutes(day.studyDurationMs) + ' 分钟'" :style="{ '--height': day.studyDurationMs ? Math.max(3, day.studyDurationMs / peak * 100) + '%' : '0%' }"></span>
              </div>
              <details v-if="portrait.trend?.length">
                <summary>查看每日学习时长</summary>
                <ul class="detail-list">
                  <li v-for="day in (view === 'stability' ? portrait.trend.slice(-8, -1) : portrait.trend)" :key="day.date">{{ day.date }} · {{ minutes(day.studyDurationMs) }} 分钟</li>
                </ul>
              </details>
              <details v-if="view === 'engagement' && portrait.quizTimeEvidence?.length">
                <summary>测验活动时长依据</summary>
                <p>测验与视频的重叠活动区间合并后计入总时长。</p>
                <ul class="detail-list"><li v-for="item in portrait.quizTimeEvidence" :key="item.attemptId">{{ minutes(item.effectiveMs) }} 分钟 · {{ item.intervalCount }} 个活动区间
                  <router-link v-if="!readOnly" class="secondary-button" :to="{ path: '/student/quiz', query: { attemptId: item.attemptId, from: route.fullPath } }">查看作答</router-link>
                </li></ul>
              </details>
              <p v-if="videoRef || quizRef" class="header-actions">
                <router-link v-if="videoRef" class="secondary-button" :to="evidenceLink(videoRef)">查看视频记录</router-link>
                <router-link v-if="quizRef" class="secondary-button" :to="evidenceLink(quizRef)">查看测验计时</router-link>
              </p>
            </template>
            <p v-if="!readOnly && view === 'inquiry' && !snapshotId"><button class="secondary-button" :aria-expanded="inquiryOpen" @click="inquiryOpen = !inquiryOpen">{{ inquiryOpen ? '收起探究记录' : '填写探究记录' }}</button></p>
          </section>
          <InquiryWorkspace v-if="!readOnly && inquiryOpen && !snapshotId && view === 'inquiry'" @submitted="afterWrite" />
          <QuizPortraitEvidence v-if="view === 'quiz' && portrait.quizSummary" :summary="portrait.quizSummary" :from="route.fullPath" :read-only="readOnly" compact />
          <AdvancedPortraitEvidence v-if="(view === 'knowledge' && portrait.knowledgeSummary) || (view === 'inquiry' && portrait.inquirySummary)"
            :knowledge="view === 'knowledge' ? portrait.knowledgeSummary : undefined" :inquiry="view === 'inquiry' ? portrait.inquirySummary : undefined" :read-only="readOnly" compact />
        </template>
      </template>
    </template>
  </div>
</template>

<style scoped>
.teacher-portrait { --control-accent: var(--teacher-focus); --control-border: var(--teacher-border); }
.teacher-portrait .portrait-tabs [aria-pressed='true'] { --action-background: #f1effd; --action-border: #aaa3e0; }
.teacher-portrait .axis-row:hover { background: var(--teacher-quiet); }
.header-actions { display: flex; gap: 8px; align-items: flex-start; flex-wrap: wrap; }
.portrait-title { display: flex; align-items: flex-start; gap: 6px; }
.portrait-title h1 { margin: 0; }
.page-heading { flex-wrap: wrap; gap: 12px; }
.history { padding: 9px 12px; border: 1px solid var(--line); border-radius: 8px; background: var(--surface); }
.history label { display: grid; gap: 6px; margin-top: 8px; }
.portrait-tabs { display: flex; gap: 6px; overflow-x: auto; padding: 3px 3px 10px; }
.portrait-tabs button { flex-shrink: 0; }
.portrait-panel { padding: 18px 22px; margin: 12px 0; }
h2 { margin: 0; font-size: 1.2rem; }
h3 { font-size: 1rem; }
p, li, label, small { color: var(--muted); font-size: .87rem; }
summary { cursor: pointer; }
.axis-row { display: grid; width: 100%; grid-template-columns: minmax(84px, 1fr) minmax(75px, .75fr) minmax(100px, 2fr) auto; align-items: center; gap: 8px; padding: 12px 4px; border: 0; border-top: 1px solid var(--line); background: none; text-align: left; color: var(--ink); font: inherit; }
button.axis-row { cursor: pointer; }
.axis-name { display: inline-flex; align-items: center; gap: 6px; }
.axis-name svg, .axis-row > svg { color: var(--control-accent); flex-shrink: 0; }
.axis-score { justify-self: start; color: var(--control-accent); font-size: 1rem; font-weight: 700; font-variant-numeric: tabular-nums; }
.score-pending { padding: 3px 8px; border-radius: 999px; background: #eef1f6; color: #48566c; font-size: .8rem; font-weight: 600; }
.axis-heading { display: flex; align-items: flex-start; justify-content: space-between; gap: 16px; }
.axis-heading .axis-score { white-space: nowrap; }
.axis-heading .axis-score:not(.score-pending) { font-size: 1.35rem; }
.trend { display: grid; grid-auto-flow: column; grid-auto-columns: 1fr; gap: 3px; height: 95px; align-items: end; margin: 12px 0; border-bottom: 1px solid var(--line); }
.trend span { height: var(--height); background: var(--brand); border-radius: 3px 3px 0 0; }
.detail-list { max-height: 230px; overflow: auto; }
.portrait-panel p .secondary-button { margin-left: 8px; }
.notice { background: #fff4e6; padding: 10px; border-radius: 8px; }
@media (max-width: 560px) { .axis-row small { grid-row: 2; grid-column: 1 / -1; } .axis-row { grid-template-columns: 1fr auto auto; } }
</style>
