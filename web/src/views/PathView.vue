<template>
  <div class="page">
    <div class="head">
      <div>
        <h2 class="page-title">个性化学习路径</h2>
        <p class="page-sub">
          当前版本 <b>{{ path?.version || '-' }}</b> · 生成于 {{ path?.createdAt || '-' }}
          · 排序由规则引擎计算，理由由智能体生成
        </p>
      </div>
      <div class="head-tags">
        <span class="tag-soft"><el-icon><Cpu /></el-icon> 规则引擎排序</span>
        <span class="tag-soft teal"><el-icon><MagicStick /></el-icon> AI 生成理由</span>
      </div>
    </div>

    <!-- 目标输入 -->
    <div class="card goal-card">
      <div class="goal-row">
        <el-input
          v-model="goal"
          size="large"
          placeholder="例如：两周内补上梯度下降和反向传播，能自己推导一遍"
          :disabled="generating"
          @keyup.enter="generate"
        >
          <template #prepend><el-icon><Aim /></el-icon></template>
        </el-input>
        <el-button type="primary" size="large" :loading="generating" @click="generate">生成路径</el-button>
      </div>
      <div class="presets">
        <span class="muted">试试：</span>
        <el-tag v-for="p in presets" :key="p" class="preset" effect="plain" @click="goal = p">{{ p }}</el-tag>
      </div>
    </div>

    <div class="grid grid-main" style="margin-top: 16px">
      <!-- 路径节点 -->
      <div class="card">
        <div class="card-head">
          <h3 class="card-title">路径节点</h3>
          <span class="muted">{{ path ? path.nodes.filter(n => !n.deferred).length : 0 }} 个节点 · 共 {{ path?.totalMinutes }} 分钟</span>
        </div>

        <el-skeleton v-if="!path" :rows="6" animated />
        <div v-else class="nodes">
          <div v-for="n in path.nodes" :key="n.id" class="node" :class="{ deferred: n.deferred }">
            <div class="order">{{ n.order }}</div>
            <div class="node-body">
              <div class="node-top">
                <span class="node-title">{{ n.title }}</span>
                <el-tag v-if="n.deferred" size="small" type="info" effect="plain">建议延后</el-tag>
                <el-tag v-else size="small" :type="masteryType(n.mastery)" effect="light">
                  掌握度 {{ Math.round(n.mastery * 100) }}%
                </el-tag>
                <span class="node-min">{{ n.minutes }} min</span>
              </div>
              <div class="reason">
                <span class="src-tag" :class="n.source">{{ n.source === 'agent' ? 'AI' : '规则' }}</span>
                {{ n.reason }}
              </div>
              <div v-if="n.resources.length" class="res-wrap">
                <div v-for="r in n.resources.slice(0, 2)" :key="r.id" class="res">
                  <el-icon class="res-icon"><VideoPlay v-if="r.type === 'video'" /><Document v-else /></el-icon>
                  <div class="res-main">
                    <div class="res-title">{{ r.title }}
                      <span class="res-meta">{{ r.type === 'video' ? '视频' : '文档' }} · {{ r.duration }} · 匹配 {{ r.score }}</span>
                    </div>
                    <div class="res-reason">{{ r.reason }}</div>
                  </div>
                  <el-button size="small" text type="primary">打开</el-button>
                </div>
                <router-link class="all-res" :to="{ path: '/student/resources', query: { point: n.pointId } }">
                  查看「{{ n.title }}」的全部资源 <span class="arrow">→</span>
                </router-link>
              </div>
              <div v-else class="no-res muted">该知识点暂无资源，已跳过（不阻塞路径）</div>
            </div>
          </div>
        </div>
      </div>

      <!-- 协作过程 -->
      <div class="stack">
        <div class="card">
          <div class="card-head">
            <h3 class="card-title">智能体协作过程</h3>
            <span class="muted">可复现</span>
          </div>
          <div class="trace">
            <div v-for="(s, i) in visibleTrace" :key="s.key" class="step">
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
            <div v-if="generating" class="step pending">
              <div class="step-ico"><el-icon class="spin"><Loading /></el-icon></div>
              <div class="step-body"><div class="step-label">正在编排…</div></div>
            </div>
          </div>
          <div class="divider"></div>
          <div class="muted" style="line-height: 1.7">
            排序、预算、去重全部由代码完成；模型只负责解析目标与写理由。模型超时或输出不合法时，理由回退为模板句，路径本身不受影响。
          </div>
        </div>

        <div class="card">
          <div class="card-head"><h3 class="card-title">路径依据</h3></div>
          <p class="basis">{{ path?.basis }}</p>
          <div class="meta-grid">
            <div class="meta"><div class="meta-k">目标</div><div class="meta-v">{{ path?.goal }}</div></div>
            <div class="meta"><div class="meta-k">时间预算</div><div class="meta-v">14 天 × 30 分钟 = 420 分钟</div></div>
            <div class="meta"><div class="meta-k">实际占用</div><div class="meta-v">{{ path?.totalMinutes }} 分钟（未超预算）</div></div>
          </div>
        </div>
      </div>
    </div>
  </div>
</template>

<script setup>
import { computed, onMounted, ref } from 'vue'
import { Aim, Cpu, MagicStick, VideoPlay, Document, Loading } from '@element-plus/icons-vue'
import { api } from '../api'

const presets = ['两周内补上梯度下降', '搞懂模型评估指标', '能独立完成一次线性回归实验']
const goal = ref('两周内补上梯度下降和反向传播，能自己推导一遍')
const path = ref(null)
const generating = ref(false)
const revealed = ref(0)

const visibleTrace = computed(() => (path.value ? path.value.trace.slice(0, revealed.value) : []))

const masteryType = (m) => (m >= 0.7 ? 'success' : m >= 0.45 ? 'warning' : 'danger')

async function revealTrace(trace) {
  revealed.value = 0
  for (let i = 1; i <= trace.length; i++) {
    await new Promise((r) => setTimeout(r, 260))
    revealed.value = i
  }
}

async function generate() {
  generating.value = true
  try {
    const p = await api.generatePath(goal.value)
    path.value = p
    await revealTrace(p.trace)
  } finally {
    generating.value = false
  }
}

onMounted(async () => {
  generating.value = true
  try {
    path.value = await api.getPath()
    await revealTrace(path.value.trace)
  } finally {
    generating.value = false
  }
})
</script>

<style scoped>
.head { display: flex; align-items: flex-start; justify-content: space-between; gap: 16px; }
.head-tags { display: flex; gap: 8px; }
.tag-soft.teal { background: #ecfdf5; color: #0f766e; }
.stack { display: flex; flex-direction: column; gap: 16px; }

.goal-card { padding: 16px 18px; }
.goal-row { display: flex; gap: 10px; }
.presets { display: flex; align-items: center; gap: 8px; margin-top: 10px; flex-wrap: wrap; }
.preset { cursor: pointer; }

.nodes { display: flex; flex-direction: column; }
.node { display: flex; gap: 12px; padding: 16px 0; border-top: 1px dashed var(--line); }
.node:first-child { border-top: none; padding-top: 4px; }
.node.deferred { opacity: 0.62; }
.order {
  width: 26px; height: 26px; border-radius: 8px; flex: 0 0 26px;
  background: #eef1fb; color: #4b53c8; font-size: 12.5px; font-weight: 700;
  display: grid; place-items: center;
}
.node-body { flex: 1; min-width: 0; }
.node-top { display: flex; align-items: center; gap: 8px; }
.node-title { font-size: 14.5px; font-weight: 620; }
.node-min { margin-left: auto; font-size: 12px; color: var(--ink-3); }
.reason { font-size: 12.5px; color: #4a5468; line-height: 1.7; margin: 7px 0 10px; }
.src-tag { font-size: 10.5px; padding: 1px 6px; border-radius: 5px; margin-right: 5px; vertical-align: 1px; }
.src-tag.agent { background: #eef1fb; color: #4b53c8; }
.src-tag.rule { background: #f4f5f8; color: #6b7280; }

.res-wrap { display: flex; flex-direction: column; gap: 8px; }
.all-res { font-size: 11.5px; color: var(--brand); text-decoration: none; padding-left: 2px; }
.all-res:hover { text-decoration: underline; }
.all-res .arrow { font-size: 10px; }
.res { display: flex; gap: 10px; align-items: flex-start; background: #fafbff; border: 1px solid var(--line); border-radius: 10px; padding: 10px 12px; }
.res-icon { color: #6366f1; margin-top: 2px; }
.res-main { flex: 1; min-width: 0; }
.res-title { font-size: 13px; font-weight: 550; }
.res-meta { font-size: 11px; color: var(--ink-3); font-weight: 400; margin-left: 6px; }
.res-reason { font-size: 11.5px; color: var(--ink-3); margin-top: 3px; line-height: 1.6; }
.no-res { font-size: 12px; padding: 6px 0; }

.trace { display: flex; flex-direction: column; }
.step { display: flex; gap: 10px; padding: 9px 0; align-items: flex-start; }
.step-ico {
  width: 26px; height: 26px; border-radius: 8px; display: grid; place-items: center; flex: 0 0 26px;
  background: #f2f4fa; color: #6b7280;
}
.step-ico.agent { background: #eef1fb; color: #4b53c8; }
.step-body { flex: 1; min-width: 0; }
.step-top { display: flex; align-items: center; gap: 6px; }
.step-label { font-size: 13px; font-weight: 560; }
.step-src { font-size: 10px; color: var(--ink-3); background: #f5f6fa; padding: 1px 6px; border-radius: 5px; }
.step-detail { font-size: 11.8px; color: var(--ink-3); line-height: 1.6; margin-top: 3px; }
.step-ms { font-size: 11px; color: var(--ink-3); font-variant-numeric: tabular-nums; }
.spin { animation: spin 1s linear infinite; }
@keyframes spin { to { transform: rotate(360deg); } }

.basis { font-size: 12.5px; color: #4a5468; line-height: 1.75; margin: 0 0 12px; }
.meta-grid { display: flex; flex-direction: column; gap: 10px; }
.meta-k { font-size: 11px; color: var(--ink-3); }
.meta-v { font-size: 12.5px; color: var(--ink); margin-top: 2px; }
</style>
