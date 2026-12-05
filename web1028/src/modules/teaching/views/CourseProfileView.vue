<script setup>
import { computed, nextTick, onBeforeUnmount, onMounted, ref, watch } from 'vue'
import { useRoute, useRouter } from 'vue-router'
import AppIcon from '../../../components/AppIcon.vue'
import { teacherSelection } from '../../../auth/session.js'
import StudentHelpDialog from '../../student/components/StudentHelpDialog.vue'
import ProfilePointEvidence from '../components/ProfilePointEvidence.vue'
import ProfileScopeTable from '../components/ProfileScopeTable.vue'
import ProfileSectionStudents from '../components/ProfileSectionStudents.vue'
import { teachingRequest } from '../api.js'
import { dateTime, metricValue, minutes, percent, profileLocation, profileScope, quizTitle, sectionSubmission } from '../courseProfile.js'

const route = useRoute()
const router = useRouter()
const selectionMemory = teacherSelection('course-profile')
const remembered = ref(selectionMemory.read().courseId)
const courses = ref([])
const coursesLoading = ref(true)
const coursesError = ref('')
const profile = ref(null)
const loading = ref(false)
const error = ref('')
const scopeNotice = ref('')
const previousScopes = new Map()
const pageHeading = ref(null)
let requestVersion = 0

const courseId = computed(() => route.params.courseId ||
  (typeof route.query.courseId === 'string' && route.query.courseId) ||
  (courses.value.some(course => course.courseId === remembered.value) ? remembered.value : courses.value[0]?.courseId) || '')
const chapterId = computed(() => route.params.chapterId || '')
const sectionId = computed(() => route.params.sectionId || '')
const level = computed(() => sectionId.value ? 'section' : chapterId.value ? 'chapter' : 'course')
const courseName = computed(() => courses.value.find(course => course.courseId === courseId.value)?.name || '课程画像')
const scope = computed(() => profileScope(profile.value, chapterId.value, sectionId.value))
const current = computed(() => scope.value.current)
const heading = computed(() => level.value === 'course' ? '课程画像' : current.value?.title || (sectionId.value ? '小节画像' : '章画像'))

const chapters = computed(() => profile.value?.chapters || [])
const courseStudents = computed(() => profile.value?.items || [])
const studentNames = computed(() => Object.fromEntries(courseStudents.value.map(student => [student.studentId, student.name])))
const chapterQuizzes = computed(() => Object.fromEntries((profile.value?.quizLearning?.chapters || []).map(row => [row.chapterId, row])))
const sectionQuizzes = computed(() => Object.fromEntries((profile.value?.quizLearning?.sections || []).map(row => [row.sectionId, row])))
const currentQuiz = computed(() => {
  if (sectionId.value) return sectionQuizzes.value[sectionId.value]
  if (chapterId.value) return chapterQuizzes.value[chapterId.value]
  return profile.value?.quizLearning
})
const sectionQuizTitle = computed(() => quizTitle(currentQuiz.value))
const metrics = computed(() => {
  if (!current.value) return []
  const item = current.value
  const submission = currentQuiz.value?.submission
  return [
    { label: '学习参与率', icon: 'users', value: metricValue(item.participation), detail: item.participation?.reason },
    { label: '平均学习进度', icon: 'chart', value: metricValue(item.completion), detail: item.completion?.reason },
    sectionId.value
      ? { label: '平均学习时长', icon: 'calendar', value: metricValue(item.averageDurationMs, minutes), detail: item.averageDurationMs?.reason }
      : { label: '测验覆盖', icon: 'list', value: `${submission?.gradedQuizzes ?? 0} / ${submission?.publishedQuizzes ?? 0}`,
        detail: '有有效成绩的小节测验 / 已发布测验' },
  ]
})
const crumbs = computed(() => {
  if (!chapterId.value) return []
  const entries = [{ label: courseName.value, to: profileLocation(courseId.value, '', '', chapterId.value) }]
  if (sectionId.value) {
    entries.push({ label: scope.value.chapter?.title || '章画像', to: profileLocation(courseId.value, chapterId.value, '', sectionId.value) })
  }
  return entries
})

async function loadCourses() {
  coursesLoading.value = true
  coursesError.value = ''
  try {
    const data = await teachingRequest('/api/teacher/courses')
    courses.value = data.items || []
  } catch (failure) {
    coursesError.value = failure.message
  } finally {
    coursesLoading.value = false
  }
}

async function loadProfile() {
  const turn = ++requestVersion
  const id = courseId.value
  if (profile.value?.courseId !== id) profile.value = null
  error.value = ''
  scopeNotice.value = ''
  loading.value = Boolean(id)
  if (!id) return
  try {
    const data = await teachingRequest('/api/teacher/course-progress?courseId=' + encodeURIComponent(id))
    if (turn !== requestVersion) return
    profile.value = data
    if (previousScopes.has(id) && previousScopes.get(id) !== data.scopeRevision) {
      scopeNotice.value = '课程安排或可用资源已变化，统计已更新。'
    }
    previousScopes.set(id, data.scopeRevision)
    remembered.value = id
    selectionMemory.save({ courseId: id })
  } catch (failure) {
    if (turn === requestVersion) error.value = failure.message
  } finally {
    if (turn === requestVersion) loading.value = false
  }
}

watch(courseId, loadProfile, { immediate: true })
watch([current, () => route.hash], async () => {
  if (!current.value || !route.hash.startsWith('#profile-row-')) return
  await nextTick()
  const link = document.getElementById(route.hash.slice(1))
  link?.focus({ preventScroll: true })
  link?.scrollIntoView({ block: 'center', inline: 'nearest' })
})
watch(() => route.path, async () => {
  await nextTick()
  if (!route.hash) pageHeading.value?.focus({ preventScroll: true })
})
onMounted(loadCourses)
onBeforeUnmount(() => { requestVersion += 1 })
</script>

<template>
  <div class="page-container course-profile-page">
    <nav v-if="crumbs.length" class="profile-breadcrumbs" aria-label="画像层级">
      <ol>
        <li v-for="crumb in crumbs" :key="crumb.to.path">
          <router-link :to="crumb.to">{{ crumb.label }}</router-link><AppIcon name="chevron" :size="14" />
        </li>
        <li aria-current="page">{{ heading }}</li>
      </ol>
    </nav>

    <header class="page-heading profile-heading">
      <div>
        <div class="profile-title">
          <h1 ref="pageHeading" tabindex="-1">{{ heading }}</h1>
          <StudentHelpDialog title="课程画像指标说明">
            <ul class="profile-help-list">
              <li><strong>参与率与时长</strong>以课程当前有效成员为分母，统计当前位置对应范围内的学习记录。</li>
              <li><strong>平均进度</strong>对成员的必学视频完成率取平均，包含尚未开始学习的成员。</li>
              <li><strong>测验覆盖</strong>课程和章按测验数统计，小节按学生人数统计。</li>
              <li><strong>测验得分</strong>每名学生取该测验最近一次有效提交，再对有成绩的小节测验等权平均。知识点关联题得分率低于 60% 时标为薄弱。</li>
            </ul>
          </StudentHelpDialog>
        </div>
        <p v-if="profile && current" class="profile-context">
          <strong v-if="level === 'course'">{{ courseName }}</strong>
          <span><AppIcon name="users" :size="15" />有效成员 {{ profile.studentCount }} 人</span>
          <span><AppIcon name="calendar" :size="15" />统计于 {{ dateTime(profile.computedAt) }}</span>
        </p>
      </div>
      <div class="profile-controls">
        <label v-if="level === 'course' && courses.length" class="profile-course-select">
          <span>课程</span>
          <select :value="courseId" @change="router.replace(profileLocation($event.target.value))">
            <option v-if="!courses.some(course => course.courseId === courseId)" value="" disabled>选择课程</option>
            <option v-for="course in courses" :key="course.courseId" :value="course.courseId">{{ course.name }}</option>
          </select>
        </label>
        <button v-if="courseId" type="button" class="secondary-button" :disabled="loading" @click="loadProfile">刷新</button>
      </div>
    </header>

    <div v-if="coursesError" class="panel profile-status" role="alert">
      {{ coursesError }} <button type="button" class="secondary-button" @click="loadCourses">重试课程列表</button>
    </div>
    <div v-if="error" class="panel profile-status" role="alert">
      {{ error }} <button type="button" class="secondary-button" @click="loadProfile">重试画像</button>
    </div>
    <p v-if="loading || (coursesLoading && !courseId)" class="profile-muted" role="status">正在读取课程画像…</p>
    <p v-else-if="!courseId && !coursesError" class="panel profile-status">暂无可查看的课程。</p>
    <p v-else-if="profile && !current" class="panel profile-status" role="status">该章或小节已不存在，或不属于当前范围。可从上方返回上一级。</p>

    <template v-if="profile && current">
      <p v-if="profile.courseStatus && profile.courseStatus !== 'published'" class="profile-notice">课程尚未发布或已下架，测验提交与必学进度按当前发布状态统计。</p>
      <p v-if="profile.excludedRequiredCount" class="profile-notice">{{ profile.excludedRequiredCount }} 项课程资源因未发布或绑定失效，暂不计入进度。</p>
      <p v-if="scopeNotice" class="profile-notice" role="status">{{ scopeNotice }}</p>

      <dl class="profile-metrics">
        <div v-for="metric in metrics" :key="metric.label" class="panel profile-metric">
          <dt><AppIcon :name="metric.icon" :size="17" />{{ metric.label }}</dt>
          <dd>{{ metric.value }}</dd>
          <dd v-if="metric.detail" class="profile-metric-detail">{{ metric.detail }}</dd>
        </div>
      </dl>

      <template v-if="level !== 'section'">
        <dl class="profile-facts">
          <div><dt>平均学习时长</dt><dd>{{ metricValue(current.averageDurationMs, minutes) }}</dd></div>
          <div><dt>测验得分率</dt><dd>{{ metricValue(currentQuiz?.quiz, undefined, '暂无成绩') }}</dd></div>
          <div v-if="level === 'course'"><dt>完成全部必学项</dt><dd>{{ metricValue(profile.fullyCompletedRate) }}</dd></div>
        </dl>
        <ProfileScopeTable :course-id="courseId" :chapter-id="chapterId"
          :rows="chapterId ? scope.sections : chapters" :quiz-by-id="chapterId ? sectionQuizzes : chapterQuizzes" />
      </template>
      <template v-else>
        <dl v-if="current.activity" class="profile-facts">
          <div><dt>活跃天数</dt><dd>{{ current.activity.activeDays }} 天</dd></div>
          <div><dt>学习会话</dt><dd>{{ current.activity.sessionCount }} 次</dd></div>
          <div><dt>最近活动</dt><dd>{{ dateTime(current.activity.lastActiveAt) }}</dd></div>
        </dl>
        <section class="panel profile-panel profile-quiz" aria-label="本小节测验">
          <div>
            <p class="profile-muted">本小节测验</p>
            <h2><AppIcon name="list" :size="19" />{{ sectionQuizTitle || '暂无已发布测验' }}</h2>
          </div>
          <dl v-if="sectionQuizTitle" class="profile-facts">
            <div><dt>已提交 / 应提交</dt><dd>{{ sectionSubmission(currentQuiz) }}</dd></div>
            <div><dt>平均得分率</dt><dd>{{ metricValue(currentQuiz?.quiz, undefined, '暂无成绩') }}</dd></div>
          </dl>
        </section>
        <ProfileSectionStudents :key="sectionId" :section="current" :quiz="currentQuiz" :course-students="courseStudents" />
      </template>

      <ProfilePointEvidence :key="sectionId || chapterId || courseId"
        :label="level === 'course' ? '课程知识点' : level === 'chapter' ? '本章知识点' : '本小节知识点'"
        :points="currentQuiz?.points || []" :student-names="studentNames" />

      <details v-if="level === 'course' && courseStudents.length" class="panel profile-panel">
        <summary class="profile-disclosure profile-summary">课程学生汇总 · {{ courseStudents.length }} 人</summary>
        <div class="profile-table-scroll">
          <table class="profile-table">
            <thead><tr><th scope="col">学生</th><th scope="col">参与状态</th><th scope="col">有效学习时长</th><th scope="col">必学完成</th>
              <th scope="col">学习进度</th><th scope="col">测验得分率</th><th scope="col">学生画像</th></tr></thead>
            <tbody><tr v-for="student in courseStudents" :key="student.studentId">
              <th scope="row">{{ student.name }}</th>
              <td>{{ student.started ? '已参与' : '未参与' }}</td>
              <td>{{ minutes(student.studyDurationMs) }}</td>
              <td>
                <details v-if="student.completedRequiredItems != null && student.pendingItems?.length">
                  <summary class="profile-disclosure profile-progress-disclosure" :aria-label="`${student.name}必学完成 ${student.completedRequiredItems} / ${student.requiredItemCount}，查看未完成必学视频`">
                    <span>{{ student.completedRequiredItems }} / {{ student.requiredItemCount }}</span>
                  </summary>
                  <p class="profile-muted">未完成必学视频 · {{ student.pendingItems.length }} 项</p>
                  <ul class="profile-evidence-list">
                    <li v-for="item in student.pendingItems" :key="item.sectionId + ':' + item.videoId">{{ item.sectionTitle }} · {{ item.title }}</li>
                  </ul>
                </details>
                <span v-else>{{ student.completedRequiredItems == null ? '暂无必学项' : `${student.completedRequiredItems} / ${student.requiredItemCount}` }}</span>
              </td>
              <td>{{ metricValue(student.completion) }}</td>
              <td>{{ metricValue(student.quiz, percent, '暂无成绩') }}</td>
              <td>
                <router-link class="secondary-button" :to="'/teacher/students/' + encodeURIComponent(student.studentId) + '/portrait'">查看学生画像</router-link>
              </td>
            </tr></tbody>
          </table>
        </div>
      </details>
    </template>
  </div>
</template>

<style src="./course-profile.css"></style>
