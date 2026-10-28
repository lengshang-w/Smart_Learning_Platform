<template>
  <div class="page">
    <div class="head">
      <div>
        <h2 class="page-title">课程内容</h2>
        <p class="page-sub">机器学习基础 · 第 2 章 线性模型 · 2.3 梯度下降</p>
      </div>
      <el-button :type="completed ? 'success' : 'primary'" :icon="Check" @click="markDone">
        {{ completed ? '已完成（掌握度 0.61）' : '标记完成' }}
      </el-button>
    </div>

    <el-skeleton v-if="loading" :rows="8" animated />

    <div v-else class="layout">
      <!-- 目录 -->
      <div class="card toc">
        <div class="card-head"><h3 class="card-title">章节目录</h3></div>
        <div v-for="s in course.sections" :key="s.id" class="sec">
          <div class="sec-title">{{ s.title }}</div>
          <div
            v-for="p in s.points"
            :key="p.id"
            class="point"
            :class="{ active: p.id === current, done: p.status === 'done' }"
            @click="current = p.id"
          >
            <span class="p-dot" :class="p.status"></span>
            <span class="p-title">{{ p.title }}</span>
            <span v-if="p.mastery" class="p-m">{{ Math.round(p.mastery * 100) }}</span>
          </div>
        </div>
      </div>

      <!-- 播放区 -->
      <div class="center">
        <div class="card player-card">
          <div class="video" :class="{ playing }">
            <div class="video-grid"></div>
            <div class="video-top">
              <span class="video-badge">MOOC 视频 · 12:22</span>
              <span class="video-src">资源来自教师上传</span>
            </div>
            <button class="play" @click="playing = !playing">
              <el-icon :size="26"><VideoPause v-if="playing" /><VideoPlay v-else /></el-icon>
            </button>
            <div class="video-caption">
              <span class="kp">当前知识点：{{ currentKp?.title }}</span>
              <span class="mono">{{ secText(playhead) }} / 12:22</span>
            </div>
            <div class="video-bar" @click="seekByEvent">
              <div class="bar-fill" :style="{ width: pctOf(playhead) + '%' }"></div>
              <span
                v-for="(m, i) in videoTimeline"
                :key="i"
                class="mark"
                :title="m.title"
                :style="{ left: pctOf(m.startSec) + '%' }"
              ></span>
            </div>
          </div>

          <div class="timeline">
            <div
              v-for="m in videoTimeline"
              :key="m.pointId + m.startSec"
              class="tl-item"
              :class="{ on: m === currentKp }"
              @click="seekTo(m.startSec)"
            >
              <span class="tl-t">{{ secText(m.startSec) }}</span>
              <span class="tl-title">{{ m.title }}</span>
            </div>
          </div>
        </div>

        <div class="card" style="margin-top: 16px">
          <el-tabs v-model="tab">
            <el-tab-pane label="即时测验" name="quiz">
              <div class="quiz">
                <div class="quiz-q">
                  <div class="q-text">1. 学习率设置过大时，最可能出现什么现象？</div>
                  <el-radio-group v-model="answers.q1" :disabled="submitted">
                    <el-radio value="a">收敛变慢，损失下降平缓</el-radio>
                    <el-radio value="b">损失震荡甚至发散，出现 NaN</el-radio>
                    <el-radio value="c">完全不受影响</el-radio>
                  </el-radio-group>
                </div>
                <div class="quiz-q">
                  <div class="q-text">2. 小批量梯度下降相比批量梯度下降的主要优势是？</div>
                  <el-radio-group v-model="answers.q2" :disabled="submitted">
                    <el-radio value="a">每次更新计算量更小、更容易跳出局部极小</el-radio>
                    <el-radio value="b">一定收敛到全局最优</el-radio>
                    <el-radio value="c">不需要学习率</el-radio>
                  </el-radio-group>
                </div>
                <div class="quiz-q">
                  <div class="q-text">3. 判断梯度下降「收敛」通常看什么？</div>
                  <el-radio-group v-model="answers.q3" :disabled="submitted">
                    <el-radio value="a">参数更新的幅度或损失变化小于阈值</el-radio>
                    <el-radio value="b">训练轮数达到 100 轮</el-radio>
                    <el-radio value="c">准确率达到 100%</el-radio>
                  </el-radio-group>
                </div>
                <div class="quiz-actions">
                  <el-button type="primary" :disabled="submitted || !allAnswered" @click="submitQuiz">提交</el-button>
                  <span v-if="submitted" class="quiz-score">得分 {{ score }}/3 · 已写入学习证据</span>
                </div>
                <div v-if="submitted" class="explain">
                  <div class="explain-head">
                    <span class="src-tag agent">AI 解释</span>
                    <span class="muted">答错题已定位到知识点</span>
                  </div>
                  <p>{{ explain }}</p>
                </div>
              </div>
            </el-tab-pane>

            <el-tab-pane label="学习笔记" name="note">
              <div class="notes">
                <el-input
                  v-model="noteDraft"
                  type="textarea"
                  :rows="3"
                  placeholder="记点什么…（自动附带当前时间戳）"
                />
                <div class="note-actions">
                  <el-button type="primary" size="small" @click="saveNote">保存笔记</el-button>
                  <el-button size="small" text @click="exportNotes">导出 Markdown</el-button>
                </div>
                <div v-for="n in notes" :key="n.id" class="note">
                  <span class="note-time mono">{{ secText(n.atSec) }}</span>
                  <span class="note-text">{{ n.text }}</span>
                  <el-button text size="small" @click="seekTo(n.atSec)">跳转</el-button>
                </div>
                <div v-if="!notes.length" class="muted" style="padding: 8px 0">还没有笔记</div>
              </div>
            </el-tab-pane>

            <el-tab-pane label="知识点说明" name="kp">
              <div class="kp-detail">
                <h4>{{ currentKp?.title }}</h4>
                <p>
                  梯度下降通过沿损失函数负梯度方向迭代更新参数。学习率决定每一步的步长：
                  过大会导致震荡或发散，过小则收敛缓慢。实际训练中通常配合动量、自适应学习率等方法。
                </p>
                <div class="kp-meta">
                  <span class="tag-soft">对应视频 {{ secText(currentKp?.startSec || 0) }} – {{ secText(currentKp?.endSec || 0) }}</span>
                  <span class="tag-soft">本知识点掌握度 41%</span>
                </div>
              </div>
            </el-tab-pane>
          </el-tabs>
        </div>
      </div>

      <!-- 助教 -->
      <div class="card assist">
        <div class="card-head">
          <h3 class="card-title">课程助教</h3>
          <span class="src-tag agent">Agent</span>
        </div>
        <div class="chat">
          <div class="msg bot">
            <div class="bubble">
              我是这门课的助教，回答会带出处。可以先问我「学习率怎么选」。
            </div>
          </div>
          <div v-if="asking" class="msg bot"><div class="bubble typing">正在检索课程资料…</div></div>
          <div v-if="reply" class="msg bot">
            <div class="bubble">
              {{ reply.answer }}
              <div class="cite" v-for="c in reply.citations" :key="c.title">
                <el-icon><Position /></el-icon> {{ c.title }} · {{ secText(c.atSec) }}
              </div>
            </div>
          </div>
        </div>
        <el-input
          v-model="question"
          placeholder="问点什么…"
          @keyup.enter="ask"
        >
          <template #append><el-button :icon="Promotion" @click="ask" /></template>
        </el-input>
        <div class="quick">
          <el-tag v-for="q in quickAsk" :key="q" size="small" effect="plain" @click="question = q; ask()">{{ q }}</el-tag>
        </div>
      </div>
    </div>
  </div>
</template>

<script setup>
import { computed, onMounted, ref } from 'vue'
import { useRoute } from 'vue-router'
import { ElMessage } from 'element-plus'
import { Check, VideoPlay, VideoPause, Position, Promotion } from '@element-plus/icons-vue'
import { api } from '../api'
import { videoTimeline } from '../mock/data'

const route = useRoute()
const loading = ref(true)
const course = ref(null)
const current = ref(route.query.point || 'p2-3')
const playing = ref(false)
const playhead = ref(Number(route.query.t) || 412)
const tab = ref('quiz')
const completed = ref(false)

const notes = ref([
  { id: 1, atSec: 412, text: '学习率 0.5 时 loss 在第 3 轮直接 NaN，这里要记一下。' }
])
const noteDraft = ref('')

const answers = ref({ q1: '', q2: '', q3: '' })
const submitted = ref(false)
const score = ref(0)
const explain = ref('')

const question = ref('')
const asking = ref(false)
const reply = ref(null)
const quickAsk = ['学习率怎么选', '为什么要小批量', '收敛怎么判断']

const currentKp = computed(() => videoTimeline.find((m) => playhead.value >= m.startSec && playhead.value < m.endSec) || videoTimeline[0])
const allAnswered = computed(() => answers.value.q1 && answers.value.q2 && answers.value.q3)

const pctOf = (s) => Math.min(100, (s / 742) * 100)
const secText = (s) => `${String(Math.floor(s / 60)).padStart(2, '0')}:${String(Math.round(s % 60)).padStart(2, '0')}`
const seekTo = (s) => { playhead.value = s; playing.value = true }
const seekByEvent = (e) => {
  const rect = e.currentTarget.getBoundingClientRect()
  playhead.value = Math.round(((e.clientX - rect.left) / rect.width) * 742)
}

function submitQuiz() {
  score.value = [answers.value.q1 === 'b', answers.value.q2 === 'a', answers.value.q3 === 'a'].filter(Boolean).length
  submitted.value = true
  explain.value = score.value === 3
    ? '三题全对：你已经区分了学习率过大的现象、小批量的优势与收敛判据。下一步可以看「正则化」。'
    : '第 1 题对应「学习率的影响」（03:06–06:12）：学习率过大会让参数更新跨过最低点，损失震荡甚至发散。这与你第 2 章小测的错误一致，已记入薄弱点。'
  ElMessage.success('测验结果已写入学习证据')
}

function saveNote() {
  if (!noteDraft.value.trim()) return
  notes.value.unshift({ id: Date.now(), atSec: playhead.value, text: noteDraft.value.trim() })
  noteDraft.value = ''
  ElMessage.success('笔记已保存')
}

function exportNotes() {
  const md = notes.value.map((n) => `- [${secText(n.atSec)}] ${n.text}`).join('\n')
  const blob = new Blob([`# ${current.value} 笔记\n\n${md}`], { type: 'text/markdown' })
  const a = document.createElement('a')
  a.href = URL.createObjectURL(blob)
  a.download = 'notes.md'
  a.click()
}

function markDone() {
  completed.value = true
  ElMessage.success('已标记完成，掌握度 0.41 → 0.61（待提升）')
}

async function ask() {
  if (!question.value.trim() || asking.value) return
  asking.value = true
  reply.value = null
  try { reply.value = await api.askAssistant(question.value) } finally { asking.value = false }
}

onMounted(async () => {
  try { course.value = await api.getCourse() } finally { loading.value = false }
})
</script>

<style scoped>
.head { display: flex; align-items: flex-start; justify-content: space-between; gap: 16px; }
.layout { display: grid; grid-template-columns: 258px minmax(0, 1fr) 316px; gap: 16px; align-items: start; }
@media (max-width: 1280px) { .layout { grid-template-columns: 1fr; } }

.toc { max-height: 640px; overflow: auto; }
.sec + .sec { margin-top: 12px; }
.sec-title { font-size: 12px; color: var(--ink-3); margin: 6px 0; }
.point { display: flex; align-items: center; gap: 8px; padding: 7px 9px; border-radius: 9px; cursor: pointer; font-size: 13px; }
.point:hover { background: #f6f8fd; }
.point.active { background: #eef1fb; color: #3f46b8; font-weight: 600; }
.point.done .p-title { color: var(--ink-2); }
.p-dot { width: 7px; height: 7px; border-radius: 50%; background: #d7dce8; flex: 0 0 7px; }
.p-dot.done { background: #10b981; }
.p-dot.learning { background: #f59e0b; }
.p-m { margin-left: auto; font-size: 11px; color: var(--ink-3); }

.player-card { padding: 14px; }
.video {
  position: relative; aspect-ratio: 16 / 9; border-radius: 12px; overflow: hidden;
  background: radial-gradient(120% 120% at 15% 10%, #2b3a67 0%, #131a2f 55%, #0b0f1c 100%);
  color: #dbe3f5;
}
.video-grid {
  position: absolute; inset: 0;
  background-image: linear-gradient(rgba(255, 255, 255, 0.04) 1px, transparent 1px), linear-gradient(90deg, rgba(255, 255, 255, 0.04) 1px, transparent 1px);
  background-size: 44px 44px;
}
.video-top { position: absolute; top: 14px; left: 16px; right: 16px; display: flex; justify-content: space-between; font-size: 11.5px; color: #9fb0d0; }
.video-badge { background: rgba(99, 102, 241, 0.24); border: 1px solid rgba(129, 140, 248, 0.35); padding: 3px 9px; border-radius: 999px; color: #c7d2fe; }
.play {
  position: absolute; left: 50%; top: 48%; transform: translate(-50%, -50%);
  width: 62px; height: 62px; border-radius: 50%; border: none; cursor: pointer;
  background: rgba(255, 255, 255, 0.14); color: #fff; display: grid; place-items: center;
  backdrop-filter: blur(6px); transition: transform 0.15s ease, background 0.15s ease;
}
.play:hover { transform: translate(-50%, -50%) scale(1.06); background: rgba(255, 255, 255, 0.22); }
.video-caption { position: absolute; left: 16px; right: 16px; bottom: 26px; display: flex; justify-content: space-between; font-size: 12px; }
.kp { color: #c7d2fe; }
.video-bar { position: absolute; left: 0; right: 0; bottom: 0; height: 6px; background: rgba(255, 255, 255, 0.12); cursor: pointer; }
.bar-fill { height: 100%; background: linear-gradient(90deg, #6366f1, #14b8a6); }
.mark { position: absolute; top: -3px; width: 2px; height: 12px; background: #fbbf24; border-radius: 1px; }

.timeline { display: flex; gap: 8px; margin-top: 12px; flex-wrap: wrap; }
.tl-item { display: flex; align-items: center; gap: 6px; padding: 6px 10px; border-radius: 9px; background: #f7f8fc; border: 1px solid var(--line); cursor: pointer; font-size: 12px; }
.tl-item.on { background: #eef1fb; border-color: #c7ccf5; color: #3f46b8; }
.tl-t { font-family: Consolas, monospace; color: var(--ink-3); font-size: 11px; }

.quiz-q { padding: 10px 0; border-bottom: 1px dashed var(--line); }
.q-text { font-size: 13.5px; font-weight: 550; margin-bottom: 8px; }
.quiz-actions { display: flex; align-items: center; gap: 12px; padding-top: 14px; }
.quiz-score { font-size: 12.5px; color: #0f766e; }
.explain { margin-top: 12px; background: #f7f9ff; border: 1px solid #e4e9f7; border-radius: 10px; padding: 12px; }
.explain p { font-size: 12.5px; line-height: 1.75; color: #3d4761; margin: 8px 0 0; }
.explain-head { display: flex; align-items: center; gap: 8px; }
.src-tag { font-size: 10.5px; padding: 1px 7px; border-radius: 5px; }
.src-tag.agent { background: #eef1fb; color: #4b53c8; }

.note-actions { display: flex; gap: 6px; margin: 8px 0; }
.note { display: flex; align-items: center; gap: 10px; padding: 8px 0; border-top: 1px dashed var(--line); font-size: 12.5px; }
.note-time { color: #4b53c8; font-size: 11.5px; }
.note-text { flex: 1; color: var(--ink-2); }
.kp-detail h4 { margin: 4px 0 8px; font-size: 14px; }
.kp-detail p { font-size: 13px; line-height: 1.8; color: #4a5468; }
.kp-meta { display: flex; gap: 8px; margin-top: 6px; }

.assist { position: sticky; top: 76px; display: flex; flex-direction: column; gap: 10px; }
.chat { max-height: 340px; overflow: auto; display: flex; flex-direction: column; gap: 10px; }
.msg { display: flex; }
.bubble { background: #f5f7fc; border: 1px solid var(--line); border-radius: 10px; padding: 10px 12px; font-size: 12.5px; line-height: 1.75; color: #3d4761; }
.bubble.typing { color: var(--ink-3); }
.cite { margin-top: 8px; font-size: 11.5px; color: #4b53c8; display: flex; align-items: center; gap: 4px; }
.quick { display: flex; gap: 6px; flex-wrap: wrap; }
.quick :deep(.el-tag) { cursor: pointer; }
</style>
