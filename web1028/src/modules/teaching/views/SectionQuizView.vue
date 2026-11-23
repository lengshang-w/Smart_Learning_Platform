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
    <router-link class="back-link" :to="{ path: '/teacher/courses', query: { courseId: data?.courseId, sectionId: route.params.sectionId } }">← 返回课程资源绑定</router-link>
    <div class="page-heading"><div><p class="eyebrow">SECTION QUIZ</p><h1>查看测验</h1><p class="page-description">{{ data ? `${data.courseName} / ${data.sectionTitle}` : '读取小节测验' }}</p></div></div>
    <p v-if="loading" class="quiz-state panel" role="status">正在读取测验…</p>
    <div v-else-if="error && !data" class="quiz-state panel" role="alert"><p>{{ error }}</p><button class="secondary-button" @click="load">重试</button></div>
    <template v-else-if="data">
      <p v-if="error" class="error-note" role="alert">{{ error }}</p><p v-if="notice" class="success-note" role="status">{{ notice }}</p>
      <p v-if="data.learningScope?.message" class="info-note">{{ data.learningScope.message }}</p>
      <p v-if="data.questionBank.message" class="info-note">{{ data.questionBank.message }}</p>
      <div v-if="data.items.length" class="quiz-actions">
        <button class="secondary-button existing-question-button" :disabled="saving || !data.editable" @click="openPicker">添加已有题目</button>
        <button class="primary-button" :disabled="saving || !data.editable" @click="newQuestion">新建题目</button>
      </div>
      <section class="panel quiz-overview"><div><span class="quiz-icon"><AppIcon name="list" :size="22" /></span><div><h2>{{ data.quiz?.title || `${data.sectionTitle} · 小节测验` }}</h2><p>{{ data.items.length ? '按题序展示本节测验内容' : '从同类别题库中选择题目，组成小节测验' }}</p></div></div><div class="quiz-stats"><span><strong>{{ data.items.length }}</strong> 道题</span><i></i><span>总分 <strong>{{ score(data.totalScore) }}</strong></span></div></section>
      <section v-if="!data.items.length" class="panel quiz-empty"><span class="empty-mark"><AppIcon name="edit" :size="30" /></span><h2>本小节暂无测验题目</h2><p>选择已有题目或新建题目，并填写本次测验分值。</p>
        <div class="item-actions">
          <button class="secondary-button existing-question-button" :disabled="saving || !data.editable" @click="openPicker">添加已有题目</button>
          <button class="primary-button" :disabled="saving || !data.editable" @click="newQuestion">新建题目</button>
        </div></section>
      <ol v-if="data.items.length" class="quiz-items"><li v-for="item in data.items" :key="item.questionId" class="panel quiz-item"><header><span class="question-number">第 {{ item.sortOrder }} 题</span><div class="item-actions"><label>分值 <input v-model.number="scores[item.questionId]" type="number" min="0.0001" step="any" :disabled="saving" /></label><button class="secondary-button" :disabled="saving || scores[item.questionId] === item.maxScore" @click="editItem(item)">保存分值</button><button class="secondary-button" :disabled="saving" @click="editItem(item, true)">移除题目</button></div></header><p v-if="item.outOfScope" class="error-note">超范围 · {{ item.outOfScopePoints.map(point => point.name).join('、') || '题目未配置知识点' }}</p><QuizQuestion :question="item" /></li></ol>
    </template>
    <dialog ref="dialog" class="question-picker" aria-labelledby="question-picker-title" @cancel="closePicker">
      <header class="picker-heading"><div><p class="eyebrow">QUESTION BANK</p><h2 id="question-picker-title">添加题目</h2><p>选择当前课程类别的题目，填写分值后确认。</p></div><button class="close-picker" aria-label="关闭选题" :disabled="saving" @click="closePicker">×</button></header>
      <form class="picker-search" @submit.prevent="search(true)"><label><input v-model="withinScope" type="checkbox" :disabled="saving" @change="search(true)" />学习范围内</label><label for="question-search" class="search-label">搜索题干</label><input id="question-search" v-model="keyword" maxlength="200" placeholder="输入题干关键词" :disabled="saving" /><button class="secondary-button" :disabled="saving || searching">搜索</button></form>
      <p v-if="pickerError" role="alert" class="error-note">{{ pickerError }}</p><p v-if="pickerMessage" class="info-note">{{ pickerMessage }}</p>
      <div class="picker-results"><p v-if="searching" class="picker-state" role="status">正在读取题库…</p><p v-else-if="!candidates.length" class="picker-state">{{ pickerMessage || '当前类别下暂无匹配题目。' }}</p><fieldset v-else :disabled="saving"><legend class="search-label">题库题目</legend><article v-for="item in candidates" :key="item.questionId" class="candidate" :class="{ chosen: selection[item.questionId] }"><div class="candidate-select"><label><input type="checkbox" :checked="!!selection[item.questionId]" :disabled="item.assigned || saving" @change="toggle(item, $event.target.checked)" /><span>{{ item.assigned ? '已在测验中' : '选择此题' }}</span></label><label v-if="selection[item.questionId]" class="score-input">本题分值 <input v-model.number="selection[item.questionId].maxScore" type="number" min="0.0001" step="any" required placeholder="填写分值" :aria-label="`题目 ${item.questionId} 的分值`" /> 分</label></div><p v-if="item.outOfScope" class="error-note">超范围<span v-if="item.outOfScopePoints.length"> · {{ item.outOfScopePoints.map(point => point.name).join('、') }}</span><span v-else> · 题目未配置知识点</span></p><QuizQuestion :question="item" /></article></fieldset></div>
      <div v-if="total > 20" class="pagination"><button class="secondary-button" :disabled="page <= 1 || searching || saving" @click="page--; search()">上一页</button><span>{{ page }} / {{ Math.ceil(total / 20) }} · 共 {{ total }} 题</span><button class="secondary-button" :disabled="page * 20 >= total || searching || saving" @click="page++; search()">下一页</button></div>
      <div v-if="selected.length" class="selection-summary"><span>已选 {{ selected.length }} 题</span><label v-for="(item, index) in selected" :key="item.questionId"><span :title="item.stem">{{ index + 1 }}. {{ item.stem }}{{ item.outOfScope ? "（超范围）" : "" }}</span><input v-model.number="item.maxScore" type="number" min="0.0001" step="any" placeholder="分值" :disabled="saving" :aria-label="`已选题目 ${item.questionId} 的分值`" /> 分</label></div>
      <footer class="picker-footer"><p>按选择顺序追加到末尾，已有题目保持原顺序。<span v-if="selected.length && !valid">请为每题填写大于 0 的分值。</span></p><div><button class="secondary-button" :disabled="saving" @click="closePicker">取消</button><button class="primary-button" :disabled="!valid || saving" @click="save">{{ saving ? '正在保存…' : `确认添加${selected.length ? `（${selected.length}）` : ''}` }}</button></div></footer>
    </dialog>
  </div>
</template>

<style scoped>
.existing-question-button{background:#1769aa;color:#fff}.existing-question-button:hover{background:#12558b}.existing-question-button:disabled{background:#e7e9f1;color:#9299ac}

.quiz-actions{display:flex;justify-content:flex-end;gap:10px;flex-wrap:wrap;margin-bottom:12px}

.item-actions{display:flex;gap:10px;align-items:center;flex-wrap:wrap}.item-actions input{width:80px;padding:7px;border:1px solid var(--line);border-radius:6px}.quiz-items{margin-top:16px!important}

.back-link{display:inline-block;font-size:11px;color:#8d85ac;margin-bottom:20px}.page-heading .primary-button{font-size:12px;white-space:nowrap}.quiz-overview{padding:23px 25px;display:flex;align-items:center;justify-content:space-between;gap:20px;margin-bottom:18px}.quiz-overview>div:first-child{display:flex;align-items:center;gap:14px}.quiz-icon,.empty-mark{display:grid;place-items:center;background:#f1eefb;color:#9083c9;border-radius:12px;width:47px;height:47px;flex-shrink:0}.quiz-overview h2{font-size:15px;font-weight:600;overflow-wrap:anywhere}.quiz-overview p{font-size:11px;line-height:1.8;color:var(--muted);margin-top:6px}.quiz-stats{display:flex;gap:18px;align-items:center;white-space:nowrap;font-size:12px;color:#959bad}.quiz-stats strong{font-size:21px;font-weight:500;color:#736593;margin:0 4px}.quiz-stats i{height:27px;width:1px;background:var(--line)}.quiz-empty{text-align:center;display:flex;align-items:center;flex-direction:column;padding:65px 20px}.empty-mark{width:64px;height:64px;border-radius:18px;margin-bottom:20px}.quiz-empty h2{font-size:17px;font-weight:500}.quiz-empty p{font-size:12px;line-height:1.9;color:var(--muted);margin:12px 0 23px}.quiz-items{list-style:none;padding:0;margin:0;display:grid;gap:16px}.quiz-item{padding:23px 25px}.quiz-item>header{display:flex;justify-content:space-between;margin-bottom:16px;padding-bottom:13px;border-bottom:1px solid #f0eef6}.question-number{font-size:12px;font-weight:600;color:#7b7293}.question-score{background:#f2eefb;color:#8473ab;font-size:12px;border-radius:6px;padding:5px 9px}.info-note,.error-note,.success-note{padding:12px 15px;font-size:12px;line-height:1.8;border-radius:8px;margin-bottom:14px;background:#f9f7ef;color:#9b8860}.error-note{background:#fff2f4;color:#b75c6e}.success-note{background:#eff7f1;color:#6b9879}.quiz-state{padding:35px;color:var(--muted);font-size:13px}.quiz-state button{margin-top:15px}.question-picker{width:min(850px,calc(100vw - 36px));max-height:88dvh;border:1px solid var(--line);border-radius:15px;padding:24px;color:var(--ink);box-shadow:0 24px 100px #24213a30}.question-picker::backdrop{background:#27283f55}.picker-heading{display:flex;justify-content:space-between;gap:14px}.picker-heading h2{font-size:21px;margin:8px 0}.picker-heading p:last-child{font-size:12px;color:var(--muted);line-height:1.8}.close-picker{border:0;background:none;font-size:25px;color:#9c97ac;align-self:start}.picker-search{display:flex;gap:10px;align-items:center;margin:20px 0}.search-label{font-size:12px;color:#8c849e}.picker-search input{flex:1;min-width:0;padding:10px 12px;border:1px solid var(--line);border-radius:7px;font:inherit;font-size:13px}.picker-results{max-height:40dvh;overflow:auto;min-height:130px}.picker-results fieldset{border:0;padding:0;min-width:0}.picker-results legend{position:absolute;clip:rect(0,0,0,0)}.candidate{padding:18px;border:1px solid var(--line);border-radius:9px;margin-bottom:12px}.candidate.chosen{border-color:#bfb3de;background:#fdfcff}.candidate-select{display:flex;justify-content:space-between;align-items:center;gap:12px;margin-bottom:13px;min-height:34px}.candidate-select label{font-size:12px;color:#8a819d;display:flex;align-items:center;gap:8px}.candidate-select input[type=checkbox]{accent-color:#8d7cc1;width:15px;height:15px}.score-input input,.selection-summary input{width:90px;padding:7px;border:1px solid #ded8ed;border-radius:6px;font:inherit;font-size:12px;background:#fff;color:var(--ink)}.picker-state{font-size:13px;color:var(--muted);text-align:center;padding:40px 12px;line-height:1.9}.pagination{display:flex;justify-content:center;align-items:center;gap:16px;font-size:12px;color:var(--muted);margin:12px 0}.selection-summary{padding:12px;background:#f7f5fc;border-radius:8px;margin-top:12px;max-height:130px;overflow:auto;font-size:11px;color:#8c7fa4}.selection-summary>span{display:block;margin-bottom:8px}.selection-summary label{display:flex;align-items:center;gap:8px;margin-top:6px}.selection-summary label>span{flex:1;overflow:hidden;text-overflow:ellipsis;white-space:nowrap}.selection-summary input{width:75px}.picker-footer{display:flex;justify-content:space-between;align-items:center;gap:16px;border-top:1px solid var(--line);margin-top:18px;padding-top:18px}.picker-footer p{font-size:10px;color:var(--muted);line-height:1.9}.picker-footer p span{display:block;color:#ad735d}.picker-footer>div{display:flex;gap:8px;white-space:nowrap}button:disabled{opacity:.5;cursor:not-allowed}@media(max-width:600px){.quiz-overview{padding:18px;align-items:start;flex-direction:column}.quiz-stats{align-self:end}.quiz-item{padding:18px}.question-picker{padding:18px}.picker-search{flex-wrap:wrap}.search-label{width:100%}.candidate-select{align-items:start;flex-wrap:wrap}.candidate{padding:14px}.picker-footer{align-items:stretch;flex-direction:column}.picker-footer>div{justify-content:end}.page-heading{align-items:center}.page-heading h1{font-size:22px}}
</style>
