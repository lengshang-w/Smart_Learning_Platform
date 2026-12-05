<script setup>
import { computed, nextTick, onMounted, ref } from 'vue'
import { useRoute, useRouter } from 'vue-router'
import { teachingRequest } from '../../teaching/api.js'
import { resourceRequest } from '../api.js'
import { teacherSelection } from '../../../auth/session.js'
const selectionMemory = teacherSelection('question-create')

const route = useRoute(), router = useRouter()
const target = ref(null), targetError = ref(''), maxScore = ref(''), requestId = ref(crypto.randomUUID())
const successDialog = ref(null)
const previewHeading = ref(null), stemInput = ref(null)
const courseTarget = computed(() => !!route.query.sectionId)
async function loadTarget() {
  if (!courseTarget.value) return
  try {
    const data = await teachingRequest(`/api/teacher/sections/${encodeURIComponent(route.query.sectionId)}/quiz`)
    if (data.courseId !== route.query.courseId || data.categoryId !== route.query.categoryId
      || (route.query.quizId && data.quiz?.quizId !== route.query.quizId)) throw new Error('目标测验已变化，请返回测验重新进入。')
    target.value = data
  } catch (caught) { targetError.value = caught.message }
}
function returnToQuiz() {
  router.push({ path: `/teacher/sections/${route.query.sectionId}/quiz`, query: { courseId: route.query.courseId } })
}
function continueCreating() {
  successDialog.value.close()
  questionType.value = ''; stem.value = ''; explanation.value = ''; options.value = []
  correctIds.value = []; pointIds.value = []; pointSearch.value = ''; maxScore.value = ''
  previewing.value = false; error.value = ''; notice.value = ''; requestId.value = crypto.randomUUID()
}
const categories = ref([]), categoryId = ref(''), categoryDetail = ref(null)
const questionType = ref(''), stem = ref(''), explanation = ref('')
const options = ref([]), correctIds = ref([]), pointIds = ref([]), pointSearch = ref('')
const previewing = ref(false), busy = ref(false), error = ref(''), notice = ref('')
const points = computed(() => categoryDetail.value?.knowledgeSet?.points || [])
const outsidePoints = computed(() => {
  if (!target.value) return []
  const allowed = new Set(target.value.learningScope?.points.map(point => point.pointId) || [])
  return points.value.filter(point => pointIds.value.includes(point.pointId) && !allowed.has(point.pointId))
})
const visiblePoints = computed(() => points.value.filter(point => point.name.includes(pointSearch.value.trim())))
let categoryGeneration = 0
const makeOption = () => ({ optionId: crypto.randomUUID(), text: '' })
const optionLabel = index => String.fromCharCode(65 + index)
const typeLabel = computed(() => questionType.value === 'multiple_choice' ? '多选题' : '单选题')

async function chooseCategory(id) {
  const current = ++categoryGeneration
  categoryId.value = id; categoryDetail.value = null; pointIds.value = []
  selectionMemory.save({ categoryId: id })
  previewing.value = false; error.value = ''; notice.value = ''
  if (!courseTarget.value && route.query.categoryId !== undefined && route.query.categoryId !== id) {
    await router.replace({ query: { ...route.query, categoryId: id || undefined } })
  }
  if (!id) return
  try {
    const detail = await teachingRequest(`/api/teacher/course-categories/${encodeURIComponent(id)}`)
    if (current === categoryGeneration) categoryDetail.value = detail
  } catch (caught) { if (current === categoryGeneration) error.value = caught.message }
}
function chooseType(type) {
  questionType.value = type; options.value = [makeOption(), makeOption(), makeOption()]
  correctIds.value = []; previewing.value = false; notice.value = ''
}
function addOption() {
  if (options.value.length < 12) options.value.push(makeOption())
}
function removeOption(id) {
  const minimum = questionType.value === 'multiple_choice' ? 3 : 2
  if (options.value.length <= minimum) return
  const wasCorrect = correctIds.value.includes(id)
  options.value = options.value.filter(option => option.optionId !== id)
  if (wasCorrect) {
    correctIds.value = []
    notice.value = '已删除正确选项，请重新选择本题的正确答案。'
  }
}
function markCorrect(id) {
  notice.value = ''
  if (questionType.value === 'single_choice') correctIds.value = [id]
  else correctIds.value = correctIds.value.includes(id)
    ? correctIds.value.filter(value => value !== id) : [...correctIds.value, id]
}
function togglePoint(id) {
  pointIds.value = pointIds.value.includes(id)
    ? pointIds.value.filter(value => value !== id) : [...pointIds.value, id]
}
function validate() {
  if (courseTarget.value && (!target.value || targetError.value)) return targetError.value || '正在核对目标测验，请稍后再试。'
  if (courseTarget.value && (!Number.isFinite(maxScore.value) || maxScore.value <= 0)) return '请填写大于 0 的本次测验分值。'
  if (!categoryId.value || !categoryDetail.value) return '请先选择有效的课程类别。'
  if (!questionType.value) return '请选择题型。'
  if (!stem.value.trim()) return '请填写题干。'
  if (stem.value.trim().length > 2000) return '题干不能超过 2000 字。'
  const minimum = questionType.value === 'multiple_choice' ? 3 : 2
  if (options.value.length < minimum || options.value.length > 12) return `该题型须有 ${minimum}–12 个选项。`
  if (options.value.some(option => !option.text.trim() || option.text.trim().length > 1000)) return '每个选项都须填写内容，且不超过 1000 字。'
  if (questionType.value === 'single_choice' && correctIds.value.length !== 1) return '单选题须选择一个正确答案。'
  if (questionType.value === 'multiple_choice' && (correctIds.value.length < 2 || correctIds.value.length >= options.value.length)) return '多选题须选择至少两个正确选项，并保留至少一个错误选项。'
  if (!pointIds.value.length) return '请从当前类别选择知识点。'
  if (explanation.value.trim().length > 5000) return '解析不能超过 5000 字。'
  return ''
}
async function preview() {
  error.value = validate()
  if (error.value) return
  previewing.value = true
  await nextTick()
  previewHeading.value?.focus()
}
async function editPreview() {
  previewing.value = false
  await nextTick()
  stemInput.value?.focus()
}
async function confirm() {
  if (busy.value) return
  error.value = validate()
  if (error.value) { previewing.value = false; return }
  busy.value = true
  try {
    const saved = await resourceRequest('/questions', { method: 'POST', body: {
      ...(courseTarget.value ? { sectionId: route.query.sectionId, courseId: target.value.courseId,
        quizId: target.value.quiz?.quizId, maxScore: maxScore.value, questionId: requestId.value } : {}),
      categoryId: categoryId.value, questionType: questionType.value, stem: stem.value.trim(),
      options: options.value.map(option => ({ optionId: option.optionId, text: option.text.trim() })),
      correctOptionIds: correctIds.value, knowledgePointIds: pointIds.value,
      explanation: explanation.value.trim() || null, confirmed: true,
    } })
    if (courseTarget.value) { successDialog.value.showModal(); return }
    await router.push({ path: '/teacher/resources', query: {
      tab: '题目', categoryId: categoryId.value, questionId: saved.questionId,
    } })
  } catch (caught) { error.value = caught.message }
  finally { busy.value = false }
}
function backToLibrary() {
  router.push({ path: '/teacher/resources', query: { tab: '题目', categoryId: categoryId.value || undefined } })
}
onMounted(async () => {
  try {
    await loadTarget()
    categories.value = (await teachingRequest('/api/teacher/course-categories')).items
    const requested = selectionMemory.category(courseTarget.value ? { categoryId: target.value?.categoryId || '' } : route.query, categories.value)
    if (requested && categories.value.some(category => category.categoryId === requested)) await chooseCategory(requested)
  } catch (caught) { error.value = caught.message }
})
</script>

<template>
  <div class="page-container question-create">
    <header class="page-heading"><div><h1>新建题目</h1><p class="page-description">核对后确认入库，正式题目内容不可修改。</p></div><button type="button" class="secondary" @click="courseTarget ? returnToQuiz() : backToLibrary()">{{ courseTarget ? '返回测验' : '返回正式资源库' }}</button></header>
    <dialog ref="successDialog" class="success-dialog"><p>题目已入库并添加到原小节测验。</p><div class="actions"><button class="secondary" @click="returnToQuiz">返回</button><button class="secondary" @click="continueCreating">继续新建题目</button></div></dialog>
    <p v-if="target" class="muted">添加到 {{ target.courseName }} / {{ target.sectionTitle }} / {{ target.quiz?.title || '小节测验' }}</p>
    <p v-if="targetError" class="error" role="alert">{{ targetError }}</p>
    <section class="panel editor">
      <div class="question-setup">
        <label>课程类别<select :value="categoryId" :disabled="busy || courseTarget" @change="chooseCategory($event.target.value)"><option value="">请选择课程类别</option><option v-for="category in categories" :key="category.categoryId" :value="category.categoryId">{{ category.name }}</option></select></label>
        <label v-if="categoryId && categoryDetail">题型<select :value="questionType" :disabled="busy" @change="chooseType($event.target.value)"><option value="">请选择题型</option><option value="single_choice">单选题</option><option value="multiple_choice">多选题</option></select></label>
        <label v-if="courseTarget">本次测验分值<input v-model.number="maxScore" type="number" min="0.0001" step="any" :disabled="busy" required /></label>
      </div>
      <template v-if="categoryId && categoryDetail">
        <template v-if="questionType && !previewing">
          <label for="question-stem">题干</label><textarea id="question-stem" ref="stemInput" v-model="stem" rows="4" maxlength="2000" :disabled="busy" placeholder="输入完整题干"></textarea>
          <div class="section-head"><h2>选项</h2><button type="button" :disabled="busy || options.length >= 12" @click="addOption">新增选项</button></div>
          <p class="muted">选择正确答案。最多 12 个选项。</p>
          <div v-for="(option, index) in options" :key="option.optionId" class="option-row">
            <input :type="questionType === 'single_choice' ? 'radio' : 'checkbox'" name="correct-option" :checked="correctIds.includes(option.optionId)" :disabled="busy" :aria-label="`选项 ${optionLabel(index)} 为正确答案`" @change="markCorrect(option.optionId)">
            <span>{{ optionLabel(index) }}.</span><input v-model="option.text" :aria-label="`选项 ${optionLabel(index)} 内容`" maxlength="1000" :disabled="busy" placeholder="输入选项内容">
            <button type="button" class="secondary-button danger-button" :disabled="busy || options.length <= (questionType === 'multiple_choice' ? 3 : 2)" @click="removeOption(option.optionId)">删除</button>
          </div>
          <p v-if="notice" role="status" class="notice">{{ notice }}</p>
          <div class="section-head point-head"><h2>知识点</h2><span class="muted">已选 {{ pointIds.length }} 个</span></div>
          <p v-if="outsidePoints.length" class="notice" role="status">对绑定的课程位置，题目知识超过了范围 · {{ outsidePoints.map(point => point.name).join('、') }}</p>
          <p v-if="target?.learningScope?.message" class="muted">{{ target.learningScope.message }}</p>
          <input v-model="pointSearch"  placeholder="筛选当前类别知识点" aria-label="筛选知识点">
          <div v-if="!categoryDetail.knowledgeSet" class="muted">当前类别尚未创建知识点集。</div>
          <div v-else-if="!points.length" class="muted">当前类别暂无知识点。</div>
          <div v-else class="point-list"><label v-for="point in visiblePoints" :key="point.pointId"><input type="checkbox" :checked="pointIds.includes(point.pointId)" :disabled="busy" @change="togglePoint(point.pointId)">{{ point.name }}</label></div>
          <label for="question-explanation">解析（可选）</label><textarea id="question-explanation" v-model="explanation" rows="3" maxlength="5000" :disabled="busy" placeholder="可留空"></textarea>
          <div class="actions"><button type="button" class="primary" :disabled="busy" @click="preview">预览题目</button></div>
        </template>
        <section v-else-if="questionType" class="preview" aria-label="题目预览">
          <h2 ref="previewHeading" tabindex="-1">题目预览</h2><p class="muted">{{ typeLabel }} · {{ categoryDetail.name }}</p>
          <p class="stem">{{ stem.trim() }}</p>
          <ol class="preview-options"><li v-for="(option, index) in options" :key="option.optionId" :class="{ correct: correctIds.includes(option.optionId) }"><span>{{ optionLabel(index) }}.</span> {{ option.text.trim() }} <strong v-if="correctIds.includes(option.optionId)">正确答案</strong></li></ol>
          <p v-if="outsidePoints.length" class="notice">对绑定的课程位置，题目知识超过了范围 · {{ outsidePoints.map(point => point.name).join('、') }}</p>
          <p><strong>知识点：</strong>{{ points.filter(point => pointIds.includes(point.pointId)).map(point => point.name).join('、') }}</p>
          <p><strong>解析：</strong>{{ explanation.trim() || '未提供' }}</p>
          <div class="actions"><button type="button" class="tertiary-button" :disabled="busy" @click="editPreview">返回修改</button><button type="button" class="primary-button" :disabled="busy" @click="confirm">{{ busy ? '正在入库…' : '确认入库' }}</button></div>
        </section>
      </template>
      <p v-if="error" role="alert" class="error">{{ error }}</p>
    </section>
  </div>
</template>

<style scoped>
.question-setup { display: flex; flex-wrap: wrap; align-items: end; gap: 12px; }
.question-setup label { display: grid; gap: 6px; flex: 1 1 140px; min-width: 0; max-width: 220px; font-size: 13px; }
.success-dialog{width:min(440px,calc(100vw - 40px));padding:24px;border:1px solid var(--line);border-radius:14px;background:#fff;color:var(--ink);box-shadow:0 20px 64px #24213a26}
.success-dialog::backdrop{background:#27283f55}
.success-dialog p{margin:0;font-size:14px;line-height:1.8}
.success-dialog .actions{flex-wrap:wrap}

.question-create{max-width:1200px}.question-create>p{margin-bottom:16px}.page-heading{display:flex;justify-content:space-between;align-items:center;gap:16px}.muted{color:var(--muted);font-size:13px}.editor{padding:24px;display:grid;gap:12px}.editor>label{font-weight:650;font-size:13px;margin-top:8px}.editor>select,.editor>input,.editor>textarea{width:100%;max-width:680px}.section-head{display:flex;justify-content:space-between;align-items:center;gap:12px;margin-top:16px}.section-head h2,.preview h2{font-size:17px;margin:0}.option-row{display:flex;align-items:center;gap:10px}.option-row>input:not([type=checkbox]):not([type=radio]){flex:1;min-width:0}.point-head{margin-top:22px}.point-list{max-height:260px;overflow:auto;border:1px solid var(--line);border-radius:8px;padding:10px;display:grid;grid-template-columns:repeat(auto-fit,minmax(210px,1fr));gap:6px}.point-list label{display:flex;align-items:center;gap:7px;font-size:13px}.actions{display:flex;justify-content:flex-end;gap:10px;margin-top:18px}.preview{display:grid;gap:12px;margin-top:16px}.preview p{margin:0;line-height:1.7}.stem{font-weight:650;white-space:pre-wrap}.preview-options{list-style:none;padding:0;margin:0;display:grid;gap:8px}.preview-options li{padding:10px;background:#f7f9fc;border-radius:7px}.preview-options li.correct{background:#e9f6ed}.preview-options li span{display:inline-block;min-width:24px}.preview-options strong{margin-left:12px;color:#19713b;font-size:12px}.notice{color:#925c00;font-size:13px}.error{color:#a22;font-size:13px}@media(max-width:650px){.editor{padding:16px}.page-heading{align-items:flex-start;flex-direction:column}.option-row{flex-wrap:wrap}.option-row>input:not([type=checkbox]):not([type=radio]){flex-basis:70%}}
</style>
