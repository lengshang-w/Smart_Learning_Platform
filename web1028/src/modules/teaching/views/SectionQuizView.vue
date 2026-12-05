<script setup>
import { computed, nextTick, ref, watch } from 'vue'
import { useRoute, useRouter } from 'vue-router'
import { teachingRequest } from '../api'
import AppIcon from '../../../components/AppIcon.vue'
import QuizQuestion from '../components/QuizQuestion.vue'

const route = useRoute(), router = useRouter()
const scores = ref({})
const data = ref(null), loading = ref(false), error = ref(''), notice = ref('')
const dialog = ref(null), candidates = ref([]), total = ref(0), page = ref(1), keyword = ref(''), searching = ref(false), saving = ref(false), pickerError = ref(''), pickerMessage = ref('')
const withinScope = ref(true)
const selection = ref(Object.create(null))
const selected = computed(() => Object.values(selection.value).sort((a, b) => a.selectionOrder - b.selectionOrder))
const selectedTotal = computed(() => selected.value.reduce((total, item) => total + (Number.isFinite(item.maxScore) && item.maxScore > 0 ? item.maxScore : 0), 0))
const valid = computed(() => selected.value.length > 0 && selected.value.every(item => typeof item.maxScore === 'number' && Number.isFinite(item.maxScore) && item.maxScore > 0))
const base = () => `/api/teacher/sections/${encodeURIComponent(route.params.sectionId)}/quiz`
let viewVersion = 0, searchVersion = 0, selectionOrder = 0
async function load() {
  const version = ++viewVersion
  loading.value = true; error.value = ''; data.value = null
  try { const result = await teachingRequest(base()); if (version === viewVersion) { data.value = result; scores.value = Object.fromEntries(result.items.map(item => [item.questionId, item.maxScore]))
      if (route.query.courseId !== result.courseId) await router.replace({ query: { ...route.query, courseId: result.courseId } })
    } }
  catch (e) { if (version === viewVersion) error.value = e.message }
  finally { if (version === viewVersion) loading.value = false }
}
watch(() => route.params.sectionId, () => { searchVersion++; dialog.value?.close(); selection.value = Object.create(null); notice.value = ''; load() }, { immediate: true })
async function search(reset = false) {
  if (reset) page.value = 1
  const version = ++searchVersion
  searching.value = true; pickerError.value = ''
  try {
    const result = await teachingRequest(`${base()}/questions?${new URLSearchParams({ keyword: keyword.value.trim(), page: page.value, pageSize: 20, withinScope: withinScope.value })}`)
    if (version !== searchVersion) return
    candidates.value = result.items; total.value = result.total; pickerMessage.value = result.message || ''
  } catch (e) { if (version === searchVersion) { pickerError.value = e.message; candidates.value = [] } }
  finally { if (version === searchVersion) searching.value = false }
}
async function openPicker() {
  withinScope.value = true; selection.value = Object.create(null); selectionOrder = 0; keyword.value = ''; page.value = 1; candidates.value = []; total.value = 0; pickerMessage.value = ''; pickerError.value = ''
  await nextTick(); dialog.value.showModal(); await search()
}
function toggle(question, checked) {
  if (checked) selection.value[question.questionId] = { questionId: question.questionId, stem: question.stem, outOfScope: question.outOfScope, maxScore: '', selectionOrder: ++selectionOrder }
  else delete selection.value[question.questionId]
}
function closePicker(event) {
  if (saving.value) { event?.preventDefault(); return }
  searchVersion++; dialog.value.close()
}
async function save() {
  if (!valid.value || saving.value) return
  saving.value = true; pickerError.value = ''
  const count = selected.value.length
  try {
    data.value = await teachingRequest(`${base()}/items`, { method: 'POST', body: { items: selected.value.map(({ questionId, maxScore }) => ({ questionId, maxScore })) } })
    scores.value = Object.fromEntries(data.value.items.map(item => [item.questionId, item.maxScore]))
    dialog.value.close(); notice.value = `已新增 ${count} 道题，题序已追加到末尾。`
  } catch (e) { pickerError.value = e.message }
  finally { saving.value = false }
}
function newQuestion() {
  router.push({ path: '/teacher/questions', query: {
    categoryId: data.value.categoryId, courseId: data.value.courseId, sectionId: route.params.sectionId,
    quizId: data.value.quiz?.quizId, courseName: data.value.courseName, sectionTitle: data.value.sectionTitle,
  } })
}
const score = value => Number(value).toLocaleString('zh-CN', { maximumFractionDigits: 4 })
const editedCount = computed(() => (data.value?.items || []).filter(item => scores.value[item.questionId] !== item.maxScore).length)
async function editItem(item, remove = false) {
  if (saving.value) return
  if (remove && !window.confirm('确认从本小节测验移除此题？')) return
  const maxScore = scores.value[item.questionId]
  if (!remove && (!Number.isFinite(maxScore) || maxScore <= 0)) { error.value = '分值须为大于 0 的数值'; return }
  saving.value = true; error.value = ''
  try {
    data.value = await teachingRequest(`${base()}/items/${encodeURIComponent(item.questionId)}`, {
      method: remove ? 'DELETE' : 'PATCH', ...(remove ? {} : { body: { questionId: item.questionId, maxScore } }),
    })
    notice.value = remove ? '已从测验移除题目。' : '分值已保存。'
  } catch (e) { error.value = e.message }
  finally { saving.value = false }
}
</script>

<template>
  <div class="page-container quiz-page">
    <router-link class="back-link" :to="{ path: '/teacher/courses', query: { courseId: data?.courseId || route.query.courseId, sectionId: route.params.sectionId } }">← 返回课程小节</router-link>
    <header class="page-heading quiz-heading">
      <div>
        <h1><AppIcon name="list" :size="23" />{{ data?.quiz?.title || (data ? `${data.sectionTitle} · 小节测验` : '小节测验') }}</h1>
        <p v-if="data" class="page-description">{{ data.courseName }} / {{ data.sectionTitle }}</p>
      </div>
      <div v-if="data?.editable" class="teacher-actions">
        <button type="button" class="secondary-button" :disabled="saving" @click="openPicker">添加已有题目</button>
        <button type="button" class="secondary-button" :disabled="saving" @click="newQuestion">新建题目</button>
      </div>
    </header>
    <p v-if="loading" class="quiz-state panel" role="status">正在读取测验…</p>
    <div v-else-if="error && !data" class="quiz-state panel" role="alert"><p>{{ error }}</p><button class="secondary-button" @click="load">重试</button></div>
    <template v-else-if="data">
      <section class="panel quiz-overview" aria-label="测验概况">
        <div class="quiz-stats"><span><strong>{{ data.items.length }}</strong> 道题</span><span>总分 <strong>{{ score(data.totalScore) }}</strong></span></div>
        <span v-if="editedCount" class="quiz-change" role="status">{{ editedCount }} 道题的分值待保存</span>
        <span v-else-if="!data.editable" class="quiz-change">只读</span>
      </section>
      <p v-if="error" class="error-note" role="alert">{{ error }}</p><p v-if="notice" class="success-note" role="status">{{ notice }}</p>
      <p v-if="data.learningScope?.message" class="info-note">{{ data.learningScope.message }}</p>
      <p v-if="data.questionBank.message" class="info-note">{{ data.questionBank.message }}</p>
      <p v-if="!data.items.length" class="panel quiz-empty">本小节暂无测验题目。</p>
      <ol v-else class="quiz-items"><li v-for="item in data.items" :key="item.questionId" class="panel quiz-item">
        <header><span class="question-number">第 {{ item.sortOrder }} 题</span>
          <div v-if="data.editable" class="teacher-actions item-actions">
            <label>分值 <input v-model.number="scores[item.questionId]" type="number" min="0.0001" step="any" :disabled="saving" /></label>
            <button type="button" class="secondary-button" :disabled="saving || scores[item.questionId] === item.maxScore" @click="editItem(item)">保存分值</button>
            <button type="button" class="secondary-button danger-button" :disabled="saving" @click="editItem(item, true)">移除题目</button>
          </div>
          <span v-else>{{ score(item.maxScore) }} 分</span>
        </header>
        <p v-if="item.outOfScope" class="error-note">超范围 · {{ item.outOfScopePoints.map(point => point.name).join('、') || '题目未配置知识点' }}</p>
        <QuizQuestion :question="item" />
      </li></ol>
    </template>
    <dialog ref="dialog" class="question-picker" aria-labelledby="question-picker-title" @cancel="closePicker">
      <header class="picker-heading"><div><h2 id="question-picker-title">添加题目</h2><p>选择当前课程类别的题目，填写分值后确认。</p></div><button class="icon-button" aria-label="关闭选题" :disabled="saving" @click="closePicker">×</button></header>
      <form class="picker-search" @submit.prevent="search(true)"><label><input v-model="withinScope" type="checkbox" :disabled="saving" @change="search(true)" />学习范围内</label><label for="question-search" class="search-label">搜索题干</label><input id="question-search" v-model="keyword" maxlength="200" placeholder="输入题干关键词" :disabled="saving" /><button class="secondary-button" :disabled="saving || searching">搜索</button></form>
      <p v-if="pickerError" role="alert" class="error-note">{{ pickerError }}</p><p v-if="pickerMessage" class="info-note">{{ pickerMessage }}</p>
      <div class="picker-results"><p v-if="searching" class="picker-state" role="status">正在读取题库…</p><p v-else-if="!candidates.length" class="picker-state">{{ pickerMessage || '当前类别下暂无匹配题目。' }}</p><fieldset v-else :disabled="saving"><legend class="search-label">题库题目</legend><article v-for="item in candidates" :key="item.questionId" class="candidate" :class="{ chosen: selection[item.questionId] }"><div class="candidate-select"><label><input type="checkbox" :checked="!!selection[item.questionId]" :disabled="item.assigned || saving" @change="toggle(item, $event.target.checked)" /><span>{{ item.assigned ? '已在测验中' : '选择此题' }}</span></label><label v-if="selection[item.questionId]" class="score-input">本题分值 <input v-model.number="selection[item.questionId].maxScore" type="number" min="0.0001" step="any" required placeholder="填写分值" :aria-label="`题目 ${item.questionId} 的分值`" /> 分</label></div><p v-if="item.outOfScope" class="error-note">超范围<span v-if="item.outOfScopePoints.length"> · {{ item.outOfScopePoints.map(point => point.name).join('、') }}</span><span v-else> · 题目未配置知识点</span></p><QuizQuestion :question="item" /></article></fieldset></div>
      <div v-if="total > 20" class="pagination"><button class="secondary-button" :disabled="page <= 1 || searching || saving" @click="page--; search()">上一页</button><span>{{ page }} / {{ Math.ceil(total / 20) }} · 共 {{ total }} 题</span><button class="secondary-button" :disabled="page * 20 >= total || searching || saving" @click="page++; search()">下一页</button></div>
      <div v-if="selected.length" class="selection-summary"><strong>已选 {{ selected.length }} 题 · 已填 {{ score(selectedTotal) }} 分</strong><label v-for="(item, index) in selected" :key="item.questionId"><span :title="item.stem">{{ index + 1 }}. {{ item.stem }}{{ item.outOfScope ? "（超范围）" : "" }}</span><input v-model.number="item.maxScore" type="number" min="0.0001" step="any" placeholder="分值" :disabled="saving" :aria-label="`已选题目 ${item.questionId} 的分值`" /> 分</label></div>
      <footer class="picker-footer"><p>按选择顺序追加到末尾，已有题目保持原顺序。<span v-if="selected.length && !valid">请为每题填写大于 0 的分值。</span></p><div><button class="secondary-button" :disabled="saving" @click="closePicker">取消</button><button class="primary-button" :disabled="!valid || saving" @click="save">{{ saving ? '正在保存…' : `确认添加${selected.length ? `（${selected.length}）` : ''}` }}</button></div></footer>
    </dialog>
  </div>
</template>

<style scoped>
.back-link { display: inline-block; margin-bottom: 12px; color: var(--muted); font-size: 13px; }
.back-link:hover { color: var(--teacher-focus); }
.quiz-heading { flex-wrap: wrap; margin-bottom: 14px; }
.quiz-heading h1 { display: flex; align-items: center; gap: 8px; overflow-wrap: anywhere; }
.quiz-heading svg { flex-shrink: 0; color: var(--muted); }
.quiz-overview { display: flex; align-items: center; flex-wrap: wrap; gap: 12px 24px; padding: 14px 16px; margin-bottom: 12px; }
.quiz-stats { display: flex; flex-wrap: wrap; gap: 18px; color: var(--muted); font-size: 13px; }
.quiz-stats strong { color: var(--ink); font-size: 21px; font-weight: 650; }
.quiz-change { color: #98511d; font-size: 13px; }
.quiz-empty, .quiz-state { padding: 16px; color: var(--muted); font-size: 13px; }
.quiz-items { display: grid; gap: 12px; margin: 0; padding: 0; list-style: none; }
.quiz-item { padding: 16px; }
.quiz-item > header { display: flex; justify-content: space-between; align-items: center; flex-wrap: wrap; gap: 8px; margin-bottom: 12px; padding-bottom: 9px; border-bottom: 1px solid var(--line); }
.question-number { font-weight: 600; font-size: 14px; }
.item-actions label { display: flex; align-items: center; gap: 6px; font-size: 13px; }
.item-actions input { width: 85px; }
.info-note, .error-note, .success-note { padding: 9px 12px; border-radius: 8px; margin-bottom: 10px; font-size: 13px; line-height: 1.65; }
.info-note { background: #fff5e9; color: #98511d; }
.error-note { background: #fff0f0; color: #9e3f34; }
.success-note { background: #edf7f1; color: #326c45; }
.question-picker { width: min(850px, calc(100vw - 32px)); max-height: 88dvh; border: 1px solid var(--line); border-radius: 12px; padding: 18px; color: var(--ink); }
.question-picker::backdrop { background: rgb(30 35 54 / .45); }
.picker-heading, .picker-footer { display: flex; justify-content: space-between; flex-wrap: wrap; gap: 10px; }
.picker-heading h2 { font-size: 18px; margin-bottom: 4px; }
.picker-heading p, .picker-footer p { color: var(--muted); font-size: 13px; }
.picker-search { display: flex; align-items: center; flex-wrap: wrap; gap: 8px; margin: 14px 0; font-size: 13px; }
.picker-search label, .candidate-select label { display: flex; align-items: center; gap: 6px; }
.picker-results { max-height: 40dvh; overflow: auto; min-height: 110px; padding: 2px; }
.picker-results fieldset { border: 0; padding: 0; min-width: 0; }
.picker-results legend { position: absolute; clip: rect(0,0,0,0); }
.candidate { padding: 12px; border: 1px solid var(--line); border-radius: 8px; margin-bottom: 8px; }
.candidate.chosen { border-color: var(--teacher-border); background: var(--teacher-quiet); }
.candidate-select { display: flex; align-items: center; justify-content: space-between; flex-wrap: wrap; gap: 8px; margin-bottom: 10px; min-height: 36px; font-size: 13px; }
.score-input input, .selection-summary input { width: 85px; }
.picker-state { color: var(--muted); font-size: 13px; padding: 22px 8px; }
.pagination { display: flex; align-items: center; justify-content: center; gap: 8px; margin: 10px 0; font-size: 13px; }
.selection-summary { max-height: 130px; overflow: auto; padding: 10px; margin-top: 10px; border-radius: 8px; background: var(--teacher-quiet); font-size: 13px; }
.selection-summary label { display: flex; align-items: center; gap: 6px; margin-top: 6px; }
.selection-summary label > span { flex: 1; overflow: hidden; text-overflow: ellipsis; white-space: nowrap; }
.picker-footer { align-items: center; border-top: 1px solid var(--line); margin-top: 12px; padding-top: 12px; }
.picker-footer p span { display: block; color: #98511d; }
.picker-footer > div { display: flex; gap: 8px; }
</style>
