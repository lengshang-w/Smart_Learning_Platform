// 接口层：目前全部走本地 mock（USE_MOCK = true）
// 接后端时把 USE_MOCK 改成 false，并填 VITE_API_BASE。字段契约见 docs/学生端接口契约.md

import { home, course, twin } from '../mock/data'
import { learningPath } from '../mock/path'
import { resources, weakPointIds } from '../mock/resources'
import { quizBank } from '../mock/quiz'

const USE_MOCK = true
const BASE = import.meta.env.VITE_API_BASE || 'http://127.0.0.1:8000'
const delay = (ms) => new Promise((r) => setTimeout(r, ms))

// 测验作答的"服务端"状态：真实实现里在数据库，这里放内存
const attempts = new Map()
let attemptSeq = 0

async function request(path, options = {}) {
  const res = await fetch(`${BASE}${path}`, {
    headers: { 'Content-Type': 'application/json' },
    ...options
  })
  if (!res.ok) throw new Error(`${path} ${res.status}`)
  return res.json()
}

export const api = {
  async getHome() {
    if (USE_MOCK) { await delay(220); return structuredClone(home) }
    return request('/api/student/home')
  },

  async getCourse() {
    if (USE_MOCK) { await delay(260); return structuredClone(course) }
    return request('/api/student/course-content')
  },

  async getPath() {
    if (USE_MOCK) { await delay(220); return structuredClone(learningPath) }
    return request('/api/learning-plan/current')
  },

  // 重新规划：只有学生点击才生成新版本（POST /api/learning-plan/replan）
  async replanPath() {
    if (USE_MOCK) {
      await delay(1400)
      const p = structuredClone(learningPath)
      p.version = 'v6'
      p.stale = false
      p.updatedAt = new Date().toLocaleString('zh-CN', { hour12: false }).replace(/\//g, '-')
      p.trace = [
        { ...p.trace[0], ms: 70 },
        { ...p.trace[1], detail: '取最新一次已提交：2.2 最小二乘 2/5（10-27 18:30）', ms: 110 },
        p.trace[2],
        { ...p.trace[3], detail: '6 条理由，全部引用了分数与阈值', ms: 760 }
      ]
      return p
    }
    return request('/api/learning-plan/replan', { method: 'POST', body: JSON.stringify({}) })
  },

  // 播放信息（C 提供）：按 videoId 取地址；片段起止由调用方传入
  async getPlayback(videoId) {
    if (USE_MOCK) {
      await delay(240)
      const r = resources.find((x) => x.videoId === videoId)
      if (!r) return { ok: false, code: 'VIDEO_NOT_FOUND' }
      return {
        ok: true,
        videoId,
        title: r.videoTitle || r.title,
        playUrl: `mock://${videoId}`,
        expiresAt: new Date(Date.now() + 2 * 3600 * 1000).toISOString(),
        durationMs: 900000
      }
    }
    return request(`/api/videos/${videoId}/playback`)
  },

  async getTwin() {
    if (USE_MOCK) { await delay(240); return structuredClone(twin) }
    return request('/api/student/student-twin')
  },

  // 课程页右侧助教（成员 2 的接口）
  async askAssistant(question) {
    if (USE_MOCK) {
      await delay(700)
      return {
        answer: '梯度下降每次沿负梯度方向走一步，步长就是学习率。你可以先看 186–372 秒这段：学习率过大时损失会震荡甚至发散，过小则收敛很慢。',
        citations: [{ title: '梯度下降 · 学习率的影响', atMs: 186000, videoId: 'v-p2-3' }],
        source: 'agent'
      }
    }
    return request('/api/assistant/ask', { method: 'POST', body: JSON.stringify({ question }) })
  },

  // 资源中心：浏览与筛选（GET /api/resources）
  async getResources() {
    if (USE_MOCK) { await delay(200); return structuredClone(resources) }
    return request('/api/resources')
  },

  // 资源推荐：检索（向量库）→ 规则打分 → 模型写理由。trace 供页面演"协作过程"
  // 真实接口：POST /api/recommend { query, pointIds, limit }
  async recommend(query = '') {
    if (!USE_MOCK) {
      return request('/api/recommend', {
        method: 'POST',
        body: JSON.stringify({ query, limit: 6 })
      })
    }
    await delay(950)
    const q = String(query || '').trim()
    const tokens = q.split(/[\s,，。！？、]+/).filter(Boolean)

    const hit = (r) => r.points.some((p) => tokens.some((t) => p.name.includes(t) || t.includes(p.name)))
    let pool = tokens.length ? resources.filter(hit) : []
    let fallback = false
    if (!pool.length) {
      pool = resources.filter((r) => r.points.some((p) => weakPointIds.includes(p.id)))
      fallback = true
    }

    const items = pool.map((r) => {
      const pointScore = tokens.length ? 1 : 0.75
      const minutes = Math.round(r.durationMs / 60000)
      const durationScore = minutes <= 12 ? 1 : minutes <= 20 ? 0.85 : 0.7
      const roleScore = r.roles.includes('易错辨析') ? 0.9 : 0.7
      const freshScore = r.quality
      const score = 0.4 * pointScore + 0.25 * durationScore + 0.2 * roleScore + 0.15 * freshScore
      const p = r.points[0]
      const reason = fallback
        ? `你在「${p.name}」上的掌握度偏低，这条正好覆盖该知识点，约 ${minutes} 分钟。`
        : `与「${p.name}」直接相关，${minutes} 分钟，${r.roles.join('、')}。`
      return {
        ...r,
        score: Math.round(score * 100) / 100,
        breakdown: {
          point: Math.round(pointScore * 100) / 100,
          duration: Math.round(durationScore * 100) / 100,
          role: Math.round(roleScore * 100) / 100,
          fresh: Math.round(freshScore * 100) / 100
        },
        reason,
        source: tokens.length ? 'agent' : 'rule'
      }
    }).sort((a, b) => b.score - a.score).slice(0, 6)

    const trace = [
      { key: 'parse', label: '理解检索意图', detail: q ? `「${q}」→ 知识点：${[...new Set(items.flatMap((i) => i.points.map((p) => p.name)))].join('、')}` : '未输入需求，按薄弱点推荐', source: tokens.length ? 'agent' : 'code', ms: 620 },
      { key: 'retrieve', label: '向量检索资源库', detail: `召回 ${pool.length} 条候选（HNSW，k=20，cosine）`, source: 'code', ms: 180 },
      { key: 'rank', label: '规则打分排序', detail: '知识点 0.4 / 时长 0.25 / 教学作用 0.2 / 质量 0.15', source: 'code', ms: 40 },
      { key: 'explain', label: '生成推荐理由', detail: `${items.length} 条理由，均引用了知识点与时长`, source: 'agent', ms: 780 }
    ]

    return { items, trace, fallback, total: pool.length }
  },

  // 记录资源点击（写证据）：POST /api/evidence { type: 'resource_event' }
  async openResource(id) {
    if (USE_MOCK) { await delay(120); return { accepted: true, resourceId: id } }
    return request('/api/evidence', {
      method: 'POST',
      body: JSON.stringify({
        eventId: `open_${id}_${Date.now()}`,
        type: 'resource_event',
        payload: { resourceId: id, kind: 'open' },
        occurredAt: new Date().toISOString()
      })
    })
  },

  // ---------- 小节测验（契约 §7.3）：开始作答 / 提交 / 结果 ----------
  async startQuizAttempt(quizId) {
    if (USE_MOCK) {
      await delay(260)
      // 开始作答时固化快照：题目、选项、答案、分值都在这一刻定下来
      const snapshot = structuredClone(quizBank)
      const attemptId = `attempt_${++attemptSeq}_${Date.now()}`
      attempts.set(attemptId, { snapshot, result: null })
      return {
        attemptId,
        title: snapshot.title,
        allowRetry: snapshot.allowRetry,
        questions: snapshot.questions.map((q) => ({
          questionId: q.questionId,
          questionType: q.questionType,
          points: q.points,
          stem: q.stem,
          options: q.options.map((o) => ({ ...o }))
          // 注意：不带 correctOptionIds / explanation
        }))
      }
    }
    return request(`/api/quizzes/${quizId}/attempts`, { method: 'POST' })
  },

  async submitAttempt(attemptId, answers) {
    if (USE_MOCK) {
      await delay(320)
      const rec = attempts.get(attemptId)
      if (!rec) throw new Error('attempt not found')
      if (rec.result) return structuredClone(rec.result) // 同一 attempt 重复提交返回原结果
      let score = 0
      let total = 0
      const items = rec.snapshot.questions.map((q) => {
        total += q.points
        const got = answers.find((a) => a.questionId === q.questionId)?.selectedOptionIds || []
        const correct =
          got.length === q.correctOptionIds.length && q.correctOptionIds.every((id) => got.includes(id))
        const s = correct ? q.points : 0
        score += s
        return {
          questionId: q.questionId,
          score: s,
          correct,
          selectedOptionIds: got,
          correctOptionIds: [...q.correctOptionIds],
          explanation: q.explanation
        }
      })
      rec.result = { attemptId, score, total, submittedAt: new Date().toISOString(), items }
      return structuredClone(rec.result)
    }
    return request(`/api/attempts/${attemptId}/submit`, {
      method: 'POST',
      body: JSON.stringify({ answers })
    })
  },

  async getAttempt(attemptId) {
    if (USE_MOCK) {
      await delay(120)
      const rec = attempts.get(attemptId)
      return rec?.result ? structuredClone(rec.result) : null
    }
    return request(`/api/attempts/${attemptId}`)
  }
}
