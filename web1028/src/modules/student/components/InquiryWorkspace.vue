<script setup>
import { computed, onMounted, ref, watch } from 'vue'
import { sessionUser } from '../../../auth/session'
import { readDraft, writeDraft } from '../learning/drafts.js'
import { learningRequest } from '../learning/api.js'

const emit = defineEmits(['submitted'])
const labels = { question: '问题', plan: '方案', evidence: '证据', reflection: '反思' }
const groups = Object.keys(labels)
const key = 'zhixue.inquiry-draft:' + sessionUser.value.id
const draft = readDraft(key)
const catalog = ref(null), busy = ref(false), error = ref(''), loadError = ref(''), message = ref('')
const blank = () => ({ taskId: crypto.randomUUID(), revision: 1, courseId: '', title: '',
  responses: Object.fromEntries(groups.map(group => [group, ['', '', '', '']])) })
const valid = draft && typeof draft.taskId === 'string' && Number.isSafeInteger(draft.revision) &&
  draft.revision > 0 && typeof draft.courseId === 'string' && typeof draft.title === 'string' &&
  groups.every(group => Array.isArray(draft.responses?.[group]) && draft.responses[group].length === 4 &&
    draft.responses[group].every(value => typeof value === 'string'))
const form = ref(valid ? draft : blank())
const editorOpen = ref(Boolean(valid)), localError = ref(false)
const hasDraft = computed(() => form.value.revision > 1 || !!form.value.title ||
  Object.values(form.value.responses).some(group => group.some(Boolean)))
const courseAvailable = computed(() => catalog.value?.courses.some(course => course.courseId === form.value.courseId))

watch(form, value => {
  localError.value = !writeDraft(key, hasDraft.value || value.courseId ? value : null)
}, { deep: true, flush: 'sync' })

function reset() {
  form.value = blank()
  message.value = ''
  error.value = ''
}
function edit(task) {
  editorOpen.value = true
  form.value = { taskId: task.taskId, revision: task.revision + 1, courseId: task.courseId, title: task.title,
    responses: Object.fromEntries(Object.entries(task.responses).map(([group, items]) => [group, [...items]])) }
  message.value = ''
}
async function load() {
  loadError.value = ''
  try { catalog.value = await learningRequest('/api/student/inquiry-tasks') }
  catch (failure) { loadError.value = failure.status ? failure.message : '暂时无法读取探究记录。' }
}
async function submit() {
  busy.value = true; error.value = ''; message.value = ''
  try {
    const { taskId, ...payload } = form.value
    await learningRequest('/api/student/inquiry-tasks/' + encodeURIComponent(taskId) + '/submissions', payload)
    reset()
    message.value = '探究记录已提交。'
    emit('submitted')
    await load()
  } catch (failure) { error.value = failure.message }
  finally { busy.value = false }
}
onMounted(load)
</script>
<template>
  <section class="panel inquiry-workspace" aria-label="我的探究记录">
    <h2>我的探究记录</h2>
    <p>记录自己的问题、方案、证据与反思，提交后自动更新画像。</p>
    <p>课设拟定参数：每组4项，每项至少10个非空白字符且内容不重复计1级，按25%、25%、30%、20%加权。当前评分反映过程记录的完整程度。</p>
    <p v-if="error" role="alert">{{ error }}</p>
    <p v-if="loadError" role="alert">{{ loadError }} <button class="text-link" @click="load">重新读取</button></p><p v-if="message" role="status">{{ message }}</p>
    <template v-if="catalog">
      <details :open="editorOpen">
        <summary>填写或补充探究记录</summary>
        <p v-if="localError" role="alert">浏览器无法保留草稿，建议提交后再离开。</p>
        <p v-else-if="hasDraft">草稿已暂存在当前浏览器，刷新后可继续填写。</p>
        <form @submit.prevent="submit">
          <label>所属课程<select v-model="form.courseId" required :disabled="busy || form.revision > 1"><option value="">请选择课程</option><option v-for="course in catalog.courses" :key="course.courseId" :value="course.courseId">{{ course.title }}</option></select></label>
          <label>探究主题<input v-model="form.title" required maxlength="200" :disabled="busy"></label>
          <fieldset v-for="(fields, key) in catalog.rubric" :key="key" :disabled="busy">
            <legend>{{ labels[key] }}</legend>
            <label v-for="(name, index) in fields" :key="index">{{ name }}<textarea v-model="form.responses[key][index]" rows="2" maxlength="4000" /></label>
          </fieldset>
          <p v-if="form.courseId && !courseAvailable">该课程暂不可提交探究记录，草稿仍可查看。</p>
          <button class="primary-button" :disabled="busy || !courseAvailable" type="submit">{{ busy ? '正在提交…' : '提交探究记录' }}</button>
          <button class="secondary-button" type="button" :disabled="busy || !hasDraft" @click="reset">清空当前草稿</button>
        </form>
      </details>
      <ul><li v-for="task in catalog.tasks" :key="task.taskId">{{ task.title }} · 第{{ task.revision }}版 <button type="button" :disabled="busy || hasDraft" @click="edit(task)">补充记录</button></li></ul>
      <p v-if="!catalog.tasks.length">还没有提交探究记录。</p>
    </template>
  </section>
</template>
<style scoped>
.inquiry-workspace {padding:24px;margin:20px 0;overflow-wrap:anywhere} h2{font-size:18px} p,li{font-size:13px;line-height:1.8;color:var(--muted)}
label{display:block;font-size:13px;margin:12px 0} input,select,textarea{display:block;width:100%;box-sizing:border-box;padding:9px;border:1px solid var(--line);border-radius:6px;font:inherit;margin-top:5px}
fieldset{min-width:0;border:1px solid var(--line);margin:14px 0}button{margin:6px 8px 6px 0} summary{cursor:pointer}
</style>
