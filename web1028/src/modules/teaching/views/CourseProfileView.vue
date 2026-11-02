<script setup>
import { computed, onMounted, ref } from 'vue'
import { teachingRequest } from '../api.js'

const courses = ref([])
const courseId = ref('')
const profile = ref(null)
const loading = ref(false), error = ref('')

const pct = value => (value == null ? null : `${(value * 100).toFixed(0)}%`)
const minutes = ms => (ms == null ? '0' : (ms / 60000).toFixed(1))

async function loadCourses() {
  try {
    const data = await teachingRequest('/api/teacher/courses')
    courses.value = data.items || []
    if (!courseId.value && courses.value.length) courseId.value = courses.value[0].courseId
  } catch (e) { error.value = e.message }
}
async function loadProfile() {
  if (!courseId.value) { profile.value = null; return }
  loading.value = true; error.value = ''
  try { profile.value = await teachingRequest(`/api/teacher/course-progress?courseId=${encodeURIComponent(courseId.value)}`) }
  catch (e) { error.value = e.message }
  finally { loading.value = false }
}
async function selectCourse(id) { courseId.value = id; await loadProfile() }

const participation = computed(() => profile.value?.participation)
const completion = computed(() => profile.value?.completion)
const quiz = computed(() => profile.value?.quiz)
const items = computed(() => profile.value?.items || [])
const startedCount = computed(() => items.value.filter(i => i.started).length)
const avgCompleted = computed(() => {
  const nums = items.value.map(i => i.completedRequiredItems).filter(v => v != null)
  return nums.length ? (nums.reduce((a, b) => a + b, 0) / nums.length) : null
})

onMounted(async () => { await loadCourses(); await loadProfile() })
</script>

<template>
  <div class="page-container">
    <div class="page-heading"><div><p class="eyebrow">TEACHER WORKSPACE</p><h1>课程画像</h1><p class="page-description">聚合课程学习情况：参与率、进度与测验表现；缺失输入如实显示，不补零。</p></div></div>

    <section class="panel course-bar">
      <label>课程
        <select v-model="courseId" @change="selectCourse(courseId)">
          <option value="" disabled>选择课程</option>
          <option v-for="c in courses" :key="c.courseId" :value="c.courseId">{{ c.name }}</option>
        </select>
      </label>
      <button class="secondary-button" :disabled="loading" @click="loadProfile">刷新</button>
    </section>

    <p v-if="error" role="alert" class="status-error">{{ error }}</p>
    <p v-if="loading" role="status" class="status">正在读取课程画像…</p>

    <template v-if="profile">
      <div class="metric-grid">
        <section class="panel metric-card">
          <h3>学习参与率</h3>
          <strong>{{ participation.ready ? pct(participation.value) : '—' }}</strong>
          <p>{{ participation.ready ? `${startedCount}/${items.length} 名学生参与` : `不可计算：${participation.reason}` }}</p>
          <small>来源：B 课程名单 + A 学习事件</small>
        </section>
        <section class="panel metric-card">
          <h3>课程学习进度</h3>
          <strong>{{ completion.ready ? pct(completion.value) : '—' }}</strong>
          <p>{{ completion.ready ? `人均完成必学项 ${avgCompleted?.toFixed(1) ?? '—'} 项` : `不可计算：${completion.reason}` }}</p>
          <small>来源：B 必学项 + A 完成记录</small>
        </section>
        <section class="panel metric-card">
          <h3>测验表现</h3>
          <strong>{{ quiz.ready ? pct(quiz.value) : '—' }}</strong>
          <p>不可计算：{{ quiz.reason }}</p>
          <small>来源：B 测验定义 + A 判分（本周暂缓）</small>
        </section>
      </div>

      <section class="panel detail-panel">
        <div class="section-heading"><h2>学生明细</h2><span>{{ items.length }} 名学生</span></div>
        <p class="sub">参与与完成依据真实学习事件计算；测验本周暂缓，不编造成绩。</p>
        <div class="table-scroll">
          <table v-if="items.length"><thead><tr><th>学生</th><th>已开始学习</th><th>学习视频数</th><th>有效时长（分钟）</th><th>完成必学项</th></tr></thead><tbody><tr v-for="i in items" :key="i.studentId"><td>{{ i.studentId }}</td><td>{{ i.started ? '是' : '否' }}</td><td>{{ i.videoCount }}</td><td>{{ minutes(i.studyDurationMs) }}</td><td>{{ i.completedRequiredItems ?? '—' }}</td></tr></tbody></table>
          <p v-else class="sub">暂无学生明细。配置课程名单并让学生从课程小节学习后生成。</p>
        </div>
      </section>
    </template>
    <p v-else-if="!loading" class="status">请选择课程查看画像。</p>
  </div>
</template>

<style scoped>
.course-bar { padding: 16px 20px; display: flex; gap: 16px; align-items: flex-end; margin-bottom: 18px; }
.course-bar label { font-size: 13px; display: grid; gap: 8px; }
.course-bar select { padding: 9px 12px; border: 1px solid var(--line); border-radius: 8px; font: inherit; min-width: 200px; background: white; color: var(--ink); }
.metric-grid { display: grid; grid-template-columns: repeat(3, minmax(0, 1fr)); gap: 14px; }
.metric-card { padding: 22px; }
.metric-card h3 { font-size: 14px; font-weight: 500; color: var(--muted); margin: 0 0 14px; }
.metric-card strong { font-size: 30px; display: block; }
.metric-card p { font-size: 13px; color: var(--ink); margin: 10px 0 6px; line-height: 1.6; }
.metric-card small { font-size: 11px; color: var(--muted); }
.detail-panel { padding: 22px; margin-top: 18px; }
.section-heading { display: flex; align-items: center; justify-content: space-between; }
.section-heading h2 { font-size: 16px; }
.section-heading span { font-size: 12px; color: var(--muted); }
.sub { font-size: 12px; color: var(--muted); margin: 8px 0 14px; }
.table-scroll { overflow: auto; }
table { width: 100%; border-collapse: collapse; font-size: 13px; min-width: 620px; }
th, td { padding: 12px; text-align: left; border-bottom: 1px solid var(--line); }
th { color: var(--muted); font-weight: 500; }
.status, .status-error { font-size: 13px; margin: 10px 0; }
.status { color: var(--muted); }
.status-error { color: #c0392b; }
@media (max-width: 900px) { .metric-grid { grid-template-columns: 1fr; } }
</style>
