<script setup>
import { computed, onMounted, ref, watch } from 'vue'
import { formatTime } from '../playback/controller.js'
import { learningRequest } from '../learning/api.js'
import { readDraft, writeDraft } from '../learning/drafts.js'

const props = defineProps({
  userId: { type: String, required: true },
  videoId: { type: String, required: true },
  videoTitle: { type: String, required: true },
  positionMs: { type: Number, required: true },
})
const emit = defineEmits(['seek'])
const key = 'zhixue.video-note-draft:' + JSON.stringify([props.userId, props.videoId])
const savedDraft = readDraft(key)
const content = ref(typeof savedDraft?.content === 'string' ? savedDraft.content : '')
const pending = ref(savedDraft?.pending || null)
const notes = ref([]), loading = ref(false), saving = ref(false)
const loadError = ref(''), saveError = ref(''), localError = ref(false), notice = ref('')
const endpoint = '/api/student/videos/' + encodeURIComponent(props.videoId) + '/notes'
const time = computed(() => pending.value?.positionMs ?? props.positionMs)

watch(content, value => {
  localError.value = !writeDraft(key, value || pending.value ? { content: value, pending: pending.value } : null)
}, { flush: 'sync' })

async function load() {
  loading.value = true
  loadError.value = ''
  try { notes.value = (await learningRequest(endpoint)).items }
  catch (error) { loadError.value = error.status ? error.message : '暂时无法读取笔记。' }
  finally { loading.value = false }
}

async function save() {
  if ((!content.value.trim() && !pending.value) || saving.value) return
  saving.value = true
  saveError.value = ''; notice.value = ''
  pending.value ||= { noteId: crypto.randomUUID(), positionMs: props.positionMs, content: content.value.trim() }
  localError.value = !writeDraft(key, { content: content.value, pending: pending.value })
  try {
    const note = await learningRequest(endpoint, pending.value)
    if (!notes.value.some(item => item.noteId === note.noteId)) {
      notes.value = [...notes.value, note].sort((a, b) => a.positionMs - b.positionMs)
    }
    pending.value = null
    content.value = ''
    notice.value = '笔记已保存。'
  } catch (error) {
    if (error.status >= 400 && error.status < 500 && error.status !== 401) {
      pending.value = null
      localError.value = !writeDraft(key, { content: content.value, pending: null })
    }
    saveError.value = error.message
  } finally { saving.value = false }
}

function noteLink(positionMs) {
  const url = new URL('/', location.origin)
  url.hash = '/student/player?' + new URLSearchParams({ videoId: props.videoId, atMs: positionMs, source: 'direct' })
  return url.href
}

function exportNotes() {
  const sections = notes.value.map(note =>
    '## [' + formatTime(note.positionMs) + '](' + noteLink(note.positionMs) + ')\n\n' +
    note.content.split('\n').map(line => '> ' + line).join('\n'))
  const markdown = '# ' + props.videoTitle.replace(/[\r\n]+/g, ' ') + '\n\n' + sections.join('\n\n')
  const url = URL.createObjectURL(new Blob([markdown], { type: 'text/markdown;charset=utf-8' }))
  const link = document.createElement('a')
  link.href = url
  link.download = '学习笔记.md'
  link.click()
  setTimeout(() => URL.revokeObjectURL(url), 1000)
}

onMounted(load)
</script>

<template>
  <section class="video-notes" aria-label="学习笔记">
    <h3>学习笔记</h3>
    <form @submit.prevent="save">
      <label>笔记内容<textarea v-model="content" rows="3" maxlength="4000" :readonly="!!pending" /></label>
      <button class="secondary-button" :disabled="saving || loading || (!content.trim() && !pending)" type="submit">
        {{ saving ? '正在保存…' : pending ? '重试保存' : '记录 ' + formatTime(time) }}
      </button>
    </form>
    <p v-if="localError" role="alert">浏览器无法保留草稿，建议提交后再离开。</p>
    <p v-if="saveError" role="alert">{{ saveError }}</p>
    <p v-if="notice" role="status">{{ notice }}</p>
    <p v-if="loading" role="status">正在读取笔记…</p>
    <p v-else-if="loadError" role="alert">{{ loadError }} <button class="text-link" :disabled="saving" @click="load">重试</button></p>
    <p v-else-if="!notes.length">还没有该视频的学习笔记。</p>
    <ul v-if="notes.length">
      <li v-for="note in notes" :key="note.noteId">
        <button class="text-link" :aria-label="'定位笔记 ' + formatTime(note.positionMs)" @click="emit('seek', note.positionMs)">{{ formatTime(note.positionMs) }}</button>
        <p>{{ note.content }}</p>
      </li>
    </ul>
    <button v-if="notes.length && !loading && !loadError" class="secondary-button" @click="exportNotes">导出 Markdown</button>
  </section>
</template>

<style scoped>
.video-notes { border-top: 1px solid var(--line); padding: 18px 20px; }
h3 { margin: 0 0 12px; font-size: 16px; }
label { display: grid; gap: 6px; margin-bottom: 8px; font-size: 13px; }
textarea { width: 100%; padding: 8px; border: 1px solid var(--line); border-radius: 6px; resize: vertical; font: inherit; }
p { overflow-wrap: anywhere; color: var(--muted); font-size: 13px; white-space: pre-wrap; }
ul { padding: 0; list-style: none; }
li { border-top: 1px solid var(--line); padding: 8px 0; }
</style>
