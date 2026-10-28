<template>
  <div class="page">
    <div class="head">
      <div>
        <h2 class="page-title">个性化学习路径</h2>
        <p class="page-sub">
          当前版本 <b>{{ path?.version }}</b> · 更新于 {{ path?.updatedAt }} · 顺序来自教师预设的小节，个性化体现在"哪些要复习"
        </p>
      </div>
      <div class="head-ops">
        <span class="muted ver">历史：v4 / v3（只读）</span>
        <el-button :icon="Refresh" :loading="replanning" @click="replan">重新规划</el-button>
      </div>
    </div>

    <el-skeleton v-if="loading" :rows="8" animated />

    <template v-else>
      <!-- 学情已更新 -->
      <div v-if="path.stale" class="stale">
        <div class="stale-left">
          <el-icon color="#f59e0b" :size="16"><WarningFilled /></el-icon>
          <div>
            <b>学情已更新</b>
            <span class="stale-text">· {{ path.staleReason }}</span>
          </div>
        </div>
        <el-button size="small" type="warning" plain :loading="replanning" @click="replan">按最新成绩重排</el-button>
      </div>

      <div class="grid grid-main" style="margin-top: 14px">
        <!-- 路径 -->
        <div class="card">
          <div class="card-head">
            <h3 class="card-title">学习步骤</h3>
            <span class="muted">点开每一步可直接进入视频或测验</span>
          </div>

          <div class="stats">
            <span class="chip done">已达标 {{ path.stats.done }}</span>
            <span class="chip review">需复习 {{ path.stats.review }}</span>
            <span class="chip pending">待评估 {{ path.stats.pending }}</span>
            <span class="chip learn">待学习 {{ path.stats.learn }}</span>
            <span class="chip missing">不可用 {{ path.stats.blocked ?? path.stats.missing }}</span>
          </div>

          <div class="nodes">
            <div v-for="n in path.nodes" :key="n.id" class="node" :class="[n.kind, n.kind === 'blocked' ? 'missing' : '']">
              <div class="order">{{ n.order }}</div>
              <div class="node-body">
                <div class="line">
                  <span class="title">{{ n.title }}</span>
                  <span class="status" :class="[n.kind, n.kind === 'blocked' ? 'missing' : '']">{{ n.status }}</span>
                  <span v-if="n.quiz" class="score">
                    测验 {{ n.quiz.score }}/{{ n.quiz.total }} · {{ Math.round((n.quiz.score / n.quiz.total) * 100) }}%
                  </span>
                  <span v-else-if="n.videoDone" class="score pending-score">已看视频 · 无测验记录</span>
                </div>
                <div class="reason">
                  <span class="src" :class="n.source">{{ n.source === 'agent' ? 'AI' : n.source === 'code' ? '规则' : '模板' }}</span>
                  {{ n.reason }}
                </div>

                <div v-if="n.actions.length" class="actions">
                  <el-button
                    v-for="a in n.actions"
                    :key="a.type"
                    size="small"
                    :type="a.type === 'quiz' ? 'primary' : 'default'"
                    plain
                    @click="go(a)"
                  >
                    <el-icon class="btn-ico">
                      <VideoPlay v-if="a.type === 'video'" /><EditPen v-else-if="a.type === 'quiz'" /><Reading v-else />
                    </el-icon>
                    {{ a.label }}
                  </el-button>
                </div>
                <div v-else class="muted no-action">
                  {{ n.kind === 'done' ? '已达标，无需操作'
                    : n.kind === 'blocked' ? `暂不可执行（${n.blockedReason || 'NO_RESOURCE'}）`
                    : '暂无可执行动作' }}
                </div>
              </div>
            </div>
          </div>
        </div>

        <!-- 右栏 -->
        <div class="stack">
          <div class="card">
            <div class="card-head">
              <h3 class="card-title">生成过程</h3>
              <span class="muted">可复现</span>
            </div>
            <div class="trace">
              <div v-for="s in path.trace" :key="s.key" class="step">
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
            <div class="basis">{{ path.basis }}</div>
          </div>

          <div class="card">
            <div class="card-head"><h3 class="card-title">判定规则</h3></div>
            <div class="rule-table">
              <div class="rule-row"><span class="chip learn">待学习</span><span>没测验记录 + 视频没看完 → 学视频</span></div>
              <div class="rule-row"><span class="chip pending">待评估</span><span>视频看完、没测验记录 → 做测验（不算薄弱）</span></div>
              <div class="rule-row"><span class="chip review">需复习</span><span>最新测验 &lt; {{ Math.round(path.threshold * 100) }}% → 看片段 + 重做</span></div>
              <div class="rule-row"><span class="chip done">已达标</span><span>最新测验 ≥ {{ Math.round(path.threshold * 100) }}% → 不排任务</span></div>
              <div class="rule-row"><span class="chip missing">不可用</span><span>本节无可用资源 → 只标注，不给按钮</span></div>
            </div>
            <p class="note">
              同一测验多次作答只取<strong>最新一次已提交</strong>的成绩；视频完成度只判断"学到哪"，不参与"要不要补学"。
            </p>
          </div>
        </div>
      </div>
    </template>
  </div>
</template>

<script setup>
import { onMounted, ref } from 'vue'
import { useRouter } from 'vue-router'
import { ElMessage } from 'element-plus'
import { Refresh, WarningFilled, MagicStick, Cpu, VideoPlay, EditPen, Reading } from '@element-plus/icons-vue'
import { api } from '../api'

const router = useRouter()
const loading = ref(true)
const replanning = ref(false)
const path = ref(null)

async function replan() {
  replanning.value = true
  try {
    path.value = await api.replanPath()
    ElMessage.success(`已按最新成绩重排，新版本 ${path.value.version}`)
  } finally {
    replanning.value = false
  }
}

function go(a) {
  if (a.type === 'video' && a.videoId) {
    router.push({
      path: '/student/player',
      query: { videoId: a.videoId, startMs: a.startMs ?? 0, endMs: a.endMs ?? '' }
    })
    return
  }
  if (a.type === 'quiz') {
    ElMessage.info('小节测验页还没做，先作占位——接口已在契约里')
    return
  }
  router.push('/student/course-content')
}

onMounted(async () => {
  try { path.value = await api.getPath() } finally { loading.value = false }
})
</script>

<style scoped>
.head { display: flex; align-items: flex-start; justify-content: space-between; gap: 16px; }
.head-ops { display: flex; align-items: center; gap: 10px; }
.ver { font-size: 11.5px; }
.stack { display: flex; flex-direction: column; gap: 16px; }

.stale {
  display: flex; align-items: center; justify-content: space-between; gap: 14px;
  background: #fffbeb; border: 1px solid #fde68a; border-radius: 12px; padding: 11px 14px;
}
.stale-left { display: flex; align-items: center; gap: 8px; font-size: 13px; }
.stale-text { color: #6b5f45; margin-left: 8px; }

.stats { display: flex; gap: 8px; flex-wrap: wrap; margin: 4px 0 14px; }
.chip { font-size: 11.5px; padding: 3px 10px; border-radius: 999px; white-space: nowrap; }
.chip.done { background: #ecfdf5; color: #047857; }
.chip.review { background: #fef2f2; color: #b91c1c; }
.chip.pending { background: #eef2ff; color: #4338ca; }
.chip.learn { background: #f4f5f8; color: #5b6478; }
.chip.missing { background: #f8fafc; color: #94a3b8; border: 1px dashed #cbd5e1; }

.nodes { display: flex; flex-direction: column; }
.node { display: flex; gap: 12px; padding: 15px 0; border-top: 1px dashed var(--line); }
.node:first-child { border-top: none; padding-top: 4px; }
.node.done { opacity: 0.62; }
.node.missing { opacity: 0.6; }
.order {
  width: 26px; height: 26px; flex: 0 0 26px; border-radius: 8px;
  display: grid; place-items: center; font-size: 12.5px; font-weight: 700;
  background: #eef1fb; color: #4b53c8;
}
.node.review .order { background: #fef2f2; color: #b91c1c; }
.node.pending .order { background: #eef2ff; color: #4338ca; }
.node.learn .order { background: #f4f5f8; color: #5b6478; }
.node.missing .order { background: #f8fafc; color: #94a3b8; }

.node-body { flex: 1; min-width: 0; }
.line { display: flex; align-items: center; gap: 8px; flex-wrap: wrap; }
.title { font-size: 14.5px; font-weight: 620; }
.status { font-size: 11px; padding: 2px 8px; border-radius: 999px; }
.status.done { background: #ecfdf5; color: #047857; }
.status.review { background: #fef2f2; color: #b91c1c; }
.status.pending { background: #eef2ff; color: #4338ca; }
.status.learn { background: #f4f5f8; color: #5b6478; }
.status.missing { background: #f8fafc; color: #94a3b8; border: 1px dashed #cbd5e1; }
.score { margin-left: auto; font-size: 11.5px; color: var(--ink-3); }
.pending-score { color: #4338ca; }

.reason { font-size: 12.5px; color: #4a5468; line-height: 1.7; margin: 7px 0 10px; }
.src { font-size: 10.5px; padding: 1px 6px; border-radius: 5px; margin-right: 5px; }
.src.agent { background: #eef1fb; color: #4b53c8; }
.src.code { background: #f4f5f8; color: #6b7280; }
.src.rule { background: #fdf6e7; color: #8a6d3b; }
.actions { display: flex; gap: 8px; flex-wrap: wrap; }
.btn-ico { margin-right: 4px; }
.no-action { font-size: 12px; }

.trace { display: flex; flex-direction: column; }
.step { display: flex; gap: 10px; align-items: flex-start; padding: 8px 0; }
.step-ico { width: 26px; height: 26px; border-radius: 8px; display: grid; place-items: center; flex: 0 0 26px; background: #f2f4fa; color: #6b7280; }
.step-ico.agent { background: #eef1fb; color: #4b53c8; }
.step-body { flex: 1; min-width: 0; }
.step-top { display: flex; align-items: center; gap: 6px; }
.step-label { font-size: 13px; font-weight: 560; }
.step-src { font-size: 10px; color: var(--ink-3); background: #f5f6fa; padding: 1px 6px; border-radius: 5px; }
.step-detail { font-size: 11.8px; color: var(--ink-3); line-height: 1.6; margin-top: 3px; }
.step-ms { font-size: 11px; color: var(--ink-3); font-variant-numeric: tabular-nums; }
.basis { font-size: 12px; color: var(--ink-3); line-height: 1.7; }

.rule-table { display: flex; flex-direction: column; gap: 8px; }
.rule-row { display: flex; align-items: center; gap: 8px; font-size: 12px; color: #4a5468; }
.rule-row .chip { flex: 0 0 auto; }
.note { font-size: 11.5px; color: var(--ink-3); line-height: 1.7; margin: 12px 0 0; }
</style>
