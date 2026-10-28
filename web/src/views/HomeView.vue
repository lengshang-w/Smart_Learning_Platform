<template>
  <div class="page">
    <div class="head">
      <div>
        <h2 class="page-title">早上好，林知遥</h2>
        <p class="page-sub">今天已学 42 分钟 · 连续学习 6 天 · 距「梯度下降」节点完成还差 1 个视频</p>
      </div>
      <el-button type="primary" :icon="Compass" @click="$router.push('/student/learning')">查看我的路径</el-button>
    </div>

    <el-skeleton v-if="loading" :rows="8" animated />

    <template v-else>
      <!-- 三指标 -->
      <div class="grid grid-3">
        <div class="card stat">
          <div class="stat-label">课程完成度</div>
          <div class="stat-value">{{ pct(home.stats.completion) }}<span class="unit">%</span></div>
          <el-progress :percentage="Math.round(home.stats.completion * 100)" :show-text="false" :stroke-width="6" color="#6366f1" />
          <div class="muted">7 / 12 个知识点已学完</div>
        </div>
        <div class="card stat">
          <div class="stat-label">平均掌握度</div>
          <div class="stat-value">{{ pct(home.stats.mastery) }}<span class="unit">%</span>
            <span class="delta down">-2%</span>
          </div>
          <el-progress :percentage="Math.round(home.stats.mastery * 100)" :show-text="false" :stroke-width="6" color="#14b8a6" />
          <div class="muted">近 7 天新增 6 条证据</div>
        </div>
        <div class="card stat">
          <div class="stat-label">累计学习时长</div>
          <div class="stat-value">{{ home.stats.hours }}<span class="unit">h</span></div>
          <div class="bar-row">
            <span v-for="d in week" :key="d.label" class="bar" :style="{ height: d.h + 'px' }" :title="d.label + ' ' + d.h + '0 分钟'"></span>
          </div>
          <div class="muted">本周 3.5h · 日均 30 分钟</div>
        </div>
      </div>

      <div class="grid grid-main" style="margin-top: 16px">
        <div class="stack">
          <!-- 继续学习 -->
          <div class="card">
            <div class="card-head">
              <h3 class="card-title">继续学习</h3>
              <span class="tag-soft">上次 {{ home.position.at }}</span>
            </div>
            <div class="continue">
              <div class="continue-left">
                <div class="pos-crumb">
                  {{ home.position.chapter }} <span class="sep">/</span>
                  {{ home.position.section }} <span class="sep">/</span>
                  <b>{{ home.position.point }}</b>
                </div>
                <div class="pos-hint">
                  上次播放到 <span class="mono">{{ secText(home.position.sec) }}</span>，距离本节结束还有 5 分 30 秒
                </div>
                <div class="pos-actions">
                  <el-button type="primary" @click="goCourse">继续学习</el-button>
                  <el-button text @click="$router.push('/student/course-content')">查看章节目录</el-button>
                </div>
              </div>
              <div class="ring">
                <el-progress type="circle" :percentage="35" :width="88" :stroke-width="7" color="#6366f1">
                  <template #default>
                    <div class="ring-inner">
                      <div class="ring-num">2/6</div>
                      <div class="ring-cap">本节知识点</div>
                    </div>
                  </template>
                </el-progress>
              </div>
            </div>
          </div>

          <!-- 今日任务 -->
          <div class="card">
            <div class="card-head">
              <h3 class="card-title">今日任务</h3>
              <span class="muted">4 项 · 预计 83 分钟</span>
            </div>
            <div class="tasks">
              <div v-for="t in home.tasks" :key="t.id" class="task" :class="{ done: t.done }">
                <div class="task-check" :class="{ on: t.done }">
                  <el-icon v-if="t.done" :size="12"><Check /></el-icon>
                </div>
                <div class="task-main">
                  <div class="task-title">{{ t.title }}</div>
                  <div class="task-meta">
                    <el-tag size="small" :type="tagType(t.type)" effect="light">{{ typeText(t.type) }}</el-tag>
                    <span>{{ t.meta }}</span>
                  </div>
                </div>
                <div class="task-time">{{ t.minutes }} min</div>
              </div>
            </div>
          </div>
        </div>

        <div class="stack">
          <!-- 画像摘要 -->
          <div class="card">
            <div class="card-head">
              <h3 class="card-title">最新画像摘要</h3>
              <span class="src" :class="home.profileSummary.source">
                {{ home.profileSummary.source === 'agent' ? 'AI 生成' : '规则模板' }}
              </span>
            </div>
            <div class="risk-row">
              <span class="risk-dot" :class="home.profileSummary.risk"></span>
              <span>风险等级：{{ riskText(home.profileSummary.risk) }}</span>
              <el-button text size="small" @click="$router.push('/student/student-twin')">查看画像</el-button>
            </div>
            <p class="summary">{{ home.profileSummary.summary }}</p>

            <svg class="spark" viewBox="0 0 240 48" preserveAspectRatio="none">
              <polyline :points="sparkPoints" fill="none" stroke="#6366f1" stroke-width="2" stroke-linejoin="round" />
              <circle :cx="sparkLast.x" :cy="sparkLast.y" r="3" fill="#6366f1" />
            </svg>

            <div class="chips">
              <div class="chip-group">
                <span class="chip-label">优势</span>
                <span v-for="s in home.profileSummary.strengths" :key="s.name" class="chip ok">{{ s.name }}</span>
              </div>
              <div class="chip-group">
                <span class="chip-label">薄弱</span>
                <span v-for="w in home.profileSummary.weaknesses" :key="w.name" class="chip bad">{{ w.name }} {{ pct(w.mastery) }}%</span>
              </div>
            </div>
          </div>

          <!-- 预警 -->
          <div class="card alert-card" v-for="a in home.alerts" :key="a.rule">
            <div class="alert-head">
              <el-icon color="#f59e0b" :size="16"><WarningFilled /></el-icon>
              <b>需要留意</b>
              <span class="rule mono">{{ a.rule }}</span>
            </div>
            <p class="alert-text">{{ a.text }}</p>
            <div class="refs">
              <div class="refs-label">依据</div>
              <div v-for="r in a.refs" :key="r.label" class="ref-row">
                <span class="ref-dot"></span>
                <span>{{ r.label }}</span>
                <span class="muted">{{ r.at }}</span>
              </div>
            </div>
          </div>

          <div class="card">
            <div class="card-head"><h3 class="card-title">通知</h3></div>
            <div v-for="n in home.notices" :key="n.id" class="notice">
              <span class="notice-dot"></span>
              <span class="notice-title">{{ n.title }}</span>
              <span class="muted">{{ n.time }}</span>
            </div>
          </div>
        </div>
      </div>
    </template>
  </div>
</template>

<script setup>
import { computed, onMounted, ref } from 'vue'
import { useRouter } from 'vue-router'
import { Compass, Check, WarningFilled } from '@element-plus/icons-vue'
import { api } from '../api'

const router = useRouter()
const loading = ref(true)
const home = ref(null)

const week = [
  { label: '一', h: 18 }, { label: '二', h: 26 }, { label: '三', h: 12 },
  { label: '四', h: 30 }, { label: '五', h: 22 }, { label: '六', h: 34 }, { label: '日', h: 14 }
]

const pct = (v) => Math.round(v * 100)
const secText = (s) => `${String(Math.floor(s / 60)).padStart(2, '0')}:${String(s % 60).padStart(2, '0')}`

const sparkCoords = computed(() => {
  const t = home.value?.profileSummary?.trend || []
  if (t.length < 2) return []
  const min = Math.min(...t), max = Math.max(...t)
  return t.map((v, i) => ({
    x: +((i / (t.length - 1)) * 240).toFixed(1),
    y: +(44 - ((v - min) / (max - min || 1)) * 36).toFixed(1)
  }))
})
const sparkPoints = computed(() => sparkCoords.value.map((p) => `${p.x},${p.y}`).join(' '))
const sparkLast = computed(() => sparkCoords.value[sparkCoords.value.length - 1] || { x: 0, y: 0 })

const typeText = (t) => ({ path: '路径', quiz: '测验', homework: '作业' }[t] || '任务')
const tagType = (t) => ({ path: '', quiz: 'warning', homework: 'danger' }[t] || 'info')
const riskText = (r) => ({ high: '高', medium: '中', low: '低', unknown: '证据不足' }[r])

const goCourse = () => router.push({ path: '/student/course-content', query: { point: home.value.position.pointId, t: home.value.position.sec } })

onMounted(async () => {
  try { home.value = await api.getHome() } finally { loading.value = false }
})
</script>

<style scoped>
.head { display: flex; align-items: flex-start; justify-content: space-between; gap: 16px; }
.stack { display: flex; flex-direction: column; gap: 16px; }

.stat { display: flex; flex-direction: column; gap: 10px; }
.stat-label { font-size: 12.5px; color: var(--ink-3); }
.stat-value { font-size: 30px; font-weight: 680; letter-spacing: -0.5px; line-height: 1; display: flex; align-items: baseline; gap: 6px; }
.unit { font-size: 14px; color: var(--ink-3); font-weight: 500; }
.delta { font-size: 12px; font-weight: 600; padding: 2px 6px; border-radius: 6px; }
.delta.down { color: #ef4444; background: #fef2f2; }

.bar-row { display: flex; align-items: flex-end; gap: 6px; height: 36px; }
.bar { width: 14px; border-radius: 4px 4px 2px 2px; background: linear-gradient(180deg, #a5b4fc, #6366f1); opacity: 0.9; }

.continue { display: flex; align-items: center; justify-content: space-between; gap: 18px; }
.pos-crumb { font-size: 13px; color: var(--ink-2); }
.pos-crumb b { color: var(--ink); font-size: 16px; }
.sep { color: #d3d9e6; margin: 0 4px; }
.pos-hint { margin: 8px 0 14px; font-size: 12.5px; color: var(--ink-3); }
.pos-actions { display: flex; gap: 4px; }
.ring-inner { text-align: center; }
.ring-num { font-size: 15px; font-weight: 700; }
.ring-cap { font-size: 10px; color: var(--ink-3); margin-top: 2px; }

.tasks { display: flex; flex-direction: column; }
.task { display: flex; align-items: center; gap: 12px; padding: 11px 0; border-top: 1px dashed var(--line); }
.task:first-child { border-top: none; }
.task.done .task-title { color: var(--ink-3); text-decoration: line-through; }
.task-check { width: 18px; height: 18px; border-radius: 6px; border: 1.5px solid #cfd6e6; display: grid; place-items: center; flex: 0 0 18px; }
.task-check.on { background: #14b8a6; border-color: #14b8a6; color: #fff; }
.task-main { flex: 1; min-width: 0; }
.task-title { font-size: 13.5px; font-weight: 550; }
.task-meta { display: flex; align-items: center; gap: 8px; font-size: 11.5px; color: var(--ink-3); margin-top: 3px; }
.task-time { font-size: 12px; color: var(--ink-3); font-variant-numeric: tabular-nums; }

.risk-row { display: flex; align-items: center; gap: 8px; font-size: 12.5px; color: var(--ink-2); }
.risk-dot { width: 8px; height: 8px; border-radius: 50%; }
.risk-dot.high { background: #ef4444; }
.risk-dot.medium { background: #f59e0b; }
.risk-dot.low { background: #10b981; }
.summary { font-size: 13px; line-height: 1.75; color: #39425a; margin: 10px 0 6px; }
.spark { width: 100%; height: 48px; margin: 4px 0 10px; }
.src { font-size: 11px; padding: 2px 8px; border-radius: 999px; }
.src.agent { color: #4b53c8; background: #eef1fb; }
.src.rule { color: #8a6d3b; background: #fdf6e7; }
.chips { display: flex; flex-direction: column; gap: 8px; }
.chip-group { display: flex; align-items: center; gap: 6px; flex-wrap: wrap; }
.chip-label { font-size: 11.5px; color: var(--ink-3); width: 28px; }
.chip { font-size: 11.5px; padding: 3px 9px; border-radius: 999px; }
.chip.ok { background: #ecfdf5; color: #047857; }
.chip.bad { background: #fef2f2; color: #b91c1c; }

.alert-card { border-left: 3px solid #f59e0b; }
.alert-head { display: flex; align-items: center; gap: 7px; font-size: 13px; }
.rule { margin-left: auto; font-size: 10.5px; color: var(--ink-3); background: #f6f7fb; padding: 2px 7px; border-radius: 6px; }
.alert-text { font-size: 12.5px; line-height: 1.7; color: #4a5468; margin: 8px 0 10px; }
.refs { background: #fafbff; border: 1px solid var(--line); border-radius: 10px; padding: 10px 12px; }
.refs-label { font-size: 11px; color: var(--ink-3); margin-bottom: 6px; }
.ref-row { display: flex; align-items: center; gap: 8px; font-size: 12px; padding: 3px 0; }
.ref-dot { width: 5px; height: 5px; border-radius: 50%; background: #c7ccdb; }

.notice { display: flex; align-items: center; gap: 8px; font-size: 12.5px; padding: 7px 0; border-top: 1px dashed var(--line); }
.notice:first-of-type { border-top: none; }
.notice-dot { width: 6px; height: 6px; border-radius: 50%; background: #6366f1; }
.notice-title { flex: 1; color: var(--ink-2); }
</style>
