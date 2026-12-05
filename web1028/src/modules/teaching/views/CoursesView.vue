<script setup>
import { computed, onMounted, ref, nextTick } from 'vue'
import { useRoute, useRouter } from 'vue-router'
import { teachingRequest } from '../api.js'
import AppIcon from '../../../components/AppIcon.vue'
import CourseMembers from '../components/CourseMembers.vue'
import CourseStageGoals from '../components/CourseStageGoals.vue'
import VideoResourcePicker from '../../resources/components/VideoResourcePicker.vue'
import SectionDocuments from '../../resources/components/SectionDocuments.vue'
import { teacherSelection } from '../../../auth/session.js'
const selectionMemory = teacherSelection('courses')

const TABS = ['课程资源绑定', '班级与学生', '阶段目标']
const route = useRoute()
const router = useRouter()
const uncategorized = 'uncategorized'

const courses = ref([])
const categoryId = ref('')
const courseId = ref('')
const tree = ref(null)
const sectionId = ref('')
const tab = ref(TABS[0])
const loading = ref(false), error = ref('')
const actionBusy = ref(false), actionError = ref('')
const pickerOpen = ref(false)
const pointsDialog = ref(null), publishedPoints = ref(null)
const editor = ref(null), editTitleInput = ref(null), chapterTitleInput = ref(null)
const editable = computed(() => tree.value && tree.value.status !== 'published')
let treeRequest = 0

// create forms
const newName = ref(''), showNewCourse = ref(false), courseNameInput = ref(null), categories = ref([])
const courseCategory = course => course.categoryId || uncategorized
const hasUncategorized = computed(() => courses.value.some(course => !course.categoryId))
const categoryCourses = computed(() => courses.value.filter(course => courseCategory(course) === categoryId.value))
const canCreateCourse = computed(() => categories.value.some(category => category.categoryId === categoryId.value))
const newChapterTitle = ref(''), newSectionTitle = ref(''), sectionChapterId = ref('')
const showNewChapter = ref(false), showNewSection = ref(false)

// roster tab

const selectedSection = computed(() => {
  if (!tree.value || !sectionId.value) return null
  for (const chapter of tree.value.chapters) for (const section of chapter.sections) if (section.sectionId === sectionId.value) return section
  return null
})
const videoMeta = id => selectedSection.value?.videoDetails?.[id]
const videoTitle = id => videoMeta(id)?.title || id
const formatTime = ms => (ms == null ? '--:--' : `${String(Math.floor(ms / 60000)).padStart(2, '0')}:${String(Math.floor(ms / 1000) % 60).padStart(2, '0')}`)
const statusLabel = { draft: '草稿', published: '已发布', closed: '已下架' }

async function loadCourses() {
  const data = await teachingRequest('/api/teacher/courses')
  courses.value = data.items || []
  if (courseId.value) await loadTree()
}
async function loadTree() {
  const request = ++treeRequest
  const id = courseId.value
  if (!id) return
  error.value = ''
  try {
    const result = await teachingRequest(`/api/teacher/courses/${encodeURIComponent(id)}/tree`)
    if (request === treeRequest) {
      tree.value = result
      if (!result.chapters.some(chapter => chapter.sections.some(section => section.sectionId === sectionId.value))) sectionId.value = ''
      selectionMemory.save({ categoryId: categoryId.value, courseId: id, sectionId: sectionId.value })
    }
  } catch (e) {
    if (request === treeRequest) {
      error.value = e.message
      if ([403, 404].includes(e.status)) {
        courseId.value = ''; sectionId.value = ''
        selectionMemory.save({ categoryId: categoryId.value })
      }
    }
  }
}
function selectCategory(id) {
  categoryId.value = id
  selectCourse('')
}
async function selectCourse(id, section = '', syncQuery = true) {
  courseId.value = id; sectionId.value = section; tree.value = null
  ++treeRequest
  selectionMemory.save({ categoryId: categoryId.value, courseId: id, sectionId: section })
  error.value = ''; actionError.value = ''; editor.value = null; pickerOpen.value = false
  tab.value = TABS[0]
  newName.value = ''; showNewCourse.value = false
  newChapterTitle.value = ''; newSectionTitle.value = ''; sectionChapterId.value = ''
  showNewChapter.value = false; showNewSection.value = false
  if (syncQuery) await router.replace({ query: { ...route.query, categoryId: categoryId.value || undefined, courseId: id || undefined, sectionId: section || undefined } })
  await loadTree()
}
function selectSection(id) {
  sectionId.value = id; actionError.value = ''
  selectionMemory.save({ categoryId: categoryId.value, courseId: courseId.value, sectionId: id })
  router.replace({ query: { ...route.query, categoryId: categoryId.value || undefined, courseId: courseId.value || undefined, sectionId: id || undefined } })
}
async function openNewCourse() {
  showNewCourse.value = true
  actionError.value = ''
  await nextTick()
  courseNameInput.value?.focus()
}
async function createCourse() {
  const name = newName.value.trim()
  if (!name || !canCreateCourse.value || actionBusy.value) return
  actionBusy.value = true; actionError.value = ''
  try {
    const course = await teachingRequest('/api/teacher/courses', { method: 'POST', body: { name, categoryId: categoryId.value } })
    courses.value = [...courses.value, course]
    await selectCourse(course.courseId)
  } catch (e) { actionError.value = e.message } finally { actionBusy.value = false }
}
async function createChapter() {
  const title = newChapterTitle.value.trim()
  if (!title) return
  actionBusy.value = true; actionError.value = ''
  try {
    const chapter = await teachingRequest(`/api/teacher/courses/${courseId.value}/chapters`, { method: 'POST', body: { title, sortOrder: Math.max(0, ...(tree.value?.chapters || []).map(w => w.sortOrder)) + 1 } })
    newChapterTitle.value = ''; showNewChapter.value = false
    await loadTree()
  } catch (e) { actionError.value = e.message } finally { actionBusy.value = false }
}
async function createSection() {
  const title = newSectionTitle.value.trim()
  if (!title || !sectionChapterId.value) return
  actionBusy.value = true; actionError.value = ''
  try {
    const chapter = tree.value.chapters.find(w => w.chapterId === sectionChapterId.value)
    const sortOrder = Math.max(0, ...(chapter?.sections || []).map(s => s.sortOrder)) + 1
    await teachingRequest(`/api/teacher/courses/${courseId.value}/sections`, { method: 'POST', body: { chapterId: sectionChapterId.value, title, sortOrder } })
    newSectionTitle.value = ''; showNewSection.value = false
    await loadTree()
  } catch (e) { actionError.value = e.message } finally { actionBusy.value = false }
}
function uploadToSection() {
  const chapter = tree.value.chapters.find(item => item.chapterId === selectedSection.value.chapterId)
  router.push({ path: '/teacher/video-intake', query: {
    categoryId: tree.value.categoryId, courseId: courseId.value, sectionId: sectionId.value,
    courseName: tree.value.name, chapterTitle: chapter.title, sectionTitle: selectedSection.value.title,
  } })
}
function openPicker() { pickerOpen.value = true }
async function receiveVideo(video) {
  if (!selectedSection.value || selectedSection.value.videoIds.includes(video.videoId)) return
  const videoIds = [...selectedSection.value.videoIds, video.videoId]
  await saveVideos(videoIds)
}
async function removeVideo(videoId) {
  if (!selectedSection.value) return
  const videoIds = selectedSection.value.videoIds.filter(id => id !== videoId)
  await saveVideos(videoIds)
}
async function saveVideos(videoIds) {
  actionBusy.value = true; actionError.value = ''
  try {
    await teachingRequest(`/api/teacher/sections/${sectionId.value}/videos`, { method: 'PUT', body: { videoIds } })
    await loadTree()
  } catch (e) { actionError.value = e.message } finally { actionBusy.value = false }
}
async function toggleRequired(videoId) {
  if (!selectedSection.value) return
  const required = selectedSection.value.requiredVideoIds.includes(videoId)
    ? selectedSection.value.requiredVideoIds.filter(id => id !== videoId)
    : [...selectedSection.value.requiredVideoIds, videoId]
  actionBusy.value = true; actionError.value = ''
  try {
    await teachingRequest(`/api/teacher/sections/${sectionId.value}/required-items`, { method: 'PUT', body: { requiredVideoIds: required } })
    await loadTree()
  } catch (e) { actionError.value = e.message } finally { actionBusy.value = false }
}
async function viewPublishedPoints(videoId) {
  const course = encodeURIComponent(courseId.value)
  const video = encodeURIComponent(videoId)
  publishedPoints.value = { title: videoTitle(videoId), loading: true, points: [], reason: '' }
  const detail = publishedPoints.value
  await nextTick()
  pointsDialog.value.showModal()
  try {
    const result = await teachingRequest(`/api/teacher/videos/${video}/points?courseId=${course}`)
    detail.points = result.points
    detail.reason = result.reason
  } catch (error) {
    detail.reason = error.message
  } finally {
    detail.loading = false
  }
}

async function editItem(kind, item) {
  editor.value = { kind, id: kind === 'course' ? item.courseId : kind === 'chapter' ? item.chapterId : item.sectionId,
    title: item.name || item.title, sortOrder: item.sortOrder }
  await nextTick()
  editTitleInput.value?.focus()
}
async function toggleChapterForm() {
  showNewChapter.value = !showNewChapter.value
  await nextTick()
  chapterTitleInput.value?.focus()
}
async function toggleSectionForm(chapterId) {
  showNewSection.value = sectionChapterId.value !== chapterId || !showNewSection.value
  if (sectionChapterId.value !== chapterId) newSectionTitle.value = ''
  sectionChapterId.value = chapterId
  await nextTick()
  if (showNewSection.value) document.getElementById('new-section-title')?.focus()
}
async function saveEdit() {
  const e = editor.value
  if (!e?.title.trim()) return
  actionBusy.value = true; actionError.value = ''
  try {
    const path = e.kind === 'course' ? `courses/${e.id}` : `${e.kind === 'chapter' ? 'chapters' : 'sections'}/${e.id}`
    const body = e.kind === 'course' ? { name: e.title.trim() } : { title: e.title.trim(), sortOrder: Number(e.sortOrder) }
    await teachingRequest(`/api/teacher/${path}`, { method: 'PATCH', body })
    editor.value = null
    await loadCourses()
  } catch (e) { actionError.value = e.message } finally { actionBusy.value = false }
}
async function changeCoursePublication() {
  actionBusy.value = true; actionError.value = ''
  try {
    await teachingRequest(`/api/teacher/courses/${courseId.value}/${editable.value ? 'publish' : 'unpublish'}`, { method: 'POST' })
    await loadCourses()
  } catch (e) { actionError.value = e.message } finally { actionBusy.value = false }
}

onMounted(async () => {
  loading.value = true
  try {
    const [data] = await Promise.all([teachingRequest('/api/teacher/course-categories'), loadCourses()])
    categories.value = data.items || []
    const requested = courses.value.find(course => course.courseId === route.query.courseId)
    if (requested) {
      categoryId.value = courseCategory(requested)
      await selectCourse(requested.courseId, typeof route.query.sectionId === 'string' ? route.query.sectionId : '', false)
    } else if (route.query.courseId) {
      selectionMemory.save({})
      error.value = '未找到可管理的课程，请重新选择。'
    } else {
      const remembered = selectionMemory.read()
      categoryId.value = selectionMemory.category(route.query,
        [...categories.value, ...(hasUncategorized.value ? [{ categoryId: uncategorized }] : [])])
      const savedCourse = courses.value.find(course => course.courseId === remembered.courseId && courseCategory(course) === categoryId.value)
      await selectCourse(savedCourse?.courseId || '', savedCourse ? remembered.sectionId : '', false)
    }
  } catch (e) { error.value = e.message }
  finally { loading.value = false }
})
</script>

<template>
  <div class="page-container">
    <header class="page-heading"><h1>课程组织</h1></header>

    <section class="panel course-bar">
      <div class="course-selectors">
        <label>课程类别
          <select :value="categoryId" :disabled="loading || actionBusy" @change="selectCategory($event.target.value)">
            <option value="">{{ loading ? '正在加载课程类别…' : '请选择课程类别' }}</option>
            <option v-for="category in categories" :key="category.categoryId" :value="category.categoryId">{{ category.name }}</option>
            <option v-if="hasUncategorized" :value="uncategorized">未归类课程</option>
          </select>
        </label>
        <label>已有课程
          <select :value="courseId" :disabled="!categoryId || loading || actionBusy" @change="selectCourse($event.target.value)">
            <option value="">选择已有课程</option>
            <option v-for="course in categoryCourses" :key="course.courseId" :value="course.courseId">{{ course.name }}</option>
          </select>
        </label>
        <button type="button" class="secondary-button" :aria-expanded="showNewCourse"
          :disabled="!canCreateCourse || loading || actionBusy || showNewCourse" @click="openNewCourse">新建课程</button>
      </div>
      <p v-if="categoryId && !categoryCourses.length && !showNewCourse" class="sub">此类别暂无已有课程。</p>
      <form v-if="showNewCourse" class="new-course" @submit.prevent="createCourse">
        <label>课程名称<input ref="courseNameInput" v-model="newName" placeholder="输入课程名称" maxlength="128" required /></label>
        <button class="primary-button" type="submit" :disabled="!newName.trim() || actionBusy">创建课程</button>
        <button class="secondary-button" type="button" :disabled="actionBusy" @click="showNewCourse = false; newName = ''">取消</button>
      </form>
    </section>

    <p v-if="actionError" role="alert" class="status-error">{{ actionError }}</p>
    <p v-if="error" role="alert" class="status-error">{{ error }}</p>
    <template v-if="tree && !showNewCourse">
      <section class="panel course-publication">
        <div><h2>{{ tree.name }} <span class="badge" :class="tree.status">{{ statusLabel[tree.status] }}</span></h2>
          <p>课程版本 V{{ tree.publishedVersion }} · {{ editable ? '发布时将校验全部小节。' : '目录和资源可在下架后编辑，测验可直接维护。' }}</p></div>
        <button v-if="editable" class="secondary-button" :disabled="actionBusy" @click="editItem('course', tree)">编辑课程名称</button>
        <button :class="editable ? 'primary-button' : 'secondary-button'" :disabled="actionBusy" @click="changeCoursePublication">{{ editable ? '发布课程' : '下架课程并编辑' }}</button>
      </section>
      <form v-if="editor" class="panel edit-form" @submit.prevent="saveEdit"><label>{{ editor.kind === 'course' ? '课程名称' : editor.kind === 'chapter' ? '章标题' : '小节标题' }}<input ref="editTitleInput" v-model="editor.title" required maxlength="128" /></label><label v-if="editor.kind !== 'course'">排序位置<input v-model.number="editor.sortOrder" type="number" min="1" step="1" required /></label><span v-if="editor.kind !== 'course'" class="sub">与现有位置重复时交换顺序。</span><button class="primary-button" :disabled="actionBusy">保存修改</button><button type="button" class="tertiary-button" @click="editor = null">取消</button></form>

      <div class="teacher-tabs course-tabs" role="tablist" aria-label="课程组织功能">
        <button v-for="t in TABS" :key="t" type="button" role="tab" :aria-selected="tab === t" @click="tab = t">{{ t }}</button>
      </div>

      <!-- 课程资源绑定 -->
      <div v-if="tab === '课程资源绑定'" class="binding-layout">
        <section class="panel tree-panel">
          <div class="section-heading"><h2>课程目录</h2><button v-if="editable" class="secondary-button" :aria-expanded="showNewChapter" @click="toggleChapterForm">添加章</button></div>
          <div v-if="editable && showNewChapter" class="inline-add"><input ref="chapterTitleInput" v-model="newChapterTitle" aria-label="章标题" placeholder="如第 1 章" maxlength="128" @keyup.enter="createChapter" /><button class="primary-button" :disabled="!newChapterTitle.trim() || actionBusy" @click="createChapter">添加</button></div>
          <ul class="tree">
            <li v-for="chapter in tree.chapters" :key="chapter.chapterId" class="chapter">
              <div class="chapter-head"><AppIcon name="layers" :size="16" /><strong>{{ chapter.title }}</strong><button v-if="editable" class="tertiary-button" @click="editItem('chapter', chapter)">编辑</button><button v-if="editable" class="tertiary-button" :aria-expanded="showNewSection && sectionChapterId === chapter.chapterId" @click="toggleSectionForm(chapter.chapterId)">添加小节</button></div>
              <div v-if="editable && showNewSection && sectionChapterId === chapter.chapterId" class="inline-add"><input id="new-section-title" v-model="newSectionTitle" aria-label="小节标题" placeholder="小节标题" maxlength="128" @keyup.enter="createSection" /><button class="primary-button" :disabled="!newSectionTitle.trim() || actionBusy" @click="createSection">添加</button></div>
              <ul>
                <li v-for="section in chapter.sections" :key="section.sectionId">
                  <button class="teacher-row section-row" :class="{ selected: sectionId === section.sectionId }" :aria-current="sectionId === section.sectionId ? 'location' : undefined" @click="selectSection(section.sectionId)">
                    <AppIcon name="book" :size="15" /><span>{{ section.title }}</span>
                    <small class="badge" :class="section.status">{{ statusLabel[section.status] }}</small>
                  </button>
                </li>
              </ul>
            </li>
          </ul>
        </section>

        <section class="panel binding-panel">
          <template v-if="selectedSection">
            <header class="section-heading binding-heading"><div><h2>{{ selectedSection.title }} <span class="badge" :class="selectedSection.status">{{ statusLabel[selectedSection.status] }}</span></h2><p v-if="selectedSection.publishedVersion" class="sub">发布版本 V{{ selectedSection.publishedVersion }}</p></div>
              <button v-if="editable" class="secondary-button" @click="editItem('section', selectedSection)">编辑标题与排序</button>
            </header>
            <div class="binding-toolbar video-toolbar"><h3><AppIcon name="video" :size="16" />视频资源</h3><div class="teacher-actions">
              <button class="secondary-button" :disabled="actionBusy || !editable || !tree.categoryId" @click="uploadToSection">上传视频</button>
              <button class="secondary-button" :disabled="actionBusy || !editable" @click="openPicker">选择已有视频</button>
            </div></div>
            <p v-if="!editable" class="sub">课程下架后可调整视频。</p>
            <p v-else-if="!tree.categoryId" class="sub">课程归入类别后可从小节上传视频。</p>
            <p v-if="!selectedSection.videoIds.length" class="empty-hint video-empty">尚未绑定视频。</p>
            <ul v-else class="video-list">
              <li v-for="videoId in selectedSection.videoIds" :key="videoId">
                <div class="video-info"><strong>{{ videoTitle(videoId) }}</strong><small>{{ formatTime(videoMeta(videoId)?.durationMs) }}</small></div>
                <label class="required-toggle"><input type="checkbox" :checked="selectedSection.requiredVideoIds.includes(videoId)" :disabled="actionBusy || !editable" @change="toggleRequired(videoId)" />{{ selectedSection.requiredVideoIds.includes(videoId) ? '必学' : '选学' }}</label>
                <div class="teacher-actions"><button class="secondary-button" @click="viewPublishedPoints(videoId)">查看知识点</button>
                  <button class="tertiary-button danger" :disabled="actionBusy || !editable" @click="removeVideo(videoId)">移除</button></div>
              </li>
            </ul>
            <SectionDocuments :key="selectedSection.sectionId" :course-id="courseId" :section-id="selectedSection.sectionId"
              :category-id="tree.categoryId || ''" :documents="selectedSection.documents || []" :editable="editable" :refresh="loadTree" />
            <div class="binding-toolbar"><h3><AppIcon name="list" :size="16" />测验资源</h3>
              <router-link class="secondary-button" :to="{ path: `/teacher/sections/${selectedSection.sectionId}/quiz`, query: { courseId } }">{{ selectedSection.quizTitle ? '查看／编辑测验' : '创建测验' }}</router-link>
            </div>
            <p class="sub">{{ selectedSection.quizTitle || '尚未配置小节测验' }}</p>
          </template>
          <p v-else class="empty-hint">在左侧选择一个小节，查看并配置其资源绑定。</p>
        </section>
      </div>

      <!-- 班级与学生 -->
      <section v-else-if="tab === '阶段目标'" class="panel form-panel"><CourseStageGoals :key="courseId" :course-id="courseId" :chapters="tree.chapters" /></section>
      <section v-else-if="tab === '班级与学生'" class="panel form-panel">
        <CourseMembers :key="courseId" :course-id="courseId" />
      </section>
    </template>

    <dialog ref="pointsDialog" class="points-dialog" aria-labelledby="published-points-heading">
      <template v-if="publishedPoints">
        <h2 id="published-points-heading">{{ publishedPoints.title }} · 正式知识点</h2>
        <p v-if="publishedPoints.loading" role="status">正在读取正式发布结果…</p>
        <ul v-else-if="publishedPoints.points.length">
          <li v-for="point in publishedPoints.points" :key="point.id">{{ point.name }}</li>
        </ul>
        <p v-else role="status">{{ publishedPoints.reason }}</p>
      </template>
      <form method="dialog"><button class="secondary-button">关闭</button></form>
    </dialog>
    <VideoResourcePicker v-model="pickerOpen" :category-id="tree?.categoryId || ''" @confirm="receiveVideo" />
  </div>
</template>

<style scoped>
.points-dialog{border:1px solid var(--line);border-radius:16px;padding:24px;width:min(560px,calc(100vw - 40px));color:var(--ink)}
.points-dialog::backdrop{background:rgba(20,30,50,.35)}
.points-dialog h2{font-size:18px;margin-top:0}
.points-dialog form{margin-top:16px}

.point-add-form{display:flex;align-items:end;gap:12px;flex-wrap:wrap;margin:20px 0}.point-add-form label{display:grid;gap:8px;flex:1;min-width:180px;font-size:13px}.point-add-form input{padding:10px 12px;border:1px solid var(--line);border-radius:8px;font:inherit}.point-catalog{padding-left:26px;columns:2;column-gap:32px}.point-catalog li{padding:8px 4px;break-inside:avoid;font-size:14px;line-height:1.6}@media(max-width:700px){.point-catalog{columns:1}}
.course-publication{display:flex;gap:12px;align-items:center;flex-wrap:wrap;padding:20px;margin-bottom:16px}.course-publication p{font-size:12px;color:var(--muted);margin:8px 0 0}.course-publication>div{margin-right:auto}.edit-form{display:flex;align-items:end;flex-wrap:wrap;gap:12px;padding:20px;margin-bottom:16px}.edit-form label{display:grid;gap:8px;font-size:13px}.edit-form input{padding:10px;border:1px solid var(--line);border-radius:8px;font:inherit}
.course-bar { padding: 16px; margin-bottom: 16px; }
.course-selectors { display: grid; grid-template-columns: repeat(2, minmax(0, 320px)) auto; justify-content: start; align-items: end; gap: 12px; }
.course-bar label { font-size: 13px; display: grid; gap: 8px; }
.course-selectors label { min-width: 0; }
.course-selectors select { width: 100%; }
.course-selectors button { justify-self: start; }
.new-course { display: flex; flex-wrap: wrap; align-items: flex-end; gap: 12px; margin-top: 12px; padding: 12px 0 0; border-top: 1px solid var(--line); }
.new-course > label { width: min(100%, 320px); }
.course-tabs { display: flex; gap: 6px; margin-bottom: 16px; border-bottom: 1px solid var(--line); }
.binding-layout { display: grid; grid-template-columns: minmax(240px, 1fr) minmax(0, 2fr); gap: 16px; align-items: start; }
.tree-panel, .binding-panel, .form-panel { padding: 20px; }
.section-heading { display: flex; align-items: center; justify-content: space-between; gap: 12px; }
.section-heading h2 { font-size: 16px; }
.sub { font-size: 12px; color: var(--muted); margin-top: 6px; }
.empty-hint { font-size: 13px; color: var(--muted); padding: 18px 0; }
.tree { list-style: none; margin: 10px 0 0; padding: 0; }
.chapter { margin-top: 12px; }
.chapter-head { display: flex; align-items: center; gap: 8px; font-size: 14px; padding: 6px 4px; }
.chapter-head strong { flex: 1; min-width: 0; overflow-wrap: anywhere; }
.chapter-head button { flex-shrink: 0; }
.tree ul { list-style: none; padding: 0 0 0 12px; margin: 4px 0; }
.section-row { width: 100%; display: flex; align-items: center; gap: 8px; text-align: left; border: 1px solid transparent; background: transparent; border-radius: 7px; padding: 9px 10px; font: inherit; font-size: 13px; color: var(--ink); cursor: pointer; }
.section-row:hover { background: #f6f6fc; }
.section-row.selected { background: #eeedfc; color: var(--brand); font-weight: 600; }
.badge { margin-left: auto; font-size: 10px; padding: 2px 7px; border-radius: 9px; }
.badge.draft { background: #eef0f4; color: var(--muted); }
.badge.published { background: #e7f6ec; color: #1f9d55; }
.badge.closed { background: #fdeaea; color: #c0392b; }
.inline-add { display: flex; gap: 8px; padding: 4px 0 4px 4px; }
.inline-add input { flex: 1; min-width: 0; }
.binding-heading { flex-wrap: wrap; margin-bottom: 16px; }
.binding-toolbar { display: flex; align-items: center; justify-content: space-between; flex-wrap: wrap; gap: 8px; margin: 16px 0 10px; }
.binding-toolbar h3, .binding-heading h2, .course-publication h2 { display: flex; align-items: center; gap: 8px; font-size: 15px; font-weight: 600; }
.video-toolbar h3 { font-size: 15px; }
.video-empty { font-size: 12px; }
.video-list { list-style: none; margin: 0; padding: 0; }
.video-list li { display: flex; align-items: center; flex-wrap: wrap; gap: 10px; padding: 10px 4px; border-bottom: 1px solid var(--line); }
.video-info { flex: 1; min-width: 0; }
.video-info strong { display: block; font-size: 14px; overflow-wrap: anywhere; }
.video-info small { color: var(--muted); font-size: 12px; }
.required-toggle { display: flex; align-items: center; gap: 6px; font-size: 14px; color: var(--muted); }
.form-panel textarea { width: 100%; min-height: 200px; resize: vertical; }
.form-panel .section-heading { margin-bottom: 10px; }
.text-link { border: 0; background: transparent; padding: 0; color: var(--brand); font: inherit; font-size: 12px; cursor: pointer; text-decoration: underline; text-underline-offset: 3px; }
.text-link.danger { color: #c0392b; }
.status-error { color: #c0392b; font-size: 13px; margin: 10px 0; }
@media (max-width: 900px) { .binding-layout { grid-template-columns: 1fr; } }
@media (max-width: 560px) { .course-selectors { grid-template-columns: minmax(0, 1fr); } }
</style>
