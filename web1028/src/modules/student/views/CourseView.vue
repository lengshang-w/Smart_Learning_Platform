<script setup>
import { computed, onMounted, ref } from 'vue'
import { useRouter, useRoute } from 'vue-router'
import { teachingRequest } from '../../teaching/api.js'
import { learningRequest } from '../learning/api.js'
import { playbackLocation } from '../playback/api.js'
import { formatTime } from '../playback/controller.js'
import { fromStudentPage, courseLocation } from '../learning/navigation.js'
import { useTaskQuiz } from '../learning-plan/taskActions.js'
import { downloadDocument, formatBytes } from '../../resources/documents.js'

const router = useRouter(), route = useRoute()
const courseId = String(route.params.courseId)
const base = '/api/student/courses/' + encodeURIComponent(courseId)
const course = ref(null), tree = ref(null), progress = ref(null), recent = ref([])
const quizzes = ref([]), busy = ref(false), error = ref(''), quizLoadError = ref(''), progressError = ref('')
const downloading = ref(''), documentError = ref(''), leaving = ref(false), leaveError = ref('')
const { openQuiz, starting, quizError } = useTaskQuiz()
const sections = computed(() => (tree.value?.chapters || []).flatMap(chapter => chapter.sections.map(section => ({ chapter, section }))))
const last = computed(() => recent.value.find(item => !item.completed && sections.value.some(({ section }) =>
  section.sectionId === item.sectionId && section.videos.some(video => video.videoId === item.videoId))))
const selected = computed(() => sections.value.find(({ section }) => section.sectionId === route.query.sectionId)
  || sections.value.find(({ section }) => section.sectionId === last.value?.sectionId) || sections.value[0])
const sectionQuizzes = computed(() => quizzes.value.filter(quiz => quiz.sectionId === selected.value?.section.sectionId))
const pending = computed(() => progress.value?.pendingItems?.[0])
const sectionReturn = sectionId => router.resolve(courseLocation(courseId, sectionId)).fullPath

async function load() {
  busy.value = true
  error.value = ''
  try {
    const list = await teachingRequest('/api/student/courses')
    course.value = list.items.find(item => item.courseId === courseId) || null
    if (course.value?.status !== 'published') return
    const [treeResult, progressResult, quizResult] = await Promise.allSettled([
      teachingRequest(base + '/tree'),
      teachingRequest(base + '/progress'),
      teachingRequest(base + '/quizzes'),
    ])
    if (treeResult.status === 'rejected') throw treeResult.reason
    tree.value = treeResult.value
    progress.value = progressResult.status === 'fulfilled' ? progressResult.value : null
    progressError.value = progressResult.status === 'rejected' ? progressResult.reason.message : ''
    quizzes.value = quizResult.status === 'fulfilled' ? quizResult.value.items : []
    quizLoadError.value = quizResult.status === 'rejected' ? quizResult.reason.message : ''
  } catch (failure) { error.value = failure.message }
  finally { busy.value = false }
}

async function leave() {
  if (leaving.value || !window.confirm('确定退出课程？学习记录会保留，重新加入需要教师批准。')) return
  leaving.value = true
  leaveError.value = ''
  try {
    await teachingRequest(base + '/leave', { method: 'POST', body: { revision: course.value.membershipRevision } })
    await router.replace('/student/course-content')
  } catch (failure) { leaveError.value = failure.message }
  finally { leaving.value = false }
}

async function downloadPdf(section, item) {
  downloading.value = item.documentId
  documentError.value = ''
  try { await downloadDocument(base + '/sections/' + encodeURIComponent(section.sectionId) + '/documents/' + encodeURIComponent(item.documentId) + '/download') }
  catch (failure) { documentError.value = failure.message }
  finally { downloading.value = '' }
}

function watchVideo(video, chapterId, sectionId) {
  const location = playbackLocation({ videoId: video.videoId, source: 'course', courseId, chapterId, sectionId })
  return fromStudentPage(location, sectionReturn(sectionId))
}
function quizResult(attemptId, sectionId) {
  return fromStudentPage({ path: '/student/quiz', query: { attemptId } }, sectionReturn(sectionId))
}
function completed(section, video) {
  return progress.value?.completedItems?.some(item => item.sectionId === section.sectionId && item.videoId === video.videoId)
}
function quizLabel(quiz) {
  if (quiz.resumable) return '继续作答'
  if (!quiz.questionCount) return '尚未配置题目'
  if (!quiz.ready) return '待解锁'
  return quiz.attempts.some(attempt => attempt.status === 'submitted') ? '再次作答' : '开始作答'
}
onMounted(() => {
  load()
  learningRequest('/api/student/home').then(result => {
    recent.value = (result.recent || []).filter(item => item.source === 'course' && item.courseId === courseId)
  }).catch(() => {})
})
</script>

<template>
  <div class="page-container">
    <header class="page-heading course-heading">
      <div>
        <router-link class="text-link" to="/student/course-content">我的课程</router-link>
        <h1>{{ course?.name || '课程课件' }}</h1>
        <p v-if="course?.teacher">{{ course.teacher }}</p>
        <p v-if="progress?.completion?.ready">必学视频 {{ progress.completedRequiredItems }} / {{ progress.requiredItemCount }} · 有效学习 {{ (progress.studyDurationMs / 60000).toFixed(1) }} 分钟</p>
      </div>
      <div v-if="course" class="course-actions">
        <router-link v-if="last" :to="watchVideo(last, last.chapterId, last.sectionId)" class="primary-button">继续本课程</router-link>
        <router-link v-else-if="pending" :to="watchVideo(pending, pending.chapterId, pending.sectionId)" class="primary-button">继续本课程</router-link>
        <details>
          <summary>课程操作</summary>
          <button class="secondary-button danger-button" :disabled="leaving" @click="leave">退出课程</button>
        </details>
      </div>
    </header>
    <p v-if="leaveError" role="alert">{{ leaveError }}</p>
    <p v-if="error" role="alert">{{ error }} <button class="secondary-button" @click="load">重试</button></p>
    <p v-else-if="busy" role="status">正在读取课件…</p>
    <section v-else-if="!course" class="panel course-state"><h2>课程未加入或已不可用</h2><router-link class="secondary-button" to="/student/discover-courses">发现课程 →</router-link></section>
    <section v-else-if="!tree" class="panel course-state"><h2>课程暂未开放学习</h2></section>
    <section v-else class="course-material">
      <h2>课件</h2>
      <p v-if="progressError" role="alert">课程进度暂不可用。{{ progressError }} <button class="secondary-button" @click="load">重试</button></p>
      <p v-if="!selected" class="panel course-state">课程暂无已发布小节。</p>
      <div v-else class="course-layout">
        <nav class="panel chapter-nav" aria-label="章节目录">
          <h3>章节目录</h3>
          <details v-for="chapter in tree.chapters" :key="chapter.chapterId" :open="chapter.chapterId === selected.chapter.chapterId">
            <summary>{{ chapter.title }}</summary>
            <router-link class="control-row" v-for="section in chapter.sections" :key="section.sectionId" :to="courseLocation(courseId, section.sectionId)"
              :class="{ selected: selected.section.sectionId === section.sectionId }"
              :aria-current="selected.section.sectionId === section.sectionId ? 'location' : undefined">{{ section.title }}</router-link>
            <p v-if="!chapter.sections.length">暂无已发布小节</p>
          </details>
        </nav>
        <section class="panel lesson" :aria-label="selected.section.title">
          <h3>{{ selected.section.title }}</h3>
          <h4>视频</h4>
          <p v-if="!selected.section.videos.length">本小节暂无视频。</p>
          <article v-for="video in selected.section.videos" :key="video.videoId">
            <div><strong>{{ video.title }}</strong><p>{{ video.required ? '必学' : '选学' }} · {{ formatTime(video.durationMs) }}<template v-if="completed(selected.section, video)"> · 已完成</template></p></div>
            <router-link class="secondary-button" :to="watchVideo(video, selected.chapter.chapterId, selected.section.sectionId)">观看</router-link>
          </article>
          <template v-if="selected.section.documents?.length">
            <h4>文档</h4>
            <article v-for="item in selected.section.documents" :key="item.documentId">
              <div><strong>{{ item.title }}</strong><p>{{ formatBytes(item.sizeBytes) }}</p></div>
              <button class="secondary-button" :disabled="!!downloading" :aria-label="'下载文档：' + item.title" @click="downloadPdf(selected.section, item)">{{ downloading === item.documentId ? '获取中…' : '下载' }}</button>
            </article>
            <p v-if="documentError" role="alert">{{ documentError }}</p>
          </template>
          <h4>小节测验</h4>
          <p v-if="quizLoadError || quizError" role="alert">{{ quizLoadError || quizError }} <button class="secondary-button" v-if="quizLoadError" @click="load">重试</button></p>
          <p v-if="!quizLoadError && !sectionQuizzes.length">本小节暂无测验。</p>
          <section v-for="quiz in sectionQuizzes" :key="quiz.quizId" class="quiz">
            <article>
              <div><strong>{{ quiz.title }}</strong><p>{{ quiz.questionCount }} 题 · 满分 {{ quiz.totalMaxScore }}</p>
                <p v-if="quiz.unlock && !quiz.unlock.unlocked && !quiz.resumable">解锁需要完成本小节视频 · 已完成 {{ quiz.unlock.completedVideos }} / {{ quiz.unlock.videoCount }}</p>
              </div>
              <button class="secondary-button" :disabled="starting || !quiz.ready" @click="openQuiz(quiz.quizId, sectionReturn(selected.section.sectionId))">{{ quizLabel(quiz) }}</button>
            </article>
            <details v-if="quiz.attempts.length">
              <summary>作答记录（{{ quiz.attempts.length }}）</summary>
              <p v-for="record in quiz.attempts" :key="record.attemptId">
                <router-link class="secondary-button" v-if="record.status === 'submitted' || record.validity === 'valid'" :to="quizResult(record.attemptId, selected.section.sectionId)">{{ record.status === 'submitted' ? '查看结果 ' + record.totalScore + ' / ' + record.totalMaxScore : '继续未提交作答' }}</router-link>
                <span v-else>旧成员关系下未提交作答，已失效</span>
                · {{ new Date(record.submittedAt || record.startedAt).toLocaleString('zh-CN') }}
              </p>
            </details>
          </section>
        </section>
      </div>
    </section>
  </div>
</template>

<style scoped>
.course-heading { align-items: flex-start; gap: 12px; flex-wrap: wrap; }
.course-heading h1 { margin: 8px 0; }
.course-heading .primary-button { color: white; }
.course-actions { display: flex; align-items: center; gap: 12px; flex-wrap: wrap; }
.course-actions details { padding: 8px; }
.course-state, .chapter-nav, .lesson { padding: 20px; }
.course-layout { display: grid; grid-template-columns: minmax(190px, 1fr) minmax(0, 3fr); gap: 16px; align-items: start; }
.chapter-nav h3, .lesson h3 { margin: 0 0 12px; }
.chapter-nav details { border-top: 1px solid var(--line); padding: 8px 0; }
summary { cursor: pointer; }
.chapter-nav a { display: block; padding: 8px; margin: 3px 0; border-radius: 6px; overflow-wrap: anywhere; }
.chapter-nav .selected { border-inline-start: 2px solid var(--control-accent); }
.lesson h4 { margin: 18px 0 7px; font-size: .9rem; }
article { display: flex; justify-content: space-between; align-items: center; flex-wrap: wrap; gap: 10px; border-top: 1px solid var(--line); padding: 10px 0; }
p { color: var(--muted); font-size: .83rem; margin: 5px 0; }
strong, h1 { overflow-wrap: anywhere; }
.quiz details { font-size: .85rem; }
@media (max-width: 700px) { .course-layout { grid-template-columns: 1fr; } .chapter-nav { max-height: 240px; overflow: auto; } }
</style>
