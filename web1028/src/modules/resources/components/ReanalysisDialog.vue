<script setup>
import { computed, onMounted, ref } from 'vue'
import { teachingRequest } from '../../teaching/api.js'
const props = defineProps({ videoId: { type: String, required: true }, categoryId: { type: String, required: true },
  reanalysis: { type: Boolean, default: true } })
const emit = defineEmits(['close', 'created'])
const dialog = ref(null), loading = ref(false), submitting = ref(false), error = ref('')
const points = ref([]), revision = ref(null), mode = ref('all'), selected = ref([]), search = ref(''), requirements = ref('')
const visiblePoints = computed(() => points.value.filter(point => point.name.includes(search.value.trim()) || point.pointId.includes(search.value.trim())))
let submittedConfiguration = '', requestKey = ''
async function load() {
  loading.value = true; error.value = ''; revision.value = null
  try {
    const data = await teachingRequest(`/api/teacher/course-categories/${encodeURIComponent(props.categoryId)}`)
    points.value = data.knowledgeSet?.points || []
    revision.value = data.knowledgeSet?.revision ?? null
    selected.value = selected.value.filter(id => points.value.some(point => point.pointId === id))
    if (!points.value.length) error.value = '该类别暂无知识点，请先维护候选集。'
  } catch (failure) { error.value = failure.message }
  finally { loading.value = false }
}
async function submit() {
  if (loading.value || submitting.value || revision.value === null || !points.value.length) return
  if (mode.value === 'subset' && !selected.value.length) { error.value = '请至少选择一个知识点。'; return }
  const configuration = JSON.stringify({ categoryId: props.categoryId, knowledgeRevision: revision.value,
    ...(mode.value === 'subset' ? { selectedPointIds: [...selected.value].sort() } : {}), additionalRequirements: requirements.value.trim() })
  if (configuration !== submittedConfiguration) { submittedConfiguration = configuration; requestKey = crypto.randomUUID() }
  submitting.value = true; error.value = ''
  try {
    await teachingRequest(`/api/resources/videos/${encodeURIComponent(props.videoId)}/analysis-tasks`, {
      method: 'POST', body: { ...JSON.parse(configuration), requestKey } })
    emit('created')
  } catch (failure) {
    if (failure.code === 'KNOWLEDGE_REVISION_CHANGED') {
      await load()
      error.value = '候选集已更新，已重新读取。请检查选择后再次确认提交。'
      submittedConfiguration = ''; requestKey = ''
    } else error.value = failure.message
  } finally { submitting.value = false }
}
function close() { if (!submitting.value) emit('close') }
onMounted(() => { dialog.value.showModal(); load() })
</script>

<template>
  <dialog ref="dialog" class="reanalysis-dialog" aria-labelledby="reanalysis-title" @cancel.prevent="close">
    <form @submit.prevent="submit">
      <h2 id="reanalysis-title">分析设置</h2>
      <p>本次使用最新类别知识点候选，确认提交后冻结。{{ reanalysis ? '新结果校验成功后替换当前草稿。' : '分析成功后生成待审核草稿。' }}失败重试沿用原任务输入。</p>
      <p v-if="loading" role="status">正在读取最新候选…</p>
      <template v-else>
        <div class="selection-heading"><span>候选版本：{{ revision ?? '未建立' }} · 共 {{ points.length }} 项</span><button type="button" :disabled="submitting" @click="load">刷新候选</button></div>
        <fieldset :disabled="submitting">
          <legend>本次知识点范围</legend>
          <label><input v-model="mode" type="radio" value="all">使用全部候选</label>
          <label><input v-model="mode" type="radio" value="subset">选择子集</label>
          <template v-if="mode === 'subset'">
            <input v-model="search" type="search" placeholder="搜索知识点名称或 ID" aria-label="搜索知识点">
            <p>已选 {{ selected.length }} 项。未选中的知识点不能用于标注；无合适候选时返回空标签，仍分析全片。</p>
            <div class="point-list">
              <label v-for="point in visiblePoints" :key="point.pointId">
                <input v-model="selected" type="checkbox" :value="point.pointId">
                <span>{{ point.name }} <small>{{ point.pointId }}</small></span>
              </label>
            </div>
            <p v-if="!visiblePoints.length">没有匹配的候选。</p>
          </template>
        </fieldset>
      </template>
      <label class="requirements">教师附加要求（可选，最多 2000 字）<textarea v-model="requirements" maxlength="2000" rows="4" :disabled="submitting" placeholder="例如：概括时重点说明逆矩阵存在的条件。" /></label>
      <p class="boundary">以下为教师对本次理解提出的附加要求，仅用于在平台规则内调整分析侧重点和表达。不得改变事实依据、全片分析范围、教学语义分段原则、原视频时间轴、本次冻结候选范围、标签数量和依据、整视频标签语义、 JSON 输出协议和完整性报告。与上述规则冲突的要求不执行。</p>
      <p>确认后将{{ reanalysis ? '再次' : '' }}调用模型，可能产生费用。</p>
      <p v-if="error" role="alert" class="error">{{ error }}</p>
      <div class="actions"><button type="button" :disabled="submitting" @click="close">取消</button><button type="submit" :disabled="loading || submitting || revision === null || !points.length">{{ submitting ? '提交中…' : reanalysis ? '确认并重新理解' : '确认并开始理解' }}</button></div>
    </form>
  </dialog>
</template>

<style scoped>
.reanalysis-dialog fieldset { min-inline-size: 0; }
.reanalysis-dialog .point-list { box-sizing: border-box; padding: 3px 8px; scrollbar-gutter: stable; }
.reanalysis-dialog .point-list label { display: grid; grid-template-columns: 16px minmax(0, 1fr); align-items: start; gap: 8px; padding-block: 6px; }
.reanalysis-dialog .point-list input { appearance: auto; box-sizing: border-box; display: block; width: 16px; height: 16px; margin: 2px 0 0; }
.reanalysis-dialog{width:min(720px,calc(100vw - 32px));max-height:85vh;box-sizing:border-box;overflow:auto;border:1px solid var(--line);border-radius:12px;padding:24px;color:var(--text);background:white}.reanalysis-dialog::backdrop{background:#0006}h2{margin-top:0;font-size:20px}p{font-size:13px;line-height:1.7;color:var(--muted)}fieldset{border:1px solid var(--line);border-radius:8px;margin:16px 0;padding:12px}fieldset>label{margin-right:16px}label{font-size:14px}input[type=search],textarea{box-sizing:border-box;width:100%;padding:10px;border:1px solid var(--line);border-radius:6px;margin-top:12px}input[type=checkbox],input[type=radio]{margin-right:6px}.point-list{max-height:240px;overflow:auto}.point-list label{display:block;padding:8px 0;overflow-wrap:anywhere}.point-list small{color:var(--muted)}.requirements{display:block}.boundary{background:#f5f7fb;padding:12px;border-radius:8px}.selection-heading,.actions{display:flex;align-items:center;justify-content:space-between;gap:12px}.selection-heading{font-size:13px}.actions{justify-content:flex-end}button{padding:8px 14px;border:1px solid var(--line);border-radius:6px;background:white;cursor:pointer}button:disabled{opacity:.5;cursor:default}.error{color:#b42318}
</style>
