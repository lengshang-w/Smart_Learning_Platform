<script setup>
import { computed, nextTick, onMounted, ref } from 'vue'
import { learningRequest } from '../learning/api.js'

const emit = defineEmits(['changed'])
const formatDate = new Intl.DateTimeFormat('sv-SE', { timeZone: 'Asia/Shanghai' })
const today = ref(formatDate.format(new Date()))
const items = ref([]), ready = ref(false), editing = ref(false), busy = ref(false)
const minutes = ref(null), error = ref(''), saved = ref(false), input = ref(null), editButton = ref(null)
const active = computed(() => items.value.find(item => item.effectiveDate <= today.value))
const pending = computed(() => items.value.find(item => item.effectiveDate > today.value))

async function load() {
  error.value = ''
  try {
    items.value = (await learningRequest('/api/student/learning-target')).items
    today.value = formatDate.format(new Date())
    ready.value = true
  } catch (failure) { error.value = failure.message }
}
async function startEdit() {
  minutes.value = pending.value?.minutes ?? active.value?.minutes ?? null
  editing.value = true
  saved.value = false
  await nextTick()
  input.value?.focus()
}
async function closeEdit() {
  editing.value = false
  await nextTick()
  editButton.value?.focus({ preventScroll: true })
}
async function save() {
  busy.value = true
  error.value = ''
  try {
    items.value = (await learningRequest('/api/student/learning-target', { minutes: minutes.value })).items
    today.value = formatDate.format(new Date())
    saved.value = true
    await closeEdit()
    emit('changed')
  } catch (failure) { error.value = failure.message }
  finally { busy.value = false }
}
onMounted(load)
</script>

<template>
  <section class="target" aria-label="每日学习目标">
    <div class="target-summary">
      <div>
        <h3>每日学习目标</h3>
        <template v-if="ready">
          <p v-if="active">当前 <strong>{{ active.minutes }} 分钟/天</strong></p>
          <p v-else>{{ pending ? '当前尚无生效目标' : '尚未设置' }}</p>
          <p v-if="pending">待生效 <strong>{{ pending.minutes }} 分钟/天</strong> · {{ pending.effectiveDate }} 起</p>
        </template>
        <p v-else-if="!error" role="status">正在读取学习目标…</p>
        <p v-if="saved" role="status">学习目标已保存。</p>
      </div>
      <button v-if="ready && !editing" ref="editButton" type="button" class="tertiary-button" @click="startEdit">
        {{ active || pending ? '修改学习目标' : '设置学习目标' }}
      </button>
    </div>
    <form v-if="editing" @submit.prevent="save">
      <label>每日目标（分钟） <input ref="input" v-model.number="minutes" type="number" min="1" max="1440" step="1" required :disabled="busy"></label>
      <button type="submit" class="primary-button" :disabled="busy">保存学习目标</button>
      <button type="button" class="secondary-button" :disabled="busy" @click="closeEdit">取消</button>
      <p>新目标从次日生效，用于投入与规律性评分。</p>
    </form>
    <p v-if="error" role="alert">{{ error }} <button class="secondary-button" v-if="!ready" type="button" @click="load">重试</button></p>
  </section>
</template>

<style scoped>
.target { border-block: 1px solid var(--line); padding-block: 10px; margin: 12px 0; }
.target-summary, form { display: flex; align-items: center; justify-content: space-between; flex-wrap: wrap; gap: 8px 12px; }
h3 { margin: 0 0 4px; font-size: .95rem; }
p { margin: 4px 0; color: var(--muted); font-size: .84rem; }
.target-summary { justify-content: flex-start; column-gap: 16px; }
.target-summary > div { display: flex; flex-wrap: wrap; gap: 4px 10px; align-items: baseline; }
.target-summary h3, .target-summary p { margin: 0; }
.target-summary strong { color: var(--ink); }
form { justify-content: flex-start; margin-top: 8px; }
form p { flex-basis: 100%; }
input { width: 95px; }
</style>
