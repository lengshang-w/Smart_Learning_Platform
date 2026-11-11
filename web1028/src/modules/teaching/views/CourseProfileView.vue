<script setup>
import { computed, onMounted, ref } from 'vue'
import { teachingRequest } from '../api.js'

const courses = ref([])
const courseId = ref('')
const profile = ref(null)
const loading = ref(false), error = ref('')
const activeChapterId = ref('')
const activeSectionId = ref('')

const pct = value => (value == null ? '—' : `${(value * 100).toFixed(1)}%`)
const minutes = ms => (ms == null ? '—' : (ms / 60000).toFixed(1))
const metricPct = m => (m && m.ready ? pct(m.value) : '—')
const metricMin = m => (m && m.ready ? `${minutes(m.value)} 分钟` : '—')
const metricReason = m => (m && !m.ready ? m.reason : '')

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
async function selectCourse(id) {
  courseId.value = id; profile.value = null; activeChapterId.value = ''; activeSectionId.value = ''
  await loadProfile()
}

const chapters = computed(() => profile.value?.chapters || [])
const sections = computed(() => profile.value?.sections || [])
const weakPoints = computed(() => profile.value?.knowledgeWeakPoints || [])
const activeChapter = computed(() => chapters.value.find(c => c.chapterId === activeChapterId.value) || null)
const chapterSections = computed(() => sections.value.filter(s => s.chapterId === activeChapterId.value))
const activeSection = computed(() => sections.value.find(s => s.sectionId === activeSectionId.value) || null)
const sectionStudents = computed(() => activeSection.value?.students || [])
const activity = computed(() => activeSection.value?.activity || {})

function openChapter(id) {
  activeChapterId.value = id
  const first = sections.value.find(s => s.chapterId === id)
  activeSectionId.value = first ? first.sectionId : ''
}
function quizCoverageText(m) {
  if (!m || !m.ready) return '—'
  return `${(m.value * 100).toFixed(0)}%`
}

onMounted(async () => { await loadCourses(); await loadProfile() })
</script>

<template>
  <div class="page-container">
    <div class="page-heading"><div><p class="eyebrow">TEACHER WORKSPACE</p><h1>课程画像</h1><p class="page-description">课程看章概览，小节看内部详情：参与、活跃、进度、测验得分与测验参与。</p></div></div>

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
          <strong>{{ metricPct(profile.participation) }}</strong>
          <p>{{ profile.participation?.ready ? `${profile.items.filter(i => i.started).length}/${profile.items.length} 名学生参与` : `不可计算：${metricReason(profile.participation)}` }}</p>
        </section>
        <section class="panel metric-card">
          <h3>平均学习时长</h3>
          <strong>{{ metricMin(profile.averageDurationMs) }}</strong>
          <p>累积 · 近 7 日 {{ metricMin(profile.recent7AverageDurationMs) }}</p>
        </section>
        <section class="panel metric-card">
          <h3>学习进度</h3>
          <strong>{{ metricPct(profile.completion) }}</strong>
          <p>必学项人均完成率</p>
        </section>
        <section class="panel metric-card">
          <h3>测验得分率</h3>
          <strong>{{ metricPct(profile.quizScoreRate) }}</strong>
          <p>{{ profile.quizScoreRate?.ready ? '按每生每测验最新有效提交计算' : `不可计算：${metricReason(profile.quizScoreRate)}` }}</p>
        </section>
        <section class="panel metric-card">
          <h3>测验提交情况</h3>
          <strong>{{ quizCoverageText(profile.quizCoverage) }}</strong>
          <p>{{ profile.quizPublishedCount || 0 }} 份已发布测验，{{ profile.quizScoredCount || 0 }} 份已有成绩</p>
        </section>
      </div>

      <section class="panel detail-panel">
        <div class="section-heading"><h2>章级概览</h2><span>{{ chapters.length }} 章</span></div>
        <p class="sub">课程页只展示章级指标；点击“查看小节”进入该章的小节内部详情。</p>
        <div class="table-scroll">
          <table v-if="chapters.length"><thead><tr><th>章</th><th>参与率</th><th>平均时长（累积 / 近 7 日）</th><th>学习进度</th><th>测验得分率</th><th>测验提交</th><th></th></tr></thead><tbody>
            <tr v-for="ch in chapters" :key="ch.chapterId">
              <td>{{ ch.title }}</td>
              <td>{{ metricPct(ch.participation) }}</td>
              <td>{{ metricMin(ch.averageDurationMs) }} / {{ metricMin(ch.recent7DurationMs) }}</td>
              <td>{{ metricPct(ch.completion) }}</td>
              <td>{{ metricPct(ch.quizScoreRate) }}</td>
              <td>{{ quizCoverageText(ch.quizCoverage) }}</td>
              <td><button class="text-link" @click="openChapter(ch.chapterId)">查看小节</button></td>
            </tr>
          </tbody></table>
          <p v-else class="sub">暂无章级数据。</p>
        </div>
      </section>

      <section v-if="activeChapter" class="panel detail-panel">
        <div class="section-heading"><h2>{{ activeChapter.title }} · 小节详情</h2><span>{{ chapterSections.length }} 小节</span></div>
        <div class="section-selector">
          <label>小节
            <select v-model="activeSectionId">
              <option v-for="s in chapterSections" :key="s.sectionId" :value="s.sectionId">{{ s.title }}</option>
            </select>
          </label>
        </div>
        <template v-if="activeSection">
          <div class="metric-grid">
            <section class="panel metric-card"><h3>学习参与率</h3><strong>{{ metricPct(activeSection.participation) }}</strong><p>学习参与详情见学生明细</p></section>
            <section class="panel metric-card"><h3>平均学习时长</h3><strong>{{ metricMin(activeSection.averageDurationMs) }}</strong><p>近 7 日 {{ metricMin(activeSection.recent7DurationMs) }}</p></section>
            <section class="panel metric-card"><h3>学习进度</h3><strong>{{ metricPct(activeSection.completion) }}</strong><p>本小节必学项人均完成率</p></section>
            <section class="panel metric-card"><h3>测验得分率</h3><strong>{{ metricPct(activeSection.quizScoreRate) }}</strong><p>本小节测验</p></section>
            <section class="panel metric-card"><h3>学习活跃</h3><strong>{{ activity.activeDays }} 天</strong><p>最近活跃 {{ activity.lastActiveAt ? new Date(activity.lastActiveAt).toLocaleString('zh-CN') : '—' }} · {{ activity.sessionCount }} 次会话</p></section>
          </div>

          <div class="section-heading"><h2>学生参与 / 进度 / 测验</h2><span>{{ sectionStudents.length }} 人</span></div>
          <div class="table-scroll">
            <table v-if="sectionStudents.length"><thead><tr><th>学生</th><th>已开始</th><th>有效时长（分钟）</th><th>完成必学项</th><th>测验得分率</th></tr></thead><tbody>
              <tr v-for="s in sectionStudents" :key="s.studentId">
                <td>{{ s.name }}<small class="student-id">{{ s.studentId }}</small></td>
                <td>{{ s.started ? '是' : '否' }}</td>
                <td>{{ minutes(s.studyDurationMs) }}</td>
                <td>{{ metricPct(s.completion) }}</td>
                <td>{{ metricPct(s.quizScoreRate) }}</td>
              </tr>
            </tbody></table>
            <p v-else class="sub">暂无学生明细。</p>
          </div>

          <div class="section-heading"><h2>测验参与情况</h2><span>{{ activeSection.quizScoredCount ?? 0 }}/{{ activeSection.quizPublishedCount ?? 0 }} 份测验有成绩</span></div>
          <p class="sub">提交人数 {{ activeSection.quizScoredCount ?? 0 }} / 名单 {{ activeSection.rosterCount ?? sectionStudents.length }}；得分率 {{ metricPct(activeSection.quizScoreRate) }}。</p>
        </template>
      </section>

      <section class="panel detail-panel">
        <div class="section-heading"><h2>知识点薄弱项</h2><span>{{ weakPoints.length }} 个知识点</span></div>
        <p class="sub">按知识点下逐题得分率等权平均，升序排列；低于阈值的知识点视为薄弱。</p>
        <div class="table-scroll">
          <table v-if="weakPoints.length"><thead><tr><th>知识点</th><th>题目得分率</th><th>覆盖题数</th></tr></thead><tbody>
            <tr v-for="p in weakPoints" :key="p.pointId"><td>{{ p.name }}</td><td>{{ pct(p.scoreRate) }}</td><td>{{ p.questionCount }}</td></tr>
          </tbody></table>
          <p v-else class="sub">暂无有效测验成绩。</p>
        </div>
      </section>
    </template>
    <p v-else-if="!loading" class="status">请选择课程查看画像。</p>
  </div>
</template>

<style scoped>
.student-id{display:block;color:var(--muted);font-size:10px;overflow-wrap:anywhere}
.course-bar{padding:16px 20px;display:flex;gap:16px;align-items:flex-end;margin-bottom:18px}
.course-bar label{font-size:13px;display:grid;gap:8px}
.course-bar select{padding:9px 12px;border:1px solid var(--line);border-radius:8px;font:inherit;min-width:200px;background:white;color:var(--ink)}
.metric-grid{display:grid;grid-template-columns:repeat(auto-fit,minmax(190px,1fr));gap:14px}
.metric-card{padding:20px}
.metric-card h3{font-size:13px;font-weight:500;color:var(--muted);margin:0 0 12px}
.metric-card strong{font-size:26px;display:block}
.metric-card p{font-size:12px;color:var(--ink);margin:8px 0 0;line-height:1.6}
.detail-panel{padding:22px;margin-top:18px}
.section-heading{display:flex;align-items:center;justify-content:space-between}
.section-heading h2{font-size:16px}
.section-heading span{font-size:12px;color:var(--muted)}
.sub{font-size:12px;color:var(--muted);margin:8px 0 14px}
.table-scroll{overflow:auto}
table{width:100%;border-collapse:collapse;font-size:13px;min-width:640px}
th,td{padding:11px;text-align:left;border-bottom:1px solid var(--line)}
th{color:var(--muted);font-weight:500}
.section-selector{margin:8px 0 16px}
.section-selector label{font-size:13px;display:grid;gap:8px;max-width:320px}
.section-selector select{padding:9px 12px;border:1px solid var(--line);border-radius:8px;font:inherit;background:white;color:var(--ink)}
.status,.status-error{font-size:13px;margin:10px 0}
.status{color:var(--muted)}
.status-error{color:#c0392b}
</style>
