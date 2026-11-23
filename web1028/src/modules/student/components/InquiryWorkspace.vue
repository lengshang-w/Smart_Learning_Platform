<script setup>
import { onMounted, ref } from 'vue'
import { learningRequest } from '../learning/api.js'
const emit = defineEmits(['submitted'])
const catalog = ref(null), busy = ref(false), error = ref(''), message = ref('')
const labels = { question: '问题', plan: '方案', evidence: '证据', reflection: '反思' }
const taskId = ref(''), revision = ref(1), courseId = ref(''), title = ref('')
const responses = ref({})
const editorOpen = ref(false)
function reset() {
  taskId.value = crypto.randomUUID(); revision.value = 1; title.value = ''
  responses.value = Object.fromEntries(Object.keys(labels).map(key => [key, ['', '', '', '']]))
  message.value = ''
}
function edit(task) {
  editorOpen.value = true
  taskId.value = task.taskId; revision.value = task.revision + 1
  courseId.value = task.courseId; title.value = task.title
  responses.value = Object.fromEntries(Object.entries(task.responses).map(([key, items]) => [key, [...items]]))
  message.value = ''
}
async function load() { catalog.value = await learningRequest('/api/student/inquiry-tasks') }
async function submit() {
  busy.value = true; error.value = ''; message.value = ''
  try {
    await learningRequest('/api/student/inquiry-tasks/' + encodeURIComponent(taskId.value) + '/submissions',
      { revision: revision.value, courseId: courseId.value, title: title.value, responses: responses.value })
    await load(); reset(); message.value = '已提交并计算过程评分，画像已刷新。'; emit('submitted')
  } catch (e) { error.value = e.message }
  finally { busy.value = false }
}
onMounted(async () => { reset(); try { await load() } catch(e) { error.value = e.message } })
</script>
<template>
  <section class="panel inquiry-workspace" aria-label="我的探究记录">
    <h2>我的探究记录</h2>
    <p>记录自己的问题、方案、证据与反思，提交后自动更新画像。</p>
    <p>课设拟定参数：每组4项，每项至少10个非空白字符且内容不重复计1级，按25%、25%、30%、20%加权。当前评分反映过程记录的完整程度。</p>
    <p v-if="error" role="alert">{{ error }}</p><p v-if="message" role="status">{{ message }}</p>
    <template v-if="catalog">
      <details :open="editorOpen">
        <summary>填写或补充探究记录</summary>
        <form @submit.prevent="submit">
          <label>所属课程<select v-model="courseId" required :disabled="busy || revision > 1"><option value="">请选择课程</option><option v-for="course in catalog.courses" :key="course.courseId" :value="course.courseId">{{ course.title }}</option></select></label>
          <label>探究主题<input v-model="title" required maxlength="200" :disabled="busy"></label>
          <fieldset v-for="(fields, key) in catalog.rubric" :key="key" :disabled="busy">
            <legend>{{ labels[key] }}</legend>
            <label v-for="(name, index) in fields" :key="index">{{ name }}<textarea v-model="responses[key][index]" rows="2" maxlength="4000" /></label>
          </fieldset>
          <button class="primary-button" :disabled="busy || !catalog.courses.length" type="submit">{{ busy ? '正在提交…' : '提交探究记录' }}</button>
          <button class="secondary-button" type="button" :disabled="busy" @click="reset">新建记录</button>
        </form>
      </details>
      <ul><li v-for="task in catalog.tasks" :key="task.taskId">{{ task.title }} · 第{{ task.revision }}版 <button type="button" :disabled="busy" @click="edit(task)">补充记录</button></li></ul>
      <p v-if="!catalog.tasks.length">还没有提交探究记录。</p>
    </template>
  </section>
</template>
<style scoped>
.inquiry-workspace {padding:24px;margin:20px 0;overflow-wrap:anywhere} h2{font-size:18px} p,li{font-size:13px;line-height:1.8;color:var(--muted)}
label{display:block;font-size:13px;margin:12px 0} input,select,textarea{display:block;width:100%;box-sizing:border-box;padding:9px;border:1px solid var(--line);border-radius:6px;font:inherit;margin-top:5px}
fieldset{min-width:0;border:1px solid var(--line);margin:14px 0}button{margin:6px 8px 6px 0} summary{cursor:pointer}
</style>
