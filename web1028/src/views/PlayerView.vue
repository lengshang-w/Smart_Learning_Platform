<template>
  <div class="page">
    <div class="head">
      <div>
        <h2 class="page-title">片段播放</h2>
        <p class="page-sub">
          <template v-if="info">
            《{{ info.title }}》 · {{ isClip ? `片段 ${fmt(clipStart)}–${fmt(clipEnd)}` : '整段视频' }} · 视频 {{ info.videoId }}
          </template>
          <template v-else>正在获取播放信息…</template>
        </p>
      </div>
      <el-button :icon="Back" @click="back">返回</el-button>
    </div>

    <el-skeleton v-if="loading" :rows="6" animated />

    <el-result v-else-if="error" icon="warning" title="无法播放" :sub-title="error">
      <template #extra>
        <el-button type="primary" @click="load">重试</el-button>
      </template>
    </el-result>

    <div v-else class="grid grid-main">
      <div class="card player-card">
        <div class="video" :class="{ playing }">
          <div class="video-grid"></div>
          <div class="video-top">
            <span class="badge">{{ isClip ? '片段播放' : '整段播放' }} · {{ fmt(clipEnd - clipStart) }}</span>
            <span class="src">地址由 C 的 playback 下发</span>
          </div>
          <button class="play" @click="toggle">
            <el-icon :size="26"><VideoPause v-if="playing" /><VideoPlay v-else /></el-icon>
          </button>
          <div class="caption">
            <span class="kp">{{ info.title }}</span>
            <span class="mono">{{ fmt(playhead) }} / {{ fmt(clipEnd) }}</span>
          </div>
          <div class="bar" @click="seek">
            <div class="fill" :style="{ width: pct + '%' }"></div>
          </div>
        </div>

        <div v-if="ended" class="ended">
          <el-icon color="#f59e0b"><WarningFilled /></el-icon>
          <span>本片段已结束（{{ fmt(clipEnd) }}）</span>
          <el-button size="small" text type="primary" @click="continueWatching">继续观看原视频</el-button>
        </div>

        <div class="hint">
          定位到 <span class="mono">{{ fmt(clipStart) }}</span> 起播；播到片段末尾只提示、不强制暂停。
          刷新页面仍会落在片段起点。
        </div>
      </div>

      <div class="stack">
        <div class="card">
          <div class="card-head"><h3 class="card-title">播放信息</h3></div>
          <div class="kv"><span>视频 ID</span><b class="mono">{{ info.videoId }}</b></div>
          <div class="kv"><span>起止</span><b>{{ fmt(clipStart) }} – {{ fmt(clipEnd) }}</b></div>
          <div class="kv"><span>总时长</span><b>{{ fmt(info.durationMs) }}</b></div>
          <div class="kv"><span>地址有效期</span><b>{{ expiresText }}</b></div>
          <el-button v-if="expired" size="small" type="warning" plain style="margin-top: 10px" @click="reloadKeepPosition">
            地址已过期，重新获取
          </el-button>
        </div>

        <div class="card">
          <div class="card-head"><h3 class="card-title">学习记录</h3></div>
          <div class="kv"><span>已看</span><b>{{ fmt(Math.max(0, playhead - clipStart)) }}</b></div>
          <div class="kv"><span>状态</span><b>{{ ended ? '片段已播完' : playing ? '播放中' : '暂停' }}</b></div>
          <p class="note">
            {{ sectionId ? `从「${sectionId}」进入` : '从助手或路径直接进入，无小节上下文' }}；
            同一学生对同一视频共用进度，时长不重复累计。
          </p>
        </div>
      </div>
    </div>
  </div>
</template>

<script setup>
import { computed, onBeforeUnmount, onMounted, ref } from 'vue'
import { useRoute, useRouter } from 'vue-router'
import { Back, VideoPlay, VideoPause, WarningFilled } from '@element-plus/icons-vue'
import { api } from '../api'

const route = useRoute()
const router = useRouter()

const loading = ref(true)
const error = ref('')
const info = ref(null)
const playing = ref(false)
const playhead = ref(0)
const ended = ref(false)
const clipStart = ref(0)
const clipEnd = ref(0)
const sectionId = ref('')
let timer = null

const isClip = computed(() => clipEnd.value - clipStart.value < (info.value?.durationMs || 0) - 1)

const fmt = (ms) => {
  const s = Math.max(0, Math.round(ms / 1000))
  return `${String(Math.floor(s / 60)).padStart(2, '0')}:${String(s % 60).padStart(2, '0')}`
}
const pct = computed(() => {
  const span = clipEnd.value - clipStart.value || 1
  return Math.min(100, Math.max(0, ((playhead.value - clipStart.value) / span) * 100))
})
const expiresText = computed(() => (info.value ? new Date(info.value.expiresAt).toLocaleString('zh-CN', { hour12: false }) : '—'))
const expired = computed(() => info.value && new Date(info.value.expiresAt).getTime() < Date.now())

function tick() {
  if (!playing.value || !info.value) return
  playhead.value = Math.min(clipEnd.value, playhead.value + 1000)
  if (playhead.value >= clipEnd.value) {
    playing.value = false
    ended.value = true
  }
}

function start() {
  clearInterval(timer)
  timer = setInterval(tick, 900)
}

async function load() {
  loading.value = true
  error.value = ''
  try {
    const videoId = String(route.query.videoId || '')
    if (!videoId) { error.value = '缺少 videoId'; return }
    const res = await api.getPlayback(videoId)
    if (!res.ok) {
      error.value = res.code === 'VIDEO_NOT_FOUND' ? '视频不存在或尚未发布' : '接口返回错误'
      return
    }
    info.value = res
    const s = Number(route.query.startMs || 0)
    const e = Number(route.query.endMs || 0)
    clipStart.value = Math.max(0, Math.min(s, res.durationMs))
    clipEnd.value = e > clipStart.value ? Math.min(e, res.durationMs) : res.durationMs
    sectionId.value = String(route.query.sectionId || '')
    playhead.value = clipStart.value
    ended.value = false
    playing.value = false
  } catch (e) {
    error.value = '网络错误或服务不可用'
  } finally {
    loading.value = false
  }
}

function toggle() {
  if (!info.value) return
  if (ended.value) { playhead.value = clipEnd.value; ended.value = false }
  playing.value = !playing.value
}

function seek(e) {
  const rect = e.currentTarget.getBoundingClientRect()
  const ratio = (e.clientX - rect.left) / rect.width
  playhead.value = Math.round(clipStart.value + ratio * (clipEnd.value - clipStart.value))
  ended.value = false
}

function continueWatching() {
  ended.value = false
  clipEnd.value = info.value.durationMs
  playing.value = true
}

async function reloadKeepPosition() {
  const pos = playhead.value
  await load()
  playhead.value = pos
}

function back() {
  router.back()
}

onMounted(async () => {
  await load()
  start()
})

onBeforeUnmount(() => clearInterval(timer))
</script>

<style scoped>
.head { display: flex; align-items: flex-start; justify-content: space-between; gap: 16px; }
.stack { display: flex; flex-direction: column; gap: 16px; }

.player-card { padding: 14px; }
.video {
  position: relative; aspect-ratio: 16 / 9; border-radius: 12px; overflow: hidden; color: #dbe3f5;
  background: radial-gradient(120% 120% at 15% 10%, #2b3a67 0%, #131a2f 55%, #0b0f1c 100%);
}
.video-grid { position: absolute; inset: 0; background-image: linear-gradient(rgba(255,255,255,0.04) 1px, transparent 1px), linear-gradient(90deg, rgba(255,255,255,0.04) 1px, transparent 1px); background-size: 44px 44px; }
.video-top { position: absolute; top: 14px; left: 16px; right: 16px; display: flex; justify-content: space-between; font-size: 11.5px; color: #9fb0d0; }
.badge { background: rgba(99,102,241,0.24); border: 1px solid rgba(129,140,248,0.35); padding: 3px 9px; border-radius: 999px; color: #c7d2fe; }
.play { position: absolute; left: 50%; top: 46%; transform: translate(-50%, -50%); width: 62px; height: 62px; border-radius: 50%; border: none; cursor: pointer; background: rgba(255,255,255,0.14); color: #fff; display: grid; place-items: center; backdrop-filter: blur(6px); }
.play:hover { background: rgba(255,255,255,0.22); }
.caption { position: absolute; left: 16px; right: 16px; bottom: 26px; display: flex; justify-content: space-between; font-size: 12px; }
.kp { color: #c7d2fe; }
.mono { font-variant-numeric: tabular-nums; }
.bar { position: absolute; left: 0; right: 0; bottom: 0; height: 6px; background: rgba(255,255,255,0.12); cursor: pointer; }
.fill { height: 100%; background: linear-gradient(90deg, #6366f1, #14b8a6); }

.ended { display: flex; align-items: center; gap: 8px; margin-top: 12px; font-size: 12.5px; color: #6b5f45; background: #fffbeb; border: 1px solid #fde68a; border-radius: 10px; padding: 8px 12px; }
.hint { margin-top: 10px; font-size: 12px; color: var(--ink-3); line-height: 1.7; }

.kv { display: flex; justify-content: space-between; font-size: 12.5px; padding: 7px 0; border-top: 1px dashed var(--line); }
.kv:first-of-type { border-top: none; }
.kv span { color: var(--ink-3); }
.note { font-size: 11.5px; color: var(--ink-3); line-height: 1.7; margin: 10px 0 0; }
</style>
