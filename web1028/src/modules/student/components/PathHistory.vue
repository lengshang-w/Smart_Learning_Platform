<script setup>
import { ref } from 'vue'
import { learningRequest } from '../learning/api.js'

const data = ref(null), busy = ref(false), error = ref('')
async function load(before) {
  if (busy.value) return
  busy.value = true
  error.value = ''
  try {
    const path = '/api/student/learning-path/history' + (before ? '?before=' + before : '')
    const result = await learningRequest(path)
    data.value = before ? { ...result, items: [...data.value.items, ...result.items] } : result
  } catch (failure) {
    error.value = failure.status ? failure.message : '暂时无法读取排期记录。'
  } finally { busy.value = false }
}
function open(event) {
  if (event.target.open && !data.value) load()
}
</script>

<template>
  <details class="panel path-history" @toggle="open">
    <summary>查看历史排期</summary>
    <p>展示生成排期时保存的任务和学习预算。</p>
    <p v-if="error" role="alert">{{ error }} <button class="secondary-button" @click="load()">重试</button></p>
    <p v-if="busy" role="status">正在读取历史排期…</p>
    <template v-if="data">
      <button class="secondary-button" :disabled="busy" @click="load()">刷新历史</button>
      <p v-if="!data.items.length">还没有排期记录。</p>
      <details v-for="item in data.items" :key="item.revision">
        <summary>{{ item.dayKey }} · 版本 {{ item.revision }} · {{ item.budgetMinutes }} 分钟/天 · {{ item.tasks.length }} 项</summary>
        <ul v-if="item.tasks.length">
          <li v-for="task in item.tasks" :key="task.taskKey">
            {{ task.scheduleDay || '待安排' }} · {{ task.courseTitle }} · {{ task.title }}
            <span v-if="task.checked">（当时已勾选）</span>
          </li>
        </ul>
        <p v-else>该次排期没有学习任务。</p>
      </details>
      <button v-if="data.nextBefore" class="secondary-button" :disabled="busy" @click="load(data.nextBefore)">加载更早记录</button>
    </template>
  </details>
</template>

<style scoped>
.path-history { margin-top: 16px; padding: 18px 20px; }
summary { cursor: pointer; font-weight: 600; }
p, li { color: var(--muted); font-size: 13px; line-height: 1.7; }
details details { padding: 10px 0; font-size: 13px; }
ul { padding-left: 24px; }
</style>
