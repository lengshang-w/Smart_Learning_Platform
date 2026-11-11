<script setup>
import { nextTick, onBeforeUnmount, onMounted, ref, watch } from 'vue'

const props = defineProps({ modelValue: { type: Boolean, default: false }, categoryId: { type: String, default: '' } })
const emit = defineEmits(['update:modelValue', 'confirm'])
const dialog = ref(null), keyword = ref(''), page = ref(1), total = ref(0)
const items = ref([]), selected = ref(null), loading = ref(false), error = ref('')
const pageSize = 10
let controller, generation = 0
const formatTime = ms => `${String(Math.floor(ms / 60000)).padStart(2, '0')}:${String(Math.floor(ms / 1000) % 60).padStart(2, '0')}`

function cancelRequest() { generation += 1; controller?.abort(); controller = null }
async function load() {
  cancelRequest()
  const current = generation
  controller = new AbortController()
  const requestController = controller
  let timedOut = false
  const timeout = setTimeout(() => { timedOut = true; requestController.abort() }, 15000)
  loading.value = true; error.value = ''; items.value = []
  try {
    const query = new URLSearchParams({ page: String(page.value), pageSize: String(pageSize), keyword: keyword.value.trim() })
    if (props.categoryId) query.set('categoryId', props.categoryId)
    const response = await fetch(`/api/resources/published-videos?${query}`, { credentials: 'same-origin', signal: controller.signal })
    let data
    try { data = await response.json() }
    catch (failure) {
      if (requestController.signal.aborted) throw failure
      throw new Error('视频列表响应格式异常，请重试')
    }
    if (current !== generation) return
    if (!response.ok) throw new Error(data.message || data.detail || '无法读取正式视频，请稍后重试')
    if (!Array.isArray(data.items) || !Number.isInteger(data.total) || data.total < 0) throw new Error('视频列表响应格式异常，请重试')
    items.value = data.items; total.value = data.total
  } catch (failure) {
    if (current === generation && (failure.name !== 'AbortError' || timedOut)) {
      error.value = timedOut ? '读取超时，请检查后端服务后重试' : failure.message; total.value = 0
    }
  } finally { clearTimeout(timeout); if (current === generation) loading.value = false }
}
async function syncVisibility(open) {
  if (!open) { cancelRequest(); loading.value = false; if (dialog.value?.open) dialog.value.close(); return }
  keyword.value = ''; page.value = 1; total.value = 0; items.value = []; selected.value = null; error.value = ''
  await nextTick()
  if (!props.modelValue) return
  if (!dialog.value.open) dialog.value.showModal()
  await load()
}
function close() { cancelRequest(); if (dialog.value?.open) dialog.value.close(); emit('update:modelValue', false) }
async function search() { page.value = 1; await load() }
async function movePage(offset) { page.value += offset; await load() }
function choose(video) { selected.value = video }
function confirm() {
  if (!selected.value || loading.value || error.value) return
  // Selection is returned to B; this component never stores course bindings.
  emit('confirm', { ...selected.value, knowledgePoints: [...(selected.value.knowledgePoints || [])] })
  close()
}
watch(() => props.modelValue, syncVisibility)
watch(() => props.categoryId, () => { if (props.modelValue) syncVisibility(true) })
onMounted(() => { if (props.modelValue) syncVisibility(true) })
onBeforeUnmount(() => { cancelRequest(); if (dialog.value?.open) dialog.value.close() })
</script>

<template>
  <Teleport to="body">
    <dialog ref="dialog" class="video-picker" aria-label="选择正式视频资源" @cancel.prevent="close">
      <header class="picker-header"><div><h2>选择视频资源</h2><p>从已审核发布的视频中选择一项</p></div><button type="button" class="close-button" aria-label="关闭视频选择" @click="close">×</button></header>
      <form class="search-form" @submit.prevent="search">
        <label>视频名称<input v-model="keyword" maxlength="200" placeholder="输入视频名称" :disabled="loading" /></label>
        <button type="submit" :disabled="loading">查询</button>
      </form>
      <div class="picker-body" :aria-busy="loading">
        <p v-if="loading" class="state" role="status">正在读取正式视频…</p>
        <div v-else-if="error" class="state error" role="alert"><p>{{ error }}</p><button type="button" @click="load">重试</button></div>
        <p v-else-if="!items.length" class="state">暂无匹配的正式视频，可修改名称后查询。</p>
        <div v-else class="video-options" role="radiogroup" aria-label="正式视频列表">
          <label v-for="video in items" :key="video.videoId" class="video-option" :class="{ selected: selected?.videoId === video.videoId }">
            <input type="radio" name="published-video-selection" :checked="selected?.videoId === video.videoId" @change="choose(video)" />
            <span class="video-meta"><strong>{{ video.title }}</strong><span>{{ formatTime(video.durationMs) }} · 已发布</span><span class="points">知识点：{{ video.knowledgePoints?.join('、') || '暂无知识点信息' }}</span></span>
          </label>
        </div>
      </div>
      <nav class="picker-pagination" aria-label="视频列表分页">
        <span>共 {{ total }} 项 · 第 {{ page }} 页</span><div><button type="button" :disabled="loading || page <= 1" @click="movePage(-1)">上一页</button><button type="button" :disabled="loading || page * pageSize >= total" @click="movePage(1)">下一页</button></div>
      </nav>
      <footer><p aria-live="polite">{{ selected ? `已选：${selected.title}` : '请选择一个视频' }}</p><div><button type="button" @click="close">取消</button><button type="button" class="confirm-button" :disabled="!selected || loading || !!error" @click="confirm">确认选择</button></div></footer>
    </dialog>
  </Teleport>
</template>

<style scoped>
.video-picker{width:min(720px,calc(100vw - 32px));max-height:calc(100dvh - 48px);padding:0;border:0;border-radius:16px;color:#172337;background:#fff;box-shadow:0 24px 90px #13233740;overflow:auto}.video-picker::backdrop{background:#14243a80}.picker-header{display:flex;justify-content:space-between;align-items:flex-start;padding:24px 26px 18px;border-bottom:1px solid #e8ecf2}.picker-header h2{margin:0;font-size:20px}.picker-header p{font-size:13px;color:#6b7789;margin:8px 0 0}.video-picker button{border:1px solid #dce3ec;background:#fff;border-radius:7px;padding:8px 14px;cursor:pointer;font:inherit;font-size:13px}.video-picker button:disabled{opacity:.45;cursor:default}.video-picker .close-button{border:0;font-size:25px;padding:0 4px;line-height:1}.search-form{display:flex;gap:12px;align-items:flex-end;padding:20px 26px}.search-form label{display:grid;gap:8px;font-size:13px;flex:1}.search-form input{border:1px solid #dce3ec;border-radius:7px;padding:10px 12px;font:inherit;min-width:0}.picker-body{min-height:160px;max-height:330px;overflow:auto;padding:0 26px}.state{padding:40px 0;text-align:center;color:#6b7789;font-size:14px}.error{color:#a33b2d}.video-options{display:grid;gap:10px;padding-bottom:12px}.video-option{display:flex;gap:12px;padding:15px;border:1px solid #e3e9f1;border-radius:10px;cursor:pointer}.video-option.selected{background:#f0f7ff;border-color:#4084e4}.video-meta{display:grid;gap:6px;min-width:0;overflow-wrap:anywhere}.video-meta strong{font-size:14px}.video-meta span{font-size:12px;color:#6b7789}.video-meta .points{line-height:1.6}.picker-pagination{display:flex;justify-content:space-between;align-items:center;padding:14px 26px;font-size:12px;color:#6b7789}.picker-pagination button+button,footer button+button{margin-left:8px}footer{display:flex;gap:16px;align-items:center;justify-content:space-between;padding:18px 26px;border-top:1px solid #e8ecf2}footer p{font-size:13px;overflow-wrap:anywhere;flex:1;margin:0}footer>div{flex-shrink:0}.video-picker .confirm-button{background:#246be4;color:#fff;border-color:#246be4}@media(max-width:520px){.picker-header,.search-form,.picker-pagination,footer{padding-left:16px;padding-right:16px}.picker-body{padding-left:16px;padding-right:16px}footer{align-items:flex-start;flex-direction:column}}
</style>
