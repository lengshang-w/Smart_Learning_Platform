<script setup>
import { computed, onMounted, ref } from 'vue'
import { teachingRequest } from '../api.js'

const endpoint = '/api/teacher/course-categories'
const categories = ref([])
const selectedId = ref('')
const detail = ref(null)
const loading = ref(true)
const detailLoading = ref(false)
const busy = ref(false)
const listError = ref('')
const detailError = ref('')
const formError = ref('')
const notice = ref('')
const form = ref('')
const name = ref('')
const query = ref('')
let selection = 0

const points = computed(() => detail.value?.knowledgeSet?.points || [])
const visiblePoints = computed(() => {
  const keyword = query.value.trim().toLowerCase()
  return points.value.filter(point => point.name.toLowerCase().includes(keyword) || point.pointId.toLowerCase().includes(keyword))
})
const formLabels = { category: '新增类别', set: '创建知识点集', point: '新增知识点' }
const dateFormat = new Intl.DateTimeFormat('zh-CN', { dateStyle: 'medium', timeStyle: 'short' })

function pointDate(value) {
  const date = new Date(value)
  return value && !Number.isNaN(date.getTime()) ? dateFormat.format(date) : '—'
}

function categoryPath(id) {
  return `${endpoint}/${encodeURIComponent(id)}`
}

function openForm(kind) {
  formError.value = ''
  notice.value = ''
  name.value = kind === 'set' ? [...detail.value.name].slice(0, 124).join('') + '知识点集' : ''
  form.value = kind
}

function closeForm() {
  form.value = ''
  formError.value = ''
}

async function selectCategory(id) {
  const current = ++selection
  selectedId.value = id
  detail.value = null
  query.value = ''
  detailError.value = ''
  notice.value = ''
  closeForm()
  detailLoading.value = true
  try {
    const result = await teachingRequest(categoryPath(id))
    if (current === selection) detail.value = result
  } catch (error) {
    if (current === selection) detailError.value = error.message
  } finally {
    if (current === selection) detailLoading.value = false
  }
}

async function loadCategories() {
  loading.value = true
  listError.value = ''
  try {
    const result = await teachingRequest(endpoint)
    categories.value = result.items
    if (categories.value.length) await selectCategory(categories.value[0].categoryId)
  } catch (error) {
    listError.value = error.message
  } finally {
    loading.value = false
  }
}

async function save() {
  if (!name.value.trim() || busy.value) return
  const kind = form.value
  const body = { name: name.value.trim() }
  busy.value = true
  formError.value = ''
  try {
    if (kind === 'category') {
      const created = await teachingRequest(endpoint, { method: 'POST', body })
      categories.value.push(created)
      await selectCategory(created.categoryId)
    } else {
      const path = categoryPath(selectedId.value) + (kind === 'set' ? '/knowledge-set' : '/knowledge-set/points')
      const updated = await teachingRequest(path, { method: 'POST', body })
      detail.value = updated
      const item = categories.value.find(category => category.categoryId === updated.categoryId)
      if (item) item.knowledgeSetName = updated.knowledgeSetName
      if (kind === 'point') query.value = ''
    }
    closeForm()
    notice.value = { category: '类别已创建。', set: '知识点集已创建。', point: '知识点已加入词库。' }[kind]
  } catch (error) {
    formError.value = error.message
  } finally {
    busy.value = false
  }
}

async function copyId(id) {
  try {
    await navigator.clipboard.writeText(id)
    notice.value = '已复制知识点 ID。'
  } catch {
    notice.value = '无法访问剪贴板，请选中 ID 后复制。'
  }
}

onMounted(loadCategories)
</script>

<template>
  <div class="category-page">
    <header class="page-heading"><h1>课程类别</h1></header>
    <div class="category-layout">
      <section class="panel category-list" aria-label="类别列表">
        <div class="heading-row">
          <h2>类别列表</h2>
          <button type="button" class="primary" :disabled="loading || busy" @click="openForm('category')">新增类别</button>
        </div>
        <form v-if="form === 'category'" class="editor" @submit.prevent="save">
          <label for="category-name">类别名称</label>
          <div class="form-row">
            <input id="category-name" v-model="name" required maxlength="128" :disabled="busy">
            <button type="submit" class="primary" :disabled="busy || !name.trim()">创建</button>
            <button type="button" :disabled="busy" @click="closeForm">取消</button>
          </div>
          <p v-if="formError" role="alert" class="error">{{ formError }}</p>
        </form>
        <p v-if="loading" role="status">正在加载课程类别…</p>
        <p v-else-if="listError" role="alert" class="error">{{ listError }} <button type="button" @click="loadCategories">重试</button></p>
        <p v-else-if="!categories.length" class="muted">暂无课程类别。</p>
        <ul v-else>
          <li v-for="category in categories" :key="category.categoryId">
            <button type="button" class="teacher-row category-choice" :aria-pressed="selectedId === category.categoryId"
              :disabled="busy" @click="selectCategory(category.categoryId)">
              <strong>{{ category.name }}</strong>
              <span>{{ category.knowledgeSetName || '尚未创建知识点集' }}</span>
            </button>
          </li>
        </ul>
      </section>
      <section class="panel category-detail" aria-label="类别知识点集">
        <p v-if="detailLoading" role="status">正在加载类别…</p>
        <p v-else-if="detailError" role="alert" class="error">{{ detailError }} <button type="button" @click="selectCategory(selectedId)">重试</button></p>
        <p v-else-if="!detail" class="muted">请选择一个课程类别。</p>
        <template v-else>
          <header class="detail-heading">
            <h2>{{ detail.name }}</h2>
            <p class="muted">负责人：{{ detail.ownerName || '待指定' }}<span v-if="detail.canManage">（你）</span></p>
          </header>
          <div class="heading-row set-heading">
            <div>
              <h3>{{ detail.knowledgeSet?.name || '知识点集' }}</h3>
              <p v-if="detail.knowledgeSet" class="muted">{{ points.length }} 条 · 修订 {{ detail.knowledgeSet.revision }}</p>
            </div>
            <button v-if="detail.canManage && detail.knowledgeSet" type="button" class="primary" :disabled="busy" @click="openForm('point')">新增知识点</button>
            <button v-else-if="detail.canManage" type="button" class="primary" :disabled="busy" @click="openForm('set')">创建知识点集</button>
          </div>
          <form v-if="form === 'set' || form === 'point'" class="editor" @submit.prevent="save">
            <label for="point-name">{{ form === 'set' ? '知识点集名称' : '知识点中文名称' }}</label>
            <div class="form-row">
              <input id="point-name" v-model="name" required maxlength="128" :disabled="busy">
              <button type="submit" class="primary" :disabled="busy || !name.trim()">{{ formLabels[form] }}</button>
              <button type="button" :disabled="busy" @click="closeForm">取消</button>
            </div>
            <p v-if="formError" role="alert" class="error">{{ formError }}</p>
          </form>
          <p v-if="!detail.knowledgeSet" class="muted">尚未创建知识点集。</p>
          <p v-else-if="!points.length" class="muted">知识点集为空。</p>
          <template v-else>
            <label class="search">搜索知识点<input v-model="query" type="search" placeholder="输入中文名称或 ID"></label>
            <div v-if="visiblePoints.length" class="table-scroll">
              <table class="teacher-data-table">
                <thead><tr><th scope="col">中文名称</th><th scope="col">知识点 ID</th><th scope="col">加入时间</th></tr></thead>
                <tbody>
                  <tr v-for="point in visiblePoints" :key="point.pointId">
                    <td>{{ point.name }}</td>
                    <td><code>{{ point.pointId }}</code> <button type="button" class="copy" :aria-label="`复制 ${point.name} 的 ID`" @click="copyId(point.pointId)">复制</button></td>
                    <td class="date">{{ pointDate(point.createdAt) }}</td>
                  </tr>
                </tbody>
              </table>
            </div>
            <p v-else class="muted">未找到匹配的知识点。</p>
          </template>
        </template>
        <p v-if="notice" role="status" class="notice">{{ notice }}</p>
      </section>
    </div>
  </div>
</template>

<style scoped>
.page-heading { margin-bottom: 20px; }
.page-heading h1 { margin: 0; }
.category-layout { display: grid; grid-template-columns: minmax(250px, 0.8fr) minmax(0, 2fr); gap: 18px; align-items: start; }
.category-list, .category-detail { min-width: 0; padding: 20px; }
.heading-row, .form-row { display: flex; align-items: center; gap: 8px; flex-wrap: wrap; }
.heading-row { justify-content: space-between; }
h2, h3 { margin: 0; overflow-wrap: anywhere; }
.category-list h2, h3 { font-size: 16px; }
.category-list ul { list-style: none; margin: 14px 0 0; padding: 0; display: grid; gap: 6px; }
button, input { border: 1px solid var(--line); border-radius: 8px; padding: 8px 10px; background: white; color: var(--ink); font: inherit; font-size: 13px; }
button { cursor: pointer; }
button:disabled { cursor: default; opacity: 0.6; }
.primary { background: #1953a5; color: white; border-color: #1953a5; }
.category-choice { width: 100%; display: grid; gap: 5px; text-align: left; padding: 11px 12px; overflow-wrap: anywhere; }
.category-choice[aria-pressed="true"] { background: #eff6ff; border-color: #80a9df; color: #174882; }
.category-choice span, .muted, .search { color: var(--muted); font-size: 13px; }
.detail-heading { border-bottom: 1px solid var(--line); margin-bottom: 16px; padding-bottom: 8px; }
.detail-heading h2 { font-size: 22px; }
.set-heading p { margin: 5px 0 0; }
.editor { padding: 12px; border: 1px solid var(--line); border-radius: 8px; margin: 12px 0; }
.editor label { display: block; font-size: 13px; margin-bottom: 6px; }
.form-row input { flex: 1 1 140px; min-width: 0; }
.search { display: grid; gap: 5px; max-width: 350px; margin: 16px 0 10px; }
.table-scroll { overflow: auto; max-height: 560px; }
table { width: 100%; border-collapse: collapse; font-size: 13px; }
th, td { padding: 10px 8px; text-align: left; border-bottom: 1px solid var(--line); }
th { position: sticky; top: 0; background: white; color: var(--muted); font-weight: 600; }
td code { font-size: 12px; overflow-wrap: anywhere; }
.date { white-space: nowrap; }
.copy { padding: 3px 6px; color: #1953a5; }
.error, .notice { font-size: 13px; }
.error { color: #a52a21; }
.notice { color: #246645; }
@media (max-width: 950px) { .category-layout { grid-template-columns: minmax(0, 1fr); } }
</style>
