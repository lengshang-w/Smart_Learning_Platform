<template>
  <div class="page">
    <div class="head">
      <div>
        <h2 class="page-title">资源中心</h2>
        <p class="page-sub">
          共 {{ all.length }} 条资源 · 覆盖 {{ coveredPoints }} 个知识点 · 推荐由「检索 + 规则 + 模型理由」三部分组成
        </p>
      </div>
      <el-button :icon="MagicStick" @click="drawer = true" :disabled="!trace.length">查看推荐过程</el-button>
    </div>

    <!-- 搜索 -->
    <div class="card search-card">
      <div class="search-row">
        <el-input
          v-model="query"
          size="large"
          placeholder="描述你想学什么，例如「梯度下降为什么发散」"
          :disabled="loading"
          @keyup.enter="runRecommend"
        >
          <template #prepend><el-icon><Search /></el-icon></template>
        </el-input>
        <el-button type="primary" size="large" :loading="loading" @click="runRecommend">推荐</el-button>
      </div>
      <div class="chips">
        <span class="muted">没有想法？</span>
        <el-tag v-for="c in hints" :key="c" size="small" effect="plain" @click="useHint(c)">{{ c }}</el-tag>
      </div>
    </div>

    <!-- 筛选 -->
    <div class="filters">
      <el-select v-model="point" placeholder="全部知识点" clearable size="small" style="width: 190px">
        <el-option v-for="p in pointOptions" :key="p.id" :label="p.name" :value="p.id" />
      </el-select>
      <el-select v-model="type" placeholder="全部类型" clearable size="small" style="width: 130px">
        <el-option label="视频" value="video" />
        <el-option label="文档" value="doc" />
        <el-option label="课件" value="slide" />
      </el-select>
      <el-select v-model="dur" placeholder="任意时长" clearable size="small" style="width: 130px">
        <el-option label="10 分钟内" value="s" />
        <el-option label="10–20 分钟" value="m" />
        <el-option label="20 分钟以上" value="l" />
      </el-select>
      <span class="result-count">{{ shown.length }} 条结果</span>
      <span v-if="fallback" class="fallback-tip">
        <el-icon><InfoFilled /></el-icon> 未匹配到，已按你的薄弱点推荐
      </span>
    </div>

    <!-- 列表 -->
    <el-skeleton v-if="loading" :rows="6" animated />
    <el-empty v-else-if="!shown.length" description="没有匹配的资源">
      <el-button type="primary" @click="reset">清空筛选</el-button>
    </el-empty>
    <div v-else class="grid">
      <div v-for="r in shown" :key="r.id" class="res">
        <div class="thumb" :class="r.type">
          <el-icon :size="22" class="thumb-icon">
            <VideoPlay v-if="r.type === 'video'" /><Document v-else-if="r.type === 'doc'" /><Files v-else />
          </el-icon>
          <span class="dur">{{ durText(r.durationMs) }}</span>
          <span class="kind">{{ typeText(r.type) }}</span>
        </div>
        <div class="body">
          <div class="title-row">
            <div class="t">{{ r.title }}</div>
            <span v-if="r.score" class="score">{{ r.score.toFixed(2) }}</span>
          </div>
          <div class="meta">
            <el-tag v-for="p in r.points" :key="p.id" size="small" effect="plain">{{ p.name }}</el-tag>
            <span class="roles">{{ r.roles.join(' · ') }}</span>
          </div>
          <div v-if="r.reason" class="reason">
            <span class="src" :class="r.source">{{ r.source === 'agent' ? 'AI 理由' : '规则理由' }}</span>
            {{ r.reason }}
          </div>
          <div class="foot">
            <button v-if="r.breakdown" class="more" @click="toggle(r.id)">
              打分明细 <span class="caret">{{ openId === r.id ? '▲' : '▼' }}</span>
            </button>
            <span v-else class="muted none-score">按资源质量排序</span>
            <div class="actions">
              <el-button size="small" @click="open(r)">播放</el-button>
              <el-button size="small" type="primary" plain @click="addToPath(r)">加入路径</el-button>
            </div>
          </div>
          <div v-if="openId === r.id" class="breakdown">
            <div v-for="b in bars(r)" :key="b.key" class="bar-row">
              <span class="bar-label">{{ b.label }}</span>
              <span class="bar-track"><span class="bar-fill" :style="{ width: b.value * 100 + '%' }"></span></span>
              <span class="bar-num">{{ b.value.toFixed(2) }} × {{ b.weight }}</span>
            </div>
            <div class="bar-note">{{ r.summary }}</div>
          </div>
          <div class="src-line">
            {{ r.provider }} · {{ r.chapter.join(' / ') }}
          </div>
        </div>
      </div>
    </div>

    <!-- 推荐过程 -->
    <el-drawer v-model="drawer" title="推荐过程" size="440px">
      <div class="trace">
        <div v-for="s in trace" :key="s.key" class="step">
          <div class="step-ico" :class="s.source">
            <el-icon v-if="s.source === 'agent'"><MagicStick /></el-icon>
            <el-icon v-else><Cpu /></el-icon>
          </div>
          <div class="step-body">
            <div class="step-top">
              <span class="step-label">{{ s.label }}</span>
              <span class="step-src">{{ s.source === 'agent' ? 'Agent' : 'Code' }}</span>
            </div>
            <div class="step-detail">{{ s.detail }}</div>
          </div>
          <div class="step-ms">{{ s.ms }}ms</div>
        </div>
      </div>
      <div class="divider"></div>
      <p class="trace-note">
        检索与排序由代码完成，模型只负责写「推荐理由」。理由中的知识点必须来自本次检索结果，否则会被丢弃并回退为模板。
      </p>
    </el-drawer>
  </div>
</template>

<script setup>
import { computed, onMounted, ref } from 'vue'
import { useRoute, useRouter } from 'vue-router'
import { ElMessage } from 'element-plus'
import { Search, MagicStick, Cpu, VideoPlay, Document, Files, InfoFilled } from '@element-plus/icons-vue'
import { api } from '../api'
import { pointOptions } from '../mock/resources'

const all = ref([])
const route = useRoute()
const router = useRouter()
const loading = ref(true)
const query = ref('')
const point = ref('')
const type = ref('')
const dur = ref('')
const openId = ref('')
const drawer = ref(false)
const trace = ref([])
const fallback = ref(false)
const scored = ref([])

const hints = ['梯度下降为什么发散', '反向传播怎么推', '我该先补哪个基础']

const coveredPoints = computed(() => new Set(all.value.flatMap((r) => r.points.map((p) => p.id))).size)

const shown = computed(() => {
  let list = scored.value.length ? scored.value : [...all.value].sort((a, b) => b.quality - a.quality)
  if (point.value) list = list.filter((r) => r.points.some((p) => p.id === point.value))
  if (type.value) list = list.filter((r) => r.type === type.value)
  if (dur.value) {
    const m = (r) => r.durationMs / 60000
    list = list.filter((r) => (dur.value === 's' ? m(r) < 10 : dur.value === 'm' ? m(r) >= 10 && m(r) <= 20 : m(r) > 20))
  }
  return list
})

const typeText = (t) => ({ video: '视频', doc: '文档', slide: '课件' }[t] || '资源')
const durText = (ms) => {
  const s = Math.round(ms / 1000)
  return `${String(Math.floor(s / 60)).padStart(2, '0')}:${String(s % 60).padStart(2, '0')}`
}
const toggle = (id) => { openId.value = openId.value === id ? '' : id }

const bars = (r) => [
  { key: 'point', label: '知识点匹配', weight: 0.4, value: r.breakdown?.point ?? 0.75 },
  { key: 'duration', label: '时长匹配', weight: 0.25, value: r.breakdown?.duration ?? 0.7 },
  { key: 'role', label: '教学作用', weight: 0.2, value: r.breakdown?.role ?? 0.7 },
  { key: 'fresh', label: '资源质量', weight: 0.15, value: r.breakdown?.fresh ?? r.quality }
]

function useHint(c) { query.value = c; runRecommend() }

async function runRecommend(showDrawer = true) {
  loading.value = true
  try {
    const res = await api.recommend(query.value)
    scored.value = res.items
    trace.value = res.trace
    fallback.value = res.fallback
    if (showDrawer) drawer.value = true
  } finally {
    loading.value = false
  }
}

function reset() {
  point.value = ''
  type.value = ''
  dur.value = ''
  scored.value = []
  fallback.value = false
}

async function open(r) {
  await api.openResource(r.id)
  if (r.type === 'video' && r.videoId) {
    router.push({
      path: '/student/player',
      query: { videoId: r.videoId, startMs: r.startMs, endMs: r.endMs }
    })
    return
  }
  ElMessage.success(`已记录学习行为：${r.title}`)
}

function addToPath(r) {
  ElMessage.success(`已加入路径：${r.points[0].name}`)
}

onMounted(async () => {
  if (route.query.point) point.value = String(route.query.point)
  try { all.value = await api.getResources() } finally { loading.value = false }
  // 支持 /student/resources?q=梯度下降 直接带着问题进来（路径页、助教都可跳）
  if (route.query.q) {
    query.value = String(route.query.q)
    await runRecommend(false)
  }
})
</script>

<style scoped>
.head { display: flex; align-items: flex-start; justify-content: space-between; gap: 16px; }

.search-card { padding: 16px 18px; }
.search-row { display: flex; gap: 10px; }
.chips { display: flex; align-items: center; gap: 8px; margin-top: 10px; flex-wrap: wrap; }
.chips :deep(.el-tag) { cursor: pointer; }

.filters { display: flex; align-items: center; gap: 10px; margin: 16px 0 14px; flex-wrap: wrap; }
.result-count { font-size: 12.5px; color: var(--ink-3); }
.fallback-tip { display: inline-flex; align-items: center; gap: 4px; font-size: 12px; color: #b45309; background: #fffbeb; border: 1px solid #fde68a; padding: 3px 9px; border-radius: 999px; }

.grid { display: grid; grid-template-columns: repeat(auto-fill, minmax(330px, 1fr)); gap: 14px; }

.res { background: #fff; border: 1px solid var(--line); border-radius: var(--radius); box-shadow: var(--shadow); overflow: hidden; display: flex; flex-direction: column; }
.thumb {
  height: 92px; position: relative; display: grid; place-items: center; color: #fff;
  background: linear-gradient(135deg, #4f46e5, #6366f1);
}
.thumb.doc { background: linear-gradient(135deg, #0f766e, #14b8a6); }
.thumb.slide { background: linear-gradient(135deg, #b45309, #f59e0b); }
.thumb-icon { opacity: 0.9; }
.dur { position: absolute; right: 10px; bottom: 8px; font-size: 11px; background: rgba(0, 0, 0, 0.28); padding: 1px 6px; border-radius: 5px; }
.kind { position: absolute; left: 10px; top: 8px; font-size: 11px; background: rgba(255, 255, 255, 0.22); padding: 1px 7px; border-radius: 999px; }

.body { padding: 12px 14px 12px; display: flex; flex-direction: column; gap: 8px; flex: 1; }
.title-row { display: flex; align-items: flex-start; gap: 8px; }
.t { font-size: 13.5px; font-weight: 620; line-height: 1.45; flex: 1; }
.score { font-size: 12px; font-weight: 700; color: #4f46e5; background: #eef1fb; padding: 2px 7px; border-radius: 7px; }

.meta { display: flex; align-items: center; gap: 6px; flex-wrap: wrap; }
.roles { font-size: 11.5px; color: var(--ink-3); }

.reason { font-size: 12px; line-height: 1.65; color: #4a5468; background: #fafbff; border: 1px solid #eef1f8; border-radius: 9px; padding: 8px 10px; }
.src { font-size: 10px; padding: 1px 6px; border-radius: 5px; margin-right: 5px; }
.src.agent { background: #eef1fb; color: #4b53c8; }
.src.rule { background: #f4f5f8; color: #6b7280; }

.foot { display: flex; align-items: center; justify-content: space-between; margin-top: auto; }
.more { border: none; background: none; padding: 0; font-size: 11.5px; color: var(--ink-3); cursor: pointer; }
.more:hover { color: var(--brand); }
.none-score { font-size: 11px; }
.caret { font-size: 9px; }
.actions { display: flex; gap: 6px; }

.breakdown { border-top: 1px dashed var(--line); padding-top: 8px; display: flex; flex-direction: column; gap: 5px; }
.bar-row { display: flex; align-items: center; gap: 8px; font-size: 11px; color: var(--ink-3); }
.bar-label { width: 62px; }
.bar-track { flex: 1; height: 5px; background: #eef1f8; border-radius: 3px; overflow: hidden; }
.bar-fill { display: block; height: 100%; background: linear-gradient(90deg, #6366f1, #14b8a6); }
.bar-num { width: 92px; text-align: right; font-variant-numeric: tabular-nums; }
.bar-note { font-size: 11px; color: var(--ink-3); line-height: 1.6; margin-top: 2px; }

.src-line { font-size: 10.5px; color: #a3aab9; }

.trace { display: flex; flex-direction: column; }
.step { display: flex; gap: 10px; padding: 10px 0; align-items: flex-start; border-top: 1px dashed var(--line); }
.step:first-child { border-top: none; }
.step-ico { width: 26px; height: 26px; border-radius: 8px; display: grid; place-items: center; flex: 0 0 26px; background: #f2f4fa; color: #6b7280; }
.step-ico.agent { background: #eef1fb; color: #4b53c8; }
.step-body { flex: 1; min-width: 0; }
.step-top { display: flex; align-items: center; gap: 6px; }
.step-label { font-size: 13px; font-weight: 560; }
.step-src { font-size: 10px; color: var(--ink-3); background: #f5f6fa; padding: 1px 6px; border-radius: 5px; }
.step-detail { font-size: 11.8px; color: var(--ink-3); line-height: 1.6; margin-top: 3px; }
.step-ms { font-size: 11px; color: var(--ink-3); font-variant-numeric: tabular-nums; }
.trace-note { font-size: 12px; color: var(--ink-3); line-height: 1.75; }
</style>
