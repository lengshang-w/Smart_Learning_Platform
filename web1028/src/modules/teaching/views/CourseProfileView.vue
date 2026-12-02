<script setup>
import { computed, onMounted, ref } from 'vue'
import { teachingRequest } from '../api.js'
import { teacherSelection } from '../../../auth/session.js'
const selectionMemory = teacherSelection('course-profile')

const courses = ref([])
const courseId = ref('')
const profile = ref(null)
const loading = ref(false), error = ref(''), activeSectionId = ref(''), activeChapterId = ref('')

const pct = value => (value == null ? null : `${(value * 100).toFixed(1)}%`)
const pct100 = value => (value == null ? '—' : `${Number(value).toFixed(1)}%`)
let requestVersion=0
const scopeNotice=ref(''), previousScopes=new Map()
const minutes = ms => (ms == null ? '0' : (ms / 60000).toFixed(1))

async function loadCourses() {
  try {
    const data = await teachingRequest('/api/teacher/courses')
    courses.value = data.items || []
    const remembered = selectionMemory.read().courseId
    courseId.value = courses.value.some(course => course.courseId === remembered) ? remembered : courses.value[0]?.courseId || ''
    selectionMemory.save({ courseId: courseId.value })
  } catch (e) { error.value = e.message }
}
async function loadProfile() {
  if (!courseId.value) { profile.value = null; return }
  const turn=++requestVersion, id=courseId.value
  profile.value=null
  loading.value = true; error.value = ''
  try { const value=await teachingRequest(`/api/teacher/course-progress?courseId=${encodeURIComponent(id)}`); if(turn===requestVersion){profile.value=value;scopeNotice.value=previousScopes.has(id)&&previousScopes.get(id)!==value.scopeRevision?'课程安排或可用资源已变化，统计已更新。':'';previousScopes.set(id,value.scopeRevision)} }
  catch (e) { if(turn===requestVersion) error.value = e.message }
  finally { if(turn===requestVersion) loading.value = false }
}
async function selectCourse(id) {
  activeSectionId.value = ''
  activeChapterId.value = ''
  courseId.value = id
  selectionMemory.save({ courseId: id })
  await loadProfile()
}

const participation = computed(() => profile.value?.participation)
const completion = computed(() => profile.value?.completion)
const averageDuration = computed(() => profile.value?.averageDurationMs)
const chapters = computed(() => profile.value?.chapters || [])
const sections = computed(() => profile.value?.sections || [])
const activeSection = computed(() => sections.value.find(s => s.sectionId === activeSectionId.value) || null)
const activeChapter = computed(() => chapters.value.find(c => c.chapterId === activeChapterId.value) || null)
const chapterTitles = computed(() => Object.fromEntries((profile.value?.chapters || []).map(c => [c.chapterId, c.title])))
const items = computed(() => profile.value?.items || [])
const startedCount = computed(() => items.value.filter(i => i.started).length)
const avgCompleted = computed(() => {
  const nums = items.value.map(i => i.completedRequiredItems).filter(v => v != null)
  return nums.length ? (nums.reduce((a, b) => a + b, 0) / nums.length) : null
})

const quizLearning = computed(() => profile.value?.quizLearning || null)
const quizRate = computed(() => quizLearning.value?.quiz || null)
const submission = computed(() => quizLearning.value?.submission || {})
const coursePoints = computed(() => profile.value?.points || [])
const quizSections = computed(() => Object.fromEntries((quizLearning.value?.sections || []).map(s => [s.sectionId, s])))
const quizChapters = computed(() => Object.fromEntries((quizLearning.value?.chapters || []).map(c => [c.chapterId, c])))
const activeSectionQuiz = computed(() => quizSections.value[activeSectionId.value] || null)
const studentNames = computed(() => Object.fromEntries(items.value.map(i => [i.studentId, i.name])))
const nameOf = id => studentNames.value[id] || id
const sortedPoints = list => [...(list || [])].sort((a, b) => a.percentage - b.percentage)

onMounted(async () => { await loadCourses(); await loadProfile() })
</script>

<template>
  <div class="page-container">
    <div class="page-heading"><div><p class="eyebrow">TEACHER WORKSPACE</p><h1>课程画像</h1><p class="page-description">查看当前成员的参与、时长、进度、测验与知识点薄弱项。</p></div></div>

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
      <p class="sub">课程版本 V{{ profile.courseVersion }} · 当前有效成员 {{ profile.studentCount }} 人 · 有效必学项 {{ profile.requiredItemCount ?? '暂不可用' }} · 统计于 {{ new Date(profile.computedAt).toLocaleString('zh-CN') }}</p>
      <p v-if="profile.excludedRequiredCount" class="sub">{{ profile.excludedRequiredCount }} 项因资源未发布或绑定失效，暂不计入完成进度。</p>
      <p v-if="scopeNotice" role="status">{{ scopeNotice }}</p>

      <div class="metric-grid">
        <section class="panel metric-card">
          <h3>学习参与率</h3>
          <strong>{{ participation.ready ? pct(participation.value) : '—' }}</strong>
          <p>{{ participation.ready ? `${startedCount}/${items.length} 名学生参与` : `不可计算：${participation.reason}` }}</p>
          <small>来源：B 课程名单 + A 学习事件</small>
        </section>
        <section class="panel metric-card">
          <h3>平均学习时长</h3>
          <strong>{{ averageDuration.ready ? minutes(averageDuration.value) + ' 分钟' : '—' }}</strong>
          <p>{{ averageDuration.ready ? `名单学生人均 ${minutes(averageDuration.value)} 分钟` : `不可计算：${averageDuration.reason}` }}</p>
          <small>名单学生总有效学习时长 / 当前有效成员数。</small>
        </section>
        <section class="panel metric-card">
          <h3>平均学习进度</h3>
          <strong>{{ completion.ready ? pct(completion.value) : '—' }}</strong>
          <p>{{ completion.ready ? `人均完成必学项 ${avgCompleted?.toFixed(1) ?? '—'} 项` : `不可计算：${completion.reason}` }}</p>
          <small>当前有效成员个人完成率的算术平均，包含尚未学习的学生。</small>
        </section>
        <section class="panel metric-card">
          <h3>全部完成学生比例</h3>
          <strong>{{ profile.fullyCompletedRate.ready ? pct(profile.fullyCompletedRate.value) : '—' }}</strong>
          <p>{{ profile.fullyCompletedRate.ready ? `${profile.fullyCompletedCount}/${profile.studentCount} 人完成全部必学项` : profile.fullyCompletedRate.reason }}</p>
          <small>主动完成全部有效必学视频的学生占比。</small>
        </section>
      </div>

      <section class="panel detail-panel">
        <div class="section-heading"><h2>测验与知识点</h2><span>得分率 · 提交情况 · 薄弱项（低于 60%）</span></div>
        <div class="metric-grid">
          <section class="panel metric-card">
            <h3>测验得分率</h3>
            <strong>{{ quizRate?.ready ? pct(quizRate.value) : '—' }}</strong>
            <p>{{ quizRate?.ready ? quizRate.reason : `不可计算：${quizRate?.reason || '暂无测验'}` }}</p>
            <small>每份小节测验取已提交学生平均，再对有成绩的小节等权平均。</small>
          </section>
          <section class="panel metric-card">
            <h3>测验提交情况</h3>
            <strong>{{ submission.gradedQuizzes ?? 0 }} / {{ submission.publishedQuizzes ?? 0 }}</strong>
            <p>已有有效成绩的小节测验 / 范围内已发布测验</p>
            <small>未提交学生不计入得分率。</small>
          </section>
        </div>
        <h3 class="sub-title">课程知识点薄弱项</h3>
        <table v-if="sortedPoints(coursePoints).length" class="point-table">
          <thead><tr><th>知识点</th><th>得分率</th><th>判定</th><th>学生数</th><th>作答数</th><th>依据</th></tr></thead>
          <tbody><tr v-for="p in sortedPoints(coursePoints)" :key="p.pointId">
            <td>{{ p.name }}</td><td>{{ pct100(p.percentage) }}</td>
            <td><span :class="['badge', p.weak ? 'badge-weak' : 'badge-ok']">{{ p.weak ? '薄弱' : '达标' }}</span></td>
            <td>{{ p.studentCount }}</td><td>{{ p.answerCount }}</td>
            <td><details><summary>查看</summary><p v-for="e in p.evidence" :key="e.attemptId + e.questionId" class="evidence">{{ nameOf(e.studentId) }} · {{ e.questionTitle }} · {{ e.score }}/{{ e.maxScore }}</p></details></td>
          </tr></tbody>
        </table>
        <p v-else class="sub">暂无测验证据。</p>
      </section>

      <section class="panel detail-panel">
        <div class="section-heading"><h2>章级明细</h2><span>{{ chapters.length }} 章</span></div>
        <div class="table-scroll">
          <table v-if="chapters.length"><thead><tr><th>章</th><th>必学项</th><th>参与率</th><th>平均时长</th><th>平均进度</th><th>测验得分率</th><th>提交</th><th></th></tr></thead><tbody><tr v-for="ch in chapters" :key="ch.chapterId"><td>{{ ch.title }}</td><td>{{ ch.requiredItemCount ?? '—' }}</td><td>{{ ch.participation.ready ? pct(ch.participation.value) : '—' }}</td><td>{{ ch.averageDurationMs.ready ? minutes(ch.averageDurationMs.value) + ' 分钟' : '—' }}</td><td>{{ ch.completion.ready ? pct(ch.completion.value) : '—' }}</td><td>{{ ch.quiz?.ready ? pct(ch.quiz.value) : '—' }}</td><td>{{ quizChapters[ch.chapterId]?.submission?.gradedQuizzes ?? 0 }}/{{ quizChapters[ch.chapterId]?.submission?.publishedQuizzes ?? 0 }}</td><td><button class="text-link" @click="activeChapterId = ch.chapterId">查看知识点</button></td></tr></tbody></table>
          <p v-else class="sub">暂无章级数据。</p>
        </div>
      </section>

      <section v-if="activeChapter" class="panel detail-panel">
        <div class="section-heading"><h2>{{ activeChapter.title }} · 知识点薄弱项</h2><button class="text-link" @click="activeChapterId = ''">收起</button></div>
        <table v-if="sortedPoints(quizChapters[activeChapter.chapterId]?.points || []).length" class="point-table">
          <thead><tr><th>知识点</th><th>得分率</th><th>判定</th><th>学生数</th><th>作答数</th><th>依据</th></tr></thead>
          <tbody><tr v-for="p in sortedPoints(quizChapters[activeChapter.chapterId]?.points || [])" :key="p.pointId">
            <td>{{ p.name }}</td><td>{{ pct100(p.percentage) }}</td>
            <td><span :class="['badge', p.weak ? 'badge-weak' : 'badge-ok']">{{ p.weak ? '薄弱' : '达标' }}</span></td>
            <td>{{ p.studentCount }}</td><td>{{ p.answerCount }}</td>
            <td><details><summary>查看</summary><p v-for="e in p.evidence" :key="e.attemptId + e.questionId" class="evidence">{{ nameOf(e.studentId) }} · {{ e.questionTitle }} · {{ e.score }}/{{ e.maxScore }}</p></details></td>
          </tr></tbody>
        </table>
        <p v-else class="sub">暂无测验证据。</p>
      </section>

      <section class="panel detail-panel">
        <div class="section-heading"><h2>小节级明细</h2><span>{{ sections.length }} 小节</span></div>
        <div class="table-scroll">
          <table v-if="sections.length"><thead><tr><th>章</th><th>小节</th><th>必学项</th><th>参与率</th><th>平均时长</th><th>平均进度</th><th>测验得分率</th><th>提交</th><th></th></tr></thead><tbody><tr v-for="s in sections" :key="s.sectionId"><td>{{ chapterTitles[s.chapterId] || '—' }}</td><td>{{ s.title }}</td><td>{{ s.requiredItemCount ?? '—' }}</td><td>{{ s.participation.ready ? pct(s.participation.value) : '—' }}</td><td>{{ s.averageDurationMs.ready ? minutes(s.averageDurationMs.value) + ' 分钟' : '—' }}</td><td>{{ s.completion.ready ? pct(s.completion.value) : '—' }}</td><td>{{ s.quiz?.ready ? pct(s.quiz.value) : '—' }}</td><td>{{ quizSections[s.sectionId]?.submittedStudents ?? 0 }}/{{ quizSections[s.sectionId]?.expectedStudents ?? profile.studentCount }}</td><td><button class="text-link" @click="activeSectionId = s.sectionId">查看学生明细</button></td></tr></tbody></table>
          <p v-else class="sub">暂无小节级数据。</p>
        </div>
      </section>

      <section v-if="activeSection" class="panel detail-panel">
        <div class="section-heading"><h2>{{ activeSection.title }} · 学生明细</h2><span>{{ (activeSection.students || []).length }} 人</span></div>
        <p class="sub">学习活跃：{{ activeSection.activity?.activeDays ?? 0 }} 天 · 最近 {{ activeSection.activity?.lastActiveAt ? new Date(activeSection.activity.lastActiveAt).toLocaleString('zh-CN') : '—' }} · {{ activeSection.activity?.sessionCount ?? 0 }} 次会话</p>
        <div class="table-scroll">
          <table v-if="activeSection.students?.length"><thead><tr><th>学生</th><th>是否参与</th><th>有效时长（分钟）</th><th>近 7 日（分钟）</th><th>必学完成</th><th>个人进度</th></tr></thead><tbody>
            <tr v-for="s in activeSection.students" :key="s.studentId"><td>{{ s.name }}<small class="student-id">{{ s.studentId }}</small></td><td>{{ s.started ? '是' : '否' }}</td><td>{{ minutes(s.studyDurationMs) }}</td><td>{{ minutes(s.recent7DurationMs) }}</td><td>{{ s.completedRequiredItems ?? '—' }}/{{ s.requiredItemCount ?? '—' }}</td><td>{{ s.completion.ready ? pct(s.completion.value) : '不可计算' }}</td></tr>
          </tbody></table>
          <p v-else class="sub">暂无学生明细。</p>
        </div>

        <h3 class="sub-title">测验：{{ activeSectionQuiz?.quiz?.ready ? pct(activeSectionQuiz.quiz.value) : '暂无有效成绩' }} · 提交 {{ activeSectionQuiz?.submittedStudents ?? 0 }}/{{ activeSectionQuiz?.expectedStudents ?? profile.studentCount }}</h3>
        <table v-if="activeSectionQuiz?.students?.length" class="point-table">
          <thead><tr><th>学生</th><th>提交时间</th><th>得分</th><th>满分</th><th>得分率</th></tr></thead>
          <tbody><tr v-for="r in activeSectionQuiz.students" :key="r.attemptId">
            <td>{{ nameOf(r.studentId) }}</td><td>{{ new Date(r.submittedAt).toLocaleString('zh-CN') }}</td>
            <td>{{ r.score }}</td><td>{{ r.maxScore }}</td><td>{{ pct(r.rate) }}</td>
          </tr></tbody>
        </table>
        <p v-else class="sub">暂无测验成绩。</p>
        <p v-if="activeSectionQuiz?.missingStudentIds?.length" class="sub">未提交：{{ activeSectionQuiz.missingStudentIds.map(nameOf).join('、') }}</p>

        <h3 class="sub-title">小节知识点薄弱项</h3>
        <table v-if="sortedPoints(activeSectionQuiz?.points || []).length" class="point-table">
          <thead><tr><th>知识点</th><th>得分率</th><th>判定</th><th>学生数</th><th>作答数</th><th>依据</th></tr></thead>
          <tbody><tr v-for="p in sortedPoints(activeSectionQuiz?.points || [])" :key="p.pointId">
            <td>{{ p.name }}</td><td>{{ pct100(p.percentage) }}</td>
            <td><span :class="['badge', p.weak ? 'badge-weak' : 'badge-ok']">{{ p.weak ? '薄弱' : '达标' }}</span></td>
            <td>{{ p.studentCount }}</td><td>{{ p.answerCount }}</td>
            <td><details><summary>查看</summary><p v-for="e in p.evidence" :key="e.attemptId + e.questionId" class="evidence">{{ nameOf(e.studentId) }} · {{ e.questionTitle }} · {{ e.score }}/{{ e.maxScore }}</p></details></td>
          </tr></tbody>
        </table>
        <p v-else class="sub">暂无测验证据。</p>
      </section>

      <section class="panel detail-panel">
        <div class="section-heading"><h2>学生明细</h2><span>{{ items.length }} 名学生</span></div>
        <p class="sub">参与与完成依据真实学习事件计算；测验成绩取自最新有效提交。</p>
        <div class="table-scroll">
          <table v-if="items.length"><thead><tr><th>学生</th><th>已开始学习</th><th>有效时长（分钟）</th><th>完成必学项</th><th>个人进度</th><th>测验得分率</th><th>学习依据</th></tr></thead><tbody><tr v-for="i in items" :key="i.studentId"><td>{{ i.name }}<small class="student-id">{{ i.studentId }}</small></td><td>{{ i.started ? '是' : '否' }}</td><td>{{ minutes(i.studyDurationMs) }}</td><td>{{ i.completedRequiredItems ?? '—' }}/{{ i.requiredItemCount ?? '—' }}</td><td>{{ i.completion.ready ? pct(i.completion.value) : '不可计算' }}</td><td>{{ i.quiz?.ready ? pct(i.quiz.value) : '—' }}</td><td><details v-if="i.pendingItems.length"><summary>剩余 {{ i.pendingItems.length }} 项</summary><p v-for="p in i.pendingItems" :key="p.sectionId+':'+p.videoId">{{ p.sectionTitle }} · {{ p.title }}</p></details><router-link :to="`/teacher/students/${encodeURIComponent(i.studentId)}/portrait`">查看画像与证据</router-link></td></tr></tbody></table>
          <p v-else class="sub">暂无学生明细。配置课程名单并让学生从课程小节学习后生成。</p>
        </div>
      </section>
    </template>
    <p v-else-if="!loading" class="status">请选择课程查看画像。</p>
  </div>
</template>

<style scoped>
.student-id{display:block;color:var(--muted);font-size:10px;overflow-wrap:anywhere}summary{cursor:pointer}
.course-bar { padding: 16px 20px; display: flex; gap: 16px; align-items: flex-end; margin-bottom: 18px; }
.course-bar label { font-size: 13px; display: grid; gap: 8px; }
.course-bar select { padding: 9px 12px; border: 1px solid var(--line); border-radius: 8px; font: inherit; min-width: 200px; background: white; color: var(--ink); }
.metric-grid { display: grid; grid-template-columns: repeat(auto-fit, minmax(200px, 1fr)); gap: 14px; }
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
.sub-title { font-size: 14px; margin: 18px 0 10px; }
.table-scroll { overflow: auto; }
table { width: 100%; border-collapse: collapse; font-size: 13px; min-width: 620px; }
th, td { padding: 12px; text-align: left; border-bottom: 1px solid var(--line); }
th { color: var(--muted); font-weight: 500; }
.point-table { margin-top: 10px; }
.badge { display: inline-block; padding: 2px 8px; border-radius: 999px; font-size: 12px; }
.badge-weak { background: #fdecea; color: #b03a2e; }
.badge-ok { background: #e8f5e9; color: #1b5e20; }
.evidence { font-size: 12px; color: var(--muted); margin: 4px 0; }
.status, .status-error { font-size: 13px; margin: 10px 0; }
.status { color: var(--muted); }
.status-error { color: #c0392b; }
@media (max-width: 900px) { .metric-grid { grid-template-columns: 1fr; } }
</style>
