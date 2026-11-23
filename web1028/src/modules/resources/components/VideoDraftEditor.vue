<script setup>
import { computed, ref } from 'vue'

const props = defineProps({
  detail: { type: Object, required: true },
  categoryId: { type: String, required: true },
  getCurrentTime: { type: Function, required: true },
  seekTo: { type: Function, required: true },
})
const emit = defineEmits(['saved', 'cancel'])
const options = props.detail.editOptions
const durationMs = props.detail.durationMs
const videoPoints = ref([...(props.detail.content.videoKnowledgePoints || [])])
const segments = ref(props.detail.content.segments.map(segment => ({
  draftSegmentId: segment.draftSegmentId,
  title: segment.title,
  summary: segment.summary,
  knowledgePoints: [...segment.knowledgePoints],
  teachingRoles: [...segment.teachingRoles],
  presentationModes: [...segment.presentationModes],
  startInput: clock(segment.startMs),
  endInput: clock(segment.endMs),
})))
const saving = ref(false), notice = ref('')
const originalIds = new Set(props.detail.content.segments.map(segment => segment.draftSegmentId))

function clock(ms) {
  const seconds = Math.floor(ms / 1000)
  return `${String(Math.floor(seconds / 3600)).padStart(2, '0')}:${String(Math.floor(seconds / 60) % 60).padStart(2, '0')}:${String(seconds % 60).padStart(2, '0')}.${String(ms % 1000).padStart(3, '0')}`
}
function parseClock(value) {
  const match = /^(\d{2,}):([0-5]\d):([0-5]\d)(?:\.(\d{1,3}))?$/.exec(value.trim())
  if (!match) return null
  return ((Number(match[1]) * 60 + Number(match[2])) * 60 + Number(match[3])) * 1000 + Number((match[4] || '').padEnd(3, '0') || 0)
}
const ranges = computed(() => segments.value.map(segment => ({
  startMs: parseClock(segment.startInput), endMs: parseClock(segment.endInput),
})))
const validTimeline = computed(() => ranges.value.every((range, index) =>
  range.startMs !== null && range.endMs !== null && range.startMs < range.endMs &&
  range.endMs <= durationMs && (!index || range.startMs >= ranges.value[index - 1].endMs)))
const gaps = computed(() => {
  if (!validTimeline.value) return []
  const result = []
  let end = 0
  ranges.value.forEach((range, index) => {
    if (range.startMs > end) result.push({ startMs: end, endMs: range.startMs, beforeIndex: index - 1, insertIndex: index })
    end = range.endMs
  })
  if (end < durationMs) result.push({ startMs: end, endMs: durationMs, beforeIndex: ranges.value.length - 1, insertIndex: ranges.value.length })
  return result
})
function toggle(values, value, maximum, event) {
  const index = values.indexOf(value)
  if (index >= 0) values.splice(index, 1)
  else if (values.length < maximum) values.push(value)
  else { event.target.checked = false; notice.value = `最多选择 ${maximum} 项。` }
}
function usePlayerTime(segment, field) {
  const position = props.getCurrentTime()
  if (position === null || position < 0 || position > durationMs) {
    notice.value = '请先加载视频并将播放位置移到有效范围内。'
    return
  }
  segment[field] = clock(position)
}
function seekToStart(segment) {
  const start = parseClock(segment.startInput)
  if (start === null || start >= durationMs) { notice.value = '请先填写有效的片段起点。'; return }
  props.seekTo(start)
}
function merge(index) {
  if (ranges.value[index]?.endMs !== ranges.value[index + 1]?.startMs) {
    notice.value = '只能直接合并时间连续的相邻片段；请先处理两段之间的留白。'
    return
  }
  segments.value[index].endInput = segments.value[index + 1].endInput
  segments.value.splice(index + 1, 1)
  notice.value = '已合并时间范围，标题、概括和标签沿用靠前片段。'
}
function remove(index) {
  if (segments.value.length === 1) { notice.value = '草稿至少需要保留一个片段。'; return }
  segments.value.splice(index, 1)
  notice.value = '已移除片段；未覆盖的时间将作为留白。'
}
function addInGap(gap) {
  segments.value.splice(gap.insertIndex, 0, {
    draftSegmentId: null, startInput: clock(gap.startMs), endInput: clock(gap.endMs),
    title: '', summary: '', knowledgePoints: [], teachingRoles: [], presentationModes: [],
  })
  notice.value = '已在留白处新建片段，请填写内容并播放核对起止时间。'
}
function extendPrevious(gap) {
  if (gap.beforeIndex < 0) return
  segments.value[gap.beforeIndex].endInput = clock(gap.endMs)
  notice.value = '已将前一片段延长至本段留白的末尾，请核对该段实际讲授内容。'
}
async function save() {
  notice.value = ''
  if (!validTimeline.value) { notice.value = '请检查片段时间格式、顺序、重叠和视频时长。'; return }
  const deleted = [...originalIds].some(id => !segments.value.some(segment => segment.draftSegmentId === id))
  const longGaps = gaps.value.filter(gap => gap.endMs - gap.startMs > 15000)
  if ((deleted && gaps.value.length) || longGaps.length) {
    const description = gaps.value.map(gap => `${clock(gap.startMs)}—${clock(gap.endMs)}（${((gap.endMs - gap.startMs) / 1000).toFixed(3)} 秒${gap.endMs - gap.startMs > 15000 ? '，超过 15 秒' : ''}）`).join('\n')
    if (!window.confirm(`保存后，以下未覆盖时间将标为留白：\n${description}\n\n确认保存？`)) return
  }
  saving.value = true
  try {
    const response = await fetch(`/api/resources/analysis-results/${props.detail.resultId}/draft?categoryId=${encodeURIComponent(props.categoryId)}`, {
      method: 'PUT', credentials: 'same-origin', headers: { 'Content-Type': 'application/json' },
      body: JSON.stringify({ revision: props.detail.revision, videoKnowledgePoints: videoPoints.value,
        acknowledgeLongGaps: longGaps.length > 0,
        segments: segments.value.map((segment, index) => ({
          draftSegmentId: segment.draftSegmentId, startMs: ranges.value[index].startMs, endMs: ranges.value[index].endMs,
          title: segment.title, summary: segment.summary, knowledgePoints: segment.knowledgePoints,
          teachingRoles: segment.teachingRoles, presentationModes: segment.presentationModes,
        })) }),
    })
    const data = await response.json().catch(() => ({}))
    if (!response.ok) throw new Error(data.message || data.detail || '草稿保存失败')
    emit('saved')
  } catch (error) { notice.value = error.message }
  finally { saving.value = false }
}
</script>

<template>
  <section class="draft-editor" aria-label="编辑视频理解草稿">
    <h3>调整理解草稿</h3>
    <p>时间格式为 HH:MM:SS.mmm。可播放视频，再用“取当前播放位置”设置边界。未覆盖时间作为留白保存。</p>
    <p v-if="notice" class="editor-notice" role="status">{{ notice }}</p>
    <fieldset><legend>整视频知识点（最多 {{ options.maxVideoKnowledgePoints }} 项）</legend>
      <label v-for="point in options.knowledgePoints" :key="point.candidate_id"><input type="checkbox" :checked="videoPoints.includes(point.name)" @change="toggle(videoPoints, point.name, options.maxVideoKnowledgePoints, $event)" />{{ point.name }}</label>
    </fieldset>
    <article v-for="(segment, index) in segments" :key="segment.draftSegmentId || segment" class="edit-segment">
      <div class="segment-heading"><h4>片段 {{ index + 1 }}</h4><div>
        <button type="button" @click="seekToStart(segment)">定位播放到起点</button>
        <button type="button" :disabled="segments.length <= 1" @click="remove(index)">删除</button>
        <button v-if="index < segments.length - 1" type="button" :disabled="ranges[index]?.endMs !== ranges[index + 1]?.startMs" @click="merge(index)">与下一段合并</button>
      </div></div>
      <div class="time-fields"><label>起点<input v-model="segment.startInput" placeholder="00:00:00.000" /></label><button type="button" @click="usePlayerTime(segment, 'startInput')">取当前播放位置</button>
        <label>终点<input v-model="segment.endInput" placeholder="00:01:47.183" /></label><button type="button" @click="usePlayerTime(segment, 'endInput')">取当前播放位置</button></div>
      <label class="full-field">标题<input v-model="segment.title" maxlength="200" /></label>
      <label class="full-field">概括<textarea v-model="segment.summary" maxlength="2000" rows="3"></textarea></label>
      <fieldset><legend>知识点（最多 {{ options.maxLabelsPerField }} 项）</legend><label v-for="point in options.knowledgePoints" :key="point.candidate_id"><input type="checkbox" :checked="segment.knowledgePoints.includes(point.name)" @change="toggle(segment.knowledgePoints, point.name, options.maxLabelsPerField, $event)" />{{ point.name }}</label></fieldset>
      <fieldset><legend>教学作用（最多 {{ options.maxLabelsPerField }} 项）</legend><label v-for="role in options.teachingRoles" :key="role"><input type="checkbox" :checked="segment.teachingRoles.includes(role)" @change="toggle(segment.teachingRoles, role, options.maxLabelsPerField, $event)" />{{ role }}</label></fieldset>
      <fieldset><legend>呈现方式（最多 {{ options.maxLabelsPerField }} 项）</legend><label v-for="mode in options.presentationModes" :key="mode"><input type="checkbox" :checked="segment.presentationModes.includes(mode)" @change="toggle(segment.presentationModes, mode, options.maxLabelsPerField, $event)" />{{ mode }}</label></fieldset>
    </article>
    <p v-if="!validTimeline" class="editor-notice">片段时间格式、顺序或范围有误，请先修正。</p>
    <section v-else-if="gaps.length" class="gaps"><h4>未覆盖时间（保存后标为留白）</h4>
      <div v-for="gap in gaps" :key="`${gap.startMs}-${gap.endMs}`" class="gap-row">
        <span>{{ clock(gap.startMs) }}—{{ clock(gap.endMs) }} · {{ ((gap.endMs - gap.startMs) / 1000).toFixed(3) }} 秒 <strong v-if="gap.endMs - gap.startMs > 15000">超过 15 秒</strong></span>
        <div><button v-if="gap.beforeIndex >= 0" type="button" @click="extendPrevious(gap)">延长前一片段</button><button type="button" @click="addInGap(gap)">在留白处新建片段</button></div>
      </div>
    </section>
    <div class="editor-actions"><button type="button" :disabled="saving" @click="emit('cancel')">取消</button><button type="button" class="primary-button" :disabled="saving || !validTimeline" @click="save">{{ saving ? '正在保存…' : '保存草稿' }}</button></div>
  </section>
</template>

<style scoped>
.draft-editor{margin:20px 0;padding:20px;border:1px solid var(--line);border-radius:10px;background:#fafcff}.draft-editor h3{margin:0 0 8px;font-size:17px}.draft-editor p{font-size:13px;line-height:1.7}.editor-notice{padding:10px;background:#fff4d8;color:#6f4d00}.draft-editor fieldset{border:1px solid var(--line);border-radius:8px;margin:14px 0;padding:12px;display:flex;gap:10px 16px;flex-wrap:wrap}.draft-editor legend{font-size:13px;font-weight:600}.draft-editor fieldset label{display:inline-flex;align-items:center;gap:5px;font-size:13px}.draft-editor input[type=checkbox]{width:auto}.edit-segment{padding:18px 0;border-top:1px solid var(--line)}.segment-heading,.gap-row,.editor-actions{display:flex;align-items:center;justify-content:space-between;gap:12px;flex-wrap:wrap}.segment-heading h4,.gaps h4{margin:0;font-size:15px}.time-fields{display:grid;grid-template-columns:minmax(140px,1fr) auto minmax(140px,1fr) auto;gap:10px;align-items:end;margin:12px 0}.time-fields label,.full-field{display:grid;gap:6px;font-size:13px}.draft-editor input:not([type=checkbox]),.draft-editor textarea{width:100%;box-sizing:border-box;border:1px solid var(--line);border-radius:6px;padding:8px;background:white}.full-field{margin:12px 0}.draft-editor button{padding:8px 10px;border:1px solid var(--line);border-radius:6px;background:white;cursor:pointer}.draft-editor button:disabled{opacity:.5;cursor:default}.gap-row{padding:10px 0;border-top:1px solid var(--line);font-size:13px}.gap-row strong{color:#a24b00}.editor-actions{justify-content:flex-end;margin-top:20px}@media(max-width:700px){.time-fields{grid-template-columns:minmax(0,1fr) auto}}
.draft-editor .editor-actions button.primary-button{background:var(--brand);border-color:var(--brand);color:#fff;font-weight:600}
.draft-editor .editor-actions button.primary-button:disabled{background:#e6e8f1;border-color:#dce1ec;color:#59637a;opacity:1}
</style>
