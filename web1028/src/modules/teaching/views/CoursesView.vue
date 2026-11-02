<script setup>
import { computed, onMounted, ref, nextTick } from 'vue'
import { teachingRequest } from '../api.js'
import AppIcon from '../../../components/AppIcon.vue'
import VideoResourcePicker from '../../resources/components/VideoResourcePicker.vue'

const TABS = ['课程资源绑定', '班级与学生', '知识点与必学项']

const courses = ref([])
const courseId = ref('')
const tree = ref(null)
const sectionId = ref('')
const published = ref([])
const tab = ref(TABS[0])
const loading = ref(false), error = ref('')
const actionBusy = ref(false), actionError = ref('')
const pickerOpen = ref(false)
const knowledgeRevision = ref(0), mappingDialog = ref(null), mappingEditor = ref(null)
const matchingPoints = computed(() => (mappingEditor.value?.points || []).filter(p => p.name.includes(mappingEditor.value.query.trim())))
const editor = ref(null)
const editable = computed(() => tree.value && tree.value.status !== 'published')

// create forms
const newName = ref(''), newTeacher = ref('')
const newWeekTitle = ref(''), newSectionTitle = ref(''), sectionWeekId = ref('')
const showNewWeek = ref(false), showNewSection = ref(false)

// roster tab
const roster = ref(null), rosterText = ref('')

// points tab
const points = ref([]), pointsText = ref(''), newPointName = ref(''), pointNotice = ref('')

const selectedSection = computed(() => {
  if (!tree.value || !sectionId.value) return null
  for (const week of tree.value.weeks) for (const section of week.sections) if (section.sectionId === sectionId.value) return section
  return null
})
const videoMeta = id => published.value.find(v => v.videoId === id)
const videoTitle = id => videoMeta(id)?.title || id
const formatTime = ms => (ms == null ? '--:--' : `${String(Math.floor(ms / 60000)).padStart(2, '0')}:${String(Math.floor(ms / 1000) % 60).padStart(2, '0')}`)
const statusLabel = { draft: '草稿', published: '已发布', closed: '已下架' }

async function loadCourses() {
  loading.value = true; error.value = ''
  try {
    const data = await teachingRequest('/api/teacher/courses')
    courses.value = data.items || []
    if (!courseId.value && courses.value.length) await selectCourse(courses.value[0].courseId)
    else if (courseId.value) await loadTree()
  } catch (e) { error.value = e.message }
  finally { loading.value = false }
}
async function loadPublished() {
  try { const data = await teachingRequest('/api/resources/published-videos?page=1&pageSize=100&keyword='); published.value = data.items || [] }
  catch { published.value = [] }
}
async function loadTree() {
  if (!courseId.value) { tree.value = null; return }
  try { tree.value = await teachingRequest(`/api/teacher/courses/${courseId.value}/tree`) } catch (e) { error.value = e.message }
}
async function selectCourse(id) {
  courseId.value = id; sectionId.value = ''; tree.value = null; newPointName.value = ''; pointNotice.value = ''
  await loadTree()
  await loadRoster()
  await loadPoints()
}
function selectSection(id) { sectionId.value = id; actionError.value = '' }
async function createCourse() {
  if (!newName.value.trim()) return
  actionBusy.value = true; actionError.value = ''
  try {
    const course = await teachingRequest('/api/teacher/courses', { method: 'POST', body: { name: newName.value.trim(), teacher: newTeacher.value.trim() || null } })
    newName.value = ''; newTeacher.value = ''
    await loadCourses()
    await selectCourse(course.courseId)
  } catch (e) { actionError.value = e.message } finally { actionBusy.value = false }
}
async function createWeek() {
  const title = newWeekTitle.value.trim()
  if (!title) return
  actionBusy.value = true; actionError.value = ''
  try {
    const week = await teachingRequest(`/api/teacher/courses/${courseId.value}/weeks`, { method: 'POST', body: { title, sortOrder: Math.max(0, ...(tree.value?.weeks || []).map(w => w.sortOrder)) + 1 } })
    newWeekTitle.value = ''; showNewWeek.value = false
    await loadTree()
  } catch (e) { actionError.value = e.message } finally { actionBusy.value = false }
}
async function createSection() {
  const title = newSectionTitle.value.trim()
  if (!title || !sectionWeekId.value) return
  actionBusy.value = true; actionError.value = ''
  try {
    const week = tree.value.weeks.find(w => w.weekId === sectionWeekId.value)
    const sortOrder = Math.max(0, ...(week?.sections || []).map(s => s.sortOrder)) + 1
    await teachingRequest(`/api/teacher/courses/${courseId.value}/sections`, { method: 'POST', body: { weekId: sectionWeekId.value, title, sortOrder } })
    newSectionTitle.value = ''; showNewSection.value = false
    await loadTree()
  } catch (e) { actionError.value = e.message } finally { actionBusy.value = false }
}
function openPicker() { pickerOpen.value = true }
async function receiveVideo(video) {
  if (!selectedSection.value) return
  const videoIds = [...selectedSection.value.videoIds, video.videoId]
  await saveVideos(videoIds, selectedSection.value.requiredVideoIds)
}
async function removeVideo(videoId) {
  if (!selectedSection.value) return
  const videoIds = selectedSection.value.videoIds.filter(id => id !== videoId)
  const required = selectedSection.value.requiredVideoIds.filter(id => id !== videoId)
  await saveVideos(videoIds, required)
}
async function saveVideos(videoIds, requiredVideoIds) {
  actionBusy.value = true; actionError.value = ''
  try {
    await teachingRequest(`/api/teacher/sections/${sectionId.value}/videos`, { method: 'PUT', body: { videoIds, requiredVideoIds } })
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
async function publish() {
  actionBusy.value = true; actionError.value = ''
  try {
    await teachingRequest(`/api/teacher/sections/${sectionId.value}/publish`, { method: 'POST' })
    await loadTree()
  } catch (e) { actionError.value = e.message } finally { actionBusy.value = false }
}
async function unpublish() {
  actionBusy.value = true; actionError.value = ''
  try {
    await teachingRequest(`/api/teacher/sections/${sectionId.value}/unpublish`, { method: 'POST' })
    await loadTree()
  } catch (e) { actionError.value = e.message } finally { actionBusy.value = false }
}
async function loadRoster() {
  if (!courseId.value) { roster.value = null; rosterText.value = ''; return }
  try {
    const data = await teachingRequest(`/api/teacher/courses/${courseId.value}/roster`)
    roster.value = data
    rosterText.value = data.studentIds ? data.studentIds.join('\n') : ''
  } catch { roster.value = null; rosterText.value = '' }
}
async function saveRoster() {
  const ids = rosterText.value.split(/[\s,，;；]+/).map(s => s.trim()).filter(Boolean)
  actionBusy.value = true; actionError.value = ''
  try {
    await teachingRequest(`/api/teacher/courses/${courseId.value}/roster`, { method: 'PUT', body: { studentIds: ids } })
    await loadRoster()
  } catch (e) { actionError.value = e.message } finally { actionBusy.value = false }
}
async function loadPoints() {
  if (!courseId.value) { points.value = []; pointsText.value = ''; return }
  try {
    const data = await teachingRequest(`/api/teacher/courses/${courseId.value}/points`)
    points.value = data.points || []
    knowledgeRevision.value = data.knowledgeRevision
    pointsText.value = points.value.map(p => p.name).join('\n')
  } catch { points.value = []; pointsText.value = '' }
}
async function addPoint() {
  if (!courseId.value || !newPointName.value.trim() || actionBusy.value) return
  actionBusy.value = true; actionError.value = ''; pointNotice.value = ''
  try {
    await teachingRequest(`/api/teacher/courses/${courseId.value}/points`, { method: 'POST', body: { name: newPointName.value.trim() } })
    newPointName.value = ''
    await loadPoints()
    pointNotice.value = '知识点已入库，视频理解的新分析任务将使用最新词表。'
  } catch (e) { actionError.value = e.message } finally { actionBusy.value = false }
}

async function openMapping(videoId) {
  mappingEditor.value = { videoId, courseId: courseId.value, title: videoTitle(videoId), points: [], selected: [], query: '', loading: true, saving: false, error: '' }
  const editor = mappingEditor.value
  await nextTick(); mappingDialog.value.showModal()
  try {
    const [catalog, saved] = await Promise.all([
      teachingRequest(`/api/teacher/courses/${editor.courseId}/points`),
      teachingRequest(`/api/teacher/videos/${videoId}/points?courseId=${encodeURIComponent(editor.courseId)}`),
    ])
    if (mappingEditor.value !== editor) return
    editor.points = catalog.points
    editor.selected = saved.points.map(p => p.id)
    editor.revision = catalog.knowledgeRevision
  } catch (e) { if (mappingEditor.value === editor) editor.error = e.message }
  finally { if (mappingEditor.value === editor) editor.loading = false }
}
async function saveMapping() {
  const editor = mappingEditor.value
  if (!editor || editor.loading || editor.saving || !editable.value || editor.error) return
  editor.saving = true
  try {
    await teachingRequest(`/api/teacher/videos/${editor.videoId}/points`, { method: 'PUT', body: { courseId: editor.courseId, pointIds: editor.selected } })
    mappingDialog.value.close()
    await loadTree()
  } catch (e) { editor.error = e.message } finally { editor.saving = false }
}
function closeMapping(event) {
  if (mappingEditor.value?.saving) { event?.preventDefault(); return }
  mappingDialog.value.close()
}

function editItem(kind, item) {
  editor.value = { kind, id: kind === 'course' ? item.courseId : kind === 'week' ? item.weekId : item.sectionId,
    title: item.name || item.title, sortOrder: item.sortOrder }
}
async function saveEdit() {
  const e = editor.value
  if (!e?.title.trim()) return
  actionBusy.value = true; actionError.value = ''
  try {
    const path = e.kind === 'course' ? `courses/${e.id}` : `${e.kind === 'week' ? 'weeks' : 'sections'}/${e.id}`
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

onMounted(async () => { await loadPublished(); await loadCourses() })
</script>

<template>
  <div class="page-container">
    <div class="page-heading"><div><p class="eyebrow">TEACHER WORKSPACE</p><h1>课程组织</h1><p class="page-description">建立课程—周—小节目录，为小节绑定正式视频并发布。</p></div></div>

    <section class="panel course-bar">
      <label>当前课程
        <select v-model="courseId" @change="selectCourse(courseId)">
          <option value="" disabled>选择课程</option>
          <option v-for="c in courses" :key="c.courseId" :value="c.courseId">{{ c.name }}</option>
        </select>
      </label>
      <div class="new-course">
        <input v-model="newName" placeholder="课程名称" maxlength="128" />
        <input v-model="newTeacher" placeholder="授课教师（可选）" maxlength="128" />
        <button class="secondary-button" :disabled="!newName.trim() || actionBusy" @click="createCourse">新建课程</button>
      </div>
    </section>

    <section v-if="tree" class="panel course-publication">
      <div><strong>{{ statusLabel[tree.status] }} · 课程版本 V{{ tree.publishedVersion }}</strong><p>发布课程会校验并发布全部小节；修改课程内容前请先下架。</p></div>
      <button class="secondary-button" :disabled="actionBusy" @click="changeCoursePublication">{{ editable ? '发布课程（全部小节）' : '下架课程并编辑' }}</button>
      <button v-if="editable" class="secondary-button" :disabled="actionBusy" @click="editItem('course', tree)">编辑课程名称</button>
    </section>
    <form v-if="editor" class="panel edit-form" @submit.prevent="saveEdit"><label>{{ editor.kind === 'course' ? '课程名称' : '标题' }}<input v-model="editor.title" required maxlength="128" /></label><label v-if="editor.kind !== 'course'">排序位置<input v-model.number="editor.sortOrder" type="number" min="1" step="1" required /></label><span v-if="editor.kind !== 'course'" class="sub">与现有位置重复时交换顺序。</span><button class="primary-button" :disabled="actionBusy">保存修改</button><button type="button" class="secondary-button" @click="editor = null">取消</button></form>
    <p v-if="actionError" role="alert" class="status-error">{{ actionError }}</p>
    <p v-if="error" role="alert" class="status-error">{{ error }}</p>

    <div class="course-tabs" role="tablist">
      <button v-for="t in TABS" :key="t" role="tab" :class="{ selected: tab === t }" @click="tab = t">{{ t }}</button>
    </div>

    <!-- 课程资源绑定 -->
    <div v-if="tab === '课程资源绑定'" class="binding-layout">
      <section class="panel tree-panel">
        <div class="section-heading"><h2>课程目录</h2><button v-if="editable" class="text-link" @click="showNewWeek = !showNewWeek">+ 添加周</button></div>
        <div v-if="editable && showNewWeek" class="inline-add"><input v-model="newWeekTitle" placeholder="周标题，如：第 1 周" maxlength="128" @keyup.enter="createWeek" /><button class="secondary-button" :disabled="!newWeekTitle.trim() || actionBusy" @click="createWeek">添加</button></div>
        <p v-if="!tree" class="empty-hint">请选择或新建课程。</p>
        <ul v-else class="tree">
          <li v-for="week in tree.weeks" :key="week.weekId" class="week">
            <div class="week-head"><AppIcon name="layers" :size="16" /><strong>{{ week.title }}</strong><button v-if="editable" class="text-link" @click="editItem('week', week)">编辑</button><button v-if="editable" class="text-link" @click="sectionWeekId = week.weekId; showNewSection = !showNewSection">+ 小节</button></div>
            <div v-if="editable && showNewSection && sectionWeekId === week.weekId" class="inline-add"><input v-model="newSectionTitle" placeholder="小节标题" maxlength="128" @keyup.enter="createSection" /><button class="secondary-button" :disabled="!newSectionTitle.trim() || actionBusy" @click="createSection">添加</button></div>
            <ul>
              <li v-for="section in week.sections" :key="section.sectionId">
                <button class="section-row" :class="{ selected: sectionId === section.sectionId }" @click="selectSection(section.sectionId)">
                  <AppIcon name="book" :size="15" /><span>{{ section.title }}</span>
                  <small class="badge" :class="section.status">{{ statusLabel[section.status] }}</small>
                </button><button v-if="editable" class="text-link" @click="editItem('section', section)">编辑标题 / 排序</button>
              </li>
            </ul>
          </li>
        </ul>
      </section>

      <section class="panel binding-panel">
        <template v-if="selectedSection">
          <div class="section-heading"><div><h2>{{ selectedSection.title }}</h2><p class="sub">状态：{{ statusLabel[selectedSection.status] }} · 发布版本 V{{ selectedSection.publishedVersion }}</p></div><div class="actions"><button v-if="editable && selectedSection.status !== 'published'" class="primary-button" :disabled="actionBusy" @click="publish">发布</button><button v-else-if="editable" class="secondary-button" :disabled="actionBusy" @click="unpublish">下架</button></div></div>
          <p v-if="actionError" role="alert" class="status-error">{{ actionError }}</p>
          <div class="binding-toolbar"><h3>视频资源</h3><button class="secondary-button" :disabled="actionBusy || !editable" @click="openPicker">选择视频</button></div>
          <p v-if="!selectedSection.videoIds.length" class="empty-hint">尚未绑定视频。点击「选择视频」从正式视频库中选择。</p>
          <ul v-else class="video-list">
            <li v-for="videoId in selectedSection.videoIds" :key="videoId">
              <div class="video-info"><strong>{{ videoTitle(videoId) }}</strong><small>{{ formatTime(videoMeta(videoId)?.durationMs) }}</small></div>
              <button class="text-link" :disabled="actionBusy" @click="openMapping(videoId)">{{ editable ? '配置知识点' : '查看知识点' }}</button>
              <label class="required-toggle"><input type="checkbox" :checked="selectedSection.requiredVideoIds.includes(videoId)" :disabled="actionBusy || !editable" @change="toggleRequired(videoId)" />必学</label>
              <button class="text-link danger" :disabled="actionBusy || !editable" @click="removeVideo(videoId)">移除</button>
            </li>
          </ul>
        </template>
        <p v-else class="empty-hint">在左侧选择一个小节，查看并配置其资源绑定。</p>
      </section>
    </div>

    <!-- 班级与学生 -->
    <section v-else-if="tab === '班级与学生'" class="panel form-panel">
      <div class="section-heading"><h2>课程学生名单</h2><button class="primary-button" :disabled="actionBusy" @click="saveRoster">保存名单</button></div>
      <p class="sub">每行一个学生 ID；留空保存表示清空名单。区分“未配置”与“配置为空”。</p>
      <p v-if="actionError" role="alert" class="status-error">{{ actionError }}</p>
      <textarea v-model="rosterText" rows="10" placeholder="student_001&#10;student_002" />
      <p class="sub">当前：{{ roster?.configured ? `已配置 ${roster.studentIds.length} 名学生` : '未配置' }}</p>
    </section>

    <!-- 知识点与必学项 -->
    <section v-else class="panel form-panel">
      <div class="section-heading"><h2>课程知识点 · 修订 {{ knowledgeRevision }}</h2><button class="secondary-button" :disabled="actionBusy" @click="loadPoints">刷新知识点</button></div>
      <p class="sub">本组正式知识点同时用于视频理解候选。确认新增后直接入库，无需发布课程；已创建的分析任务保留原快照。</p>
      <form class="point-add-form" @submit.prevent="addPoint"><label>新增知识点<input v-model="newPointName" maxlength="128" required placeholder="输入知识点中文名称" :disabled="!courseId || actionBusy" /></label><button class="primary-button" :disabled="!courseId || !newPointName.trim() || actionBusy">确认新增</button></form>
      <p v-if="actionError" role="alert" class="status-error">{{ actionError }}</p>
      <p v-if="pointNotice" role="status" class="sub">{{ pointNotice }}</p>
      <ol class="point-catalog"><li v-for="point in points" :key="point.pointId">{{ point.name }}</li></ol>
      <p v-if="!points.length" class="sub">暂无课程知识点，请先新增。</p>
    </section>

    <dialog ref="mappingDialog" class="mapping-dialog" aria-labelledby="mapping-heading" @cancel="closeMapping" @close="mappingEditor = null">
      <template v-if="mappingEditor"><h2 id="mapping-heading">视频知识点 · {{ mappingEditor.title }}</h2><p class="sub">仅关联当前课程的正式知识点，不影响其他课程。词库修订 {{ mappingEditor.revision ?? '—' }}。</p>
        <p v-if="!editable" class="sub">课程已发布，需先下架才能修改映射。</p>
        <p v-if="mappingEditor.loading" role="status">正在读取映射…</p><p v-if="mappingEditor.error" role="alert" class="status-error">{{ mappingEditor.error }}</p>
        <label class="mapping-search">搜索知识点<input v-model="mappingEditor.query" placeholder="输入名称搜索" /></label>
        <fieldset :disabled="mappingEditor.loading || mappingEditor.saving || !editable"><legend>选择知识点（已选 {{ mappingEditor.selected.length }} 项）</legend><div class="mapping-options"><label v-for="point in matchingPoints" :key="point.pointId"><input v-model="mappingEditor.selected" type="checkbox" :value="point.pointId" />{{ point.name }}</label><p v-if="!mappingEditor.loading && !matchingPoints.length">暂无匹配知识点。</p></div></fieldset>
        <p class="sub">不限制为模型推荐的三项；请按视频实际内容选择。取消全部勾选并保存会清空本课程的映射。</p>
        <div class="actions"><button class="secondary-button" :disabled="mappingEditor.saving" @click="closeMapping">关闭</button><button v-if="editable" class="primary-button" :disabled="mappingEditor.loading || mappingEditor.saving || !!mappingEditor.error" @click="saveMapping">{{ mappingEditor.saving ? '正在保存…' : '保存映射' }}</button></div>
      </template>
    </dialog>
    <VideoResourcePicker v-model="pickerOpen" @confirm="receiveVideo" />
  </div>
</template>

<style scoped>
.mapping-dialog{border:1px solid var(--line);border-radius:16px;padding:24px;width:min(680px,calc(100vw - 40px));max-height:85vh;overflow:auto;color:var(--ink)}.mapping-dialog::backdrop{background:rgba(20,30,50,.35)}.mapping-dialog h2{font-size:18px;margin-top:0}.mapping-search{display:grid;gap:8px;font-size:13px;margin:16px 0}.mapping-search input{padding:10px;border:1px solid var(--line);border-radius:8px;font:inherit}.mapping-dialog fieldset{border:1px solid var(--line);border-radius:8px;padding:12px}.mapping-dialog legend{font-size:13px}.mapping-options{display:grid;gap:12px;max-height:320px;overflow:auto}.mapping-options label{display:flex;gap:10px;align-items:start;font-size:14px;line-height:1.6}
.point-add-form{display:flex;align-items:end;gap:12px;flex-wrap:wrap;margin:20px 0}.point-add-form label{display:grid;gap:8px;flex:1;min-width:180px;font-size:13px}.point-add-form input{padding:10px 12px;border:1px solid var(--line);border-radius:8px;font:inherit}.point-catalog{padding-left:26px;columns:2;column-gap:32px}.point-catalog li{padding:8px 4px;break-inside:avoid;font-size:14px;line-height:1.6}@media(max-width:700px){.point-catalog{columns:1}}
.course-publication{display:flex;gap:12px;align-items:center;flex-wrap:wrap;padding:20px;margin-bottom:16px}.course-publication p{font-size:12px;color:var(--muted);margin:8px 0 0}.course-publication>div{margin-right:auto}.edit-form{display:flex;align-items:end;flex-wrap:wrap;gap:12px;padding:20px;margin-bottom:16px}.edit-form label{display:grid;gap:8px;font-size:13px}.edit-form input{padding:10px;border:1px solid var(--line);border-radius:8px;font:inherit}
.course-bar { padding: 16px 20px; display: flex; gap: 20px; align-items: flex-end; flex-wrap: wrap; margin-bottom: 18px; }
.course-bar label { font-size: 13px; display: grid; gap: 8px; }
.course-bar select, .course-bar input, .inline-add input, .form-panel textarea { padding: 9px 12px; border: 1px solid var(--line); border-radius: 8px; font: inherit; background: white; color: var(--ink); }
.course-bar select { min-width: 180px; }
.new-course { display: flex; gap: 10px; flex-wrap: wrap; flex: 1; }
.new-course input { flex: 1; min-width: 140px; }
.course-tabs { display: flex; gap: 6px; margin-bottom: 16px; border-bottom: 1px solid var(--line); }
.course-tabs button { border: 0; background: transparent; padding: 11px 16px; font: inherit; font-size: 13px; color: var(--muted); border-bottom: 2px solid transparent; }
.course-tabs button.selected { color: var(--brand); border-bottom-color: var(--brand); font-weight: 600; }
.binding-layout { display: grid; grid-template-columns: minmax(240px, 1fr) minmax(0, 2fr); gap: 16px; align-items: start; }
.tree-panel, .binding-panel, .form-panel { padding: 20px; }
.section-heading { display: flex; align-items: center; justify-content: space-between; gap: 12px; }
.section-heading h2 { font-size: 16px; }
.sub { font-size: 12px; color: var(--muted); margin-top: 6px; }
.empty-hint { font-size: 13px; color: var(--muted); padding: 18px 0; }
.tree { list-style: none; margin: 10px 0 0; padding: 0; }
.week { margin-top: 12px; }
.week-head { display: flex; align-items: center; gap: 8px; font-size: 14px; padding: 6px 4px; }
.week-head .text-link { margin-left: auto; }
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
.binding-toolbar { display: flex; align-items: center; justify-content: space-between; margin: 16px 0 10px; }
.binding-toolbar h3 { font-size: 14px; font-weight: 600; }
.video-list { list-style: none; margin: 0; padding: 0; }
.video-list li { display: flex; align-items: center; gap: 14px; padding: 13px 4px; border-bottom: 1px solid var(--line); }
.video-info { flex: 1; min-width: 0; }
.video-info strong { display: block; font-size: 13px; overflow-wrap: anywhere; }
.video-info small { color: var(--muted); font-size: 12px; }
.required-toggle { display: flex; align-items: center; gap: 6px; font-size: 12px; color: var(--muted); }
.actions { display: flex; gap: 8px; }
.form-panel textarea { width: 100%; min-height: 200px; resize: vertical; }
.form-panel .section-heading { margin-bottom: 10px; }
.text-link { border: 0; background: transparent; padding: 0; color: var(--brand); font: inherit; font-size: 12px; cursor: pointer; text-decoration: underline; text-underline-offset: 3px; }
.text-link.danger { color: #c0392b; }
.status-error { color: #c0392b; font-size: 13px; margin: 10px 0; }
@media (max-width: 900px) { .binding-layout { grid-template-columns: 1fr; } }
</style>
