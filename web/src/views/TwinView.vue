<template>
  <div class="page">
    <div class="head">
      <div>
        <h2 class="page-title">学生画像</h2>
        <p class="page-sub">更新于 {{ twin?.updatedAt }} · 所有数值可由学习证据重算 · 每个结论都能点开看依据</p>
      </div>
      <el-button :icon="Refresh" :loading="loading" @click="reload">重新生成</el-button>
    </div>

    <el-skeleton v-if="loading" :rows="10" animated />

    <template v-else>
      <div class="grid grid-main">
        <!-- 雷达 -->
        <div class="card">
          <div class="card-head">
            <h3 class="card-title">能力雷达</h3>
            <span class="muted">4 / 5 维证据充足</span>
          </div>
          <div ref="radarEl" class="radar"></div>
          <div class="dims">
            <div v-for="d in twin.radar" :key="d.key" class="dim" :class="{ off: !d.ready }">
              <span class="dim-label">{{ d.label }}</span>
              <span class="dim-val" v-if="d.ready">{{ d.value }}</span>
              <span class="dim-val off" v-else>证据不足</span>
              <span class="dim-ev">{{ d.evidence }}</span>
            </div>
          </div>
        </div>

        <!-- 诊断 -->
        <div class="stack">
          <div class="card">
            <div class="card-head">
              <h3 class="card-title">诊断摘要</h3>
              <el-radio-group v-model="mode" size="small">
                <el-radio-button value="agent">AI 版</el-radio-button>
                <el-radio-button value="rule">规则版</el-radio-button>
              </el-radio-group>
            </div>
            <div class="src-row">
              <span class="src" :class="mode">{{ mode === 'rule' ? '规则模板 · 未调用模型' : '模型生成 · 已校验名词与数值' }}</span>
            </div>
            <p class="diag">{{ mode === 'rule' ? twin.diagnosis.fallbackText : twin.diagnosis.text }}</p>
            <div class="keypoints">
              <span v-for="k in twin.diagnosis.keyPoints" :key="k" class="kp">{{ k }}</span>
            </div>
            <div class="divider"></div>
            <div class="risk-box" :class="twin.risk.level">
              <div class="risk-top">
                <span class="risk-label">风险等级 · {{ riskText(twin.risk.level) }}</span>
                <el-button text size="small" @click="drawer = true">查看证据链</el-button>
              </div>
              <div v-for="r in twin.risk.reasons.filter((x) => x.triggered !== false)" :key="r.rule" class="risk-reason">
                <span class="rr-dot"></span>{{ r.text }}
              </div>
              <div v-for="r in twin.risk.reasons.filter((x) => x.triggered === false)" :key="'u' + r.rule" class="risk-reason off">
                <span class="rr-dot off"></span>{{ r.text }}
              </div>
              <p class="suggest">{{ twin.risk.suggestion }}</p>
            </div>
          </div>

          <div class="card">
            <div class="card-head">
              <h3 class="card-title">掌握度趋势</h3>
              <span class="muted">近 30 天 · 缺日不插值</span>
            </div>
            <div ref="trendEl" class="trend"></div>
            <div class="anomaly">
              <el-icon color="#f59e0b"><WarningFilled /></el-icon>
              10-26 掌握度下滑 0.02，归因于「梯度下降」的 1 次测验未达标；该日证据可追溯。
            </div>
          </div>
        </div>
      </div>

      <div class="grid grid-2" style="margin-top: 16px">
        <div class="card">
          <div class="card-head"><h3 class="card-title">优势知识点</h3><span class="muted">掌握度 ≥ 75% 且证据 ≥ 3 条</span></div>
          <div v-for="s in twin.strengths" :key="s.point" class="row">
            <span class="row-name">{{ s.point }}</span>
            <el-progress :percentage="Math.round(s.mastery * 100)" :stroke-width="6" :show-text="false" color="#10b981" class="row-bar" />
            <span class="row-val">{{ Math.round(s.mastery * 100) }}%</span>
            <span class="muted">{{ s.evidence }} 条证据</span>
          </div>
        </div>

        <div class="card">
          <div class="card-head"><h3 class="card-title">薄弱知识点</h3><span class="muted">掌握度 &lt; 45% · 证据不足者单列</span></div>
          <div v-for="w in twin.weaknesses" :key="w.point" class="row">
            <span class="row-name">{{ w.point }}</span>
            <el-progress :percentage="Math.round(w.mastery * 100)" :stroke-width="6" :show-text="false" :color="w.evidence < 2 ? '#cbd5e1' : '#ef4444'" class="row-bar" />
            <span class="row-val">{{ Math.round(w.mastery * 100) }}%</span>
            <el-tag v-if="w.evidence < 2" size="small" type="info" effect="plain">待评估</el-tag>
            <span v-else class="muted">{{ w.evidence }} 条证据</span>
          </div>
          <p class="foot-note">「反向传播」只有 1 条证据，按规则不进入结论，只标为待评估。</p>
        </div>
      </div>
    </template>

    <el-drawer v-model="drawer" title="证据链" size="460px">
      <div class="ev-head">
        <span>共 {{ twin?.evidences.length }} 条原始证据</span>
        <span class="muted">结论 → 证据，可逐条回查</span>
      </div>
      <div v-for="e in twin?.evidences" :key="e.id" class="ev">
        <div class="ev-top">
          <el-tag size="small" effect="light" :type="e.type === 'quiz' ? 'warning' : e.type === 'homework' ? 'danger' : 'info'">
            {{ typeText(e.type) }}
          </el-tag>
          <span class="ev-title">{{ e.title }}</span>
          <span class="muted">{{ e.at }}</span>
        </div>
        <div class="ev-detail">知识点：{{ e.point }} · {{ e.detail }}</div>
      </div>
    </el-drawer>
  </div>
</template>

<script setup>
import { nextTick, onBeforeUnmount, onMounted, ref } from 'vue'
import * as echarts from 'echarts'
import { Refresh, WarningFilled } from '@element-plus/icons-vue'
import { api } from '../api'

const loading = ref(true)
const twin = ref(null)
const drawer = ref(false)
const mode = ref('agent')
const radarEl = ref(null)
const trendEl = ref(null)
let radarChart = null
let trendChart = null

const riskText = (r) => ({ high: '高', medium: '中', low: '低', unknown: '证据不足' }[r])
const typeText = (t) => ({ quiz: '测验', homework: '作业', resource: '学习行为' }[t])

function renderRadar() {
  if (!radarEl.value) return
  radarChart = radarChart || echarts.init(radarEl.value)
  const dims = twin.value.radar.filter((d) => d.ready)
  radarChart.setOption({
    animation: false,
    tooltip: {},
    radar: {
      indicator: dims.map((d) => ({ name: d.label, max: 100 })),
      radius: '62%',
      splitNumber: 4,
      axisName: { color: '#5b6478', fontSize: 12 },
      splitLine: { lineStyle: { color: '#e8ecf5' } },
      splitArea: { areaStyle: { color: ['#fbfcff', '#f6f8fd'] } },
      axisLine: { lineStyle: { color: '#e8ecf5' } }
    },
    series: [{
      type: 'radar',
      data: [{
        value: dims.map((d) => d.value),
        name: '能力值',
        areaStyle: { color: 'rgba(99,102,241,0.16)' },
        lineStyle: { color: '#6366f1', width: 2 },
        itemStyle: { color: '#6366f1' }
      }]
    }]
  })
}

function renderTrend() {
  if (!trendEl.value) return
  trendChart = trendChart || echarts.init(trendEl.value)
  const t = twin.value.trend
  trendChart.setOption({
    animation: false,
    grid: { left: 38, right: 14, top: 16, bottom: 26 },
    tooltip: { trigger: 'axis' },
    xAxis: {
      type: 'category',
      data: t.map((d) => d.date),
      axisLine: { lineStyle: { color: '#e8ecf5' } },
      axisLabel: { color: '#8b93a7', fontSize: 10, interval: 2 },
      axisTick: { show: false }
    },
    yAxis: {
      type: 'value', min: 0.3, max: 0.8,
      splitLine: { lineStyle: { color: '#f0f3fa' } },
      axisLabel: { color: '#8b93a7', fontSize: 10, formatter: (v) => Math.round(v * 100) }
    },
    series: [{
      type: 'line',
      smooth: true,
      symbolSize: 6,
      data: t.map((d) => ({
        value: d.mastery,
        itemStyle: d.anomaly ? { color: '#ef4444' } : { color: '#6366f1' },
        symbolSize: d.anomaly ? 9 : 6
      })),
      lineStyle: { color: '#6366f1', width: 2 },
      areaStyle: {
        color: new echarts.graphic.LinearGradient(0, 0, 0, 1, [
          { offset: 0, color: 'rgba(99,102,241,0.20)' },
          { offset: 1, color: 'rgba(99,102,241,0.01)' }
        ])
      }
    }]
  })
}

async function reload() {
  loading.value = true
  try {
    twin.value = await api.getTwin()
    await nextTick()
    setTimeout(() => {
      renderRadar()
      renderTrend()
      radarChart?.resize()
      trendChart?.resize()
    }, 60)
  } finally {
    loading.value = false
  }
}

const onResize = () => { radarChart?.resize(); trendChart?.resize() }

onMounted(async () => {
  await reload()
  window.addEventListener('resize', onResize)
})

onBeforeUnmount(() => {
  window.removeEventListener('resize', onResize)
  radarChart?.dispose()
  trendChart?.dispose()
})
</script>

<style scoped>
.head { display: flex; align-items: flex-start; justify-content: space-between; gap: 16px; }
.stack { display: flex; flex-direction: column; gap: 16px; }
.radar { width: 100%; height: 268px; }
.dims { display: flex; flex-direction: column; gap: 6px; }
.dim { display: flex; align-items: center; gap: 8px; font-size: 12.5px; padding: 5px 2px; border-top: 1px dashed var(--line); }
.dim.off { color: var(--ink-3); }
.dim-label { width: 68px; color: var(--ink-2); }
.dim-val { font-weight: 650; font-variant-numeric: tabular-nums; }
.dim-val.off { font-weight: 500; color: #a3aab9; }
.dim-ev { margin-left: auto; font-size: 11.5px; color: var(--ink-3); }

.src-row { margin-bottom: 8px; }
.src { font-size: 11px; padding: 2px 9px; border-radius: 999px; }
.src.agent { background: #eef1fb; color: #4b53c8; }
.src.rule { background: #fdf6e7; color: #8a6d3b; }
.diag { font-size: 13px; line-height: 1.85; color: #3d4761; margin: 0 0 10px; }
.keypoints { display: flex; gap: 6px; flex-wrap: wrap; }
.kp { font-size: 11.5px; background: #f5f7fc; border: 1px solid var(--line); padding: 3px 9px; border-radius: 999px; color: var(--ink-2); }

.risk-box { border-radius: 12px; padding: 12px 14px; background: #fffaf0; border: 1px solid #fde9c8; }
.risk-box.high { background: #fef3f2; border-color: #fbd5d0; }
.risk-box.low { background: #f2fbf6; border-color: #c9f0dc; }
.risk-top { display: flex; align-items: center; justify-content: space-between; font-size: 12.5px; font-weight: 600; }
.risk-reason { display: flex; align-items: flex-start; gap: 6px; font-size: 12px; color: #5b5137; margin-top: 7px; line-height: 1.6; }
.rr-dot { width: 5px; height: 5px; border-radius: 50%; background: #f59e0b; margin-top: 6px; flex: 0 0 5px; }
.risk-reason.off { color: #9aa1b2; }
.rr-dot.off { background: #d5d9e3; }
.suggest { font-size: 12px; color: #6b5f45; line-height: 1.7; margin: 9px 0 0; }

.trend { width: 100%; height: 190px; }
.anomaly { display: flex; gap: 6px; align-items: flex-start; font-size: 11.8px; color: var(--ink-3); line-height: 1.6; padding-top: 6px; }

.row { display: flex; align-items: center; gap: 10px; padding: 8px 0; border-top: 1px dashed var(--line); font-size: 12.5px; }
.row:first-of-type { border-top: none; }
.row-name { width: 110px; color: var(--ink-2); }
.row-bar { flex: 1; }
.row-val { width: 38px; text-align: right; font-weight: 650; font-variant-numeric: tabular-nums; }
.foot-note { font-size: 11.5px; color: var(--ink-3); margin: 10px 0 0; line-height: 1.6; }

.ev-head { display: flex; justify-content: space-between; font-size: 12.5px; color: var(--ink-2); margin-bottom: 10px; }
.ev { border-top: 1px dashed var(--line); padding: 12px 0; }
.ev-top { display: flex; align-items: center; gap: 8px; }
.ev-title { font-size: 13px; font-weight: 550; }
.ev-detail { font-size: 12px; color: var(--ink-3); margin-top: 5px; }
</style>
