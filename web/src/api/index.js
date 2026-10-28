// 接口层：目前全部走本地 mock（USE_MOCK = true）
// 接后端时把 USE_MOCK 改成 false，并填 VITE_API_BASE。字段契约见 docs/学生端接口契约.md

import { home, course, learningPath, twin } from '../mock/data'
import { resources, weakPointIds } from '../mock/resources'

const USE_MOCK = true
const BASE = import.meta.env.VITE_API_BASE || 'http://127.0.0.1:8000'
const delay = (ms) => new Promise((r) => setTimeout(r, ms))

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

  // AI 入口：解析目标 → 规则排序 → AI 写理由。trace 用于页面上的协作过程展示
  async generatePath(goal) {
    if (USE_MOCK) {
      await delay(1500)
      const p = structuredClone(learningPath)
      p.goal = goal || p.goal
      p.version = 'v4'
      p.createdAt = new Date().toLocaleString('zh-CN', { hour12: false })
      p.trace = [
        { ...p.trace[0], detail: `「${p.goal}」→ 主题 2 个、期限 14 天、深度「能推导」` },
        ...p.trace.slice(1)
      ]
      return p
    }
    return request('/api/learning-plan/generate', { method: 'POST', body: JSON.stringify({ goal }) })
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
        citations: [{ title: '梯度下降 · 学习率的影响', atSec: 186, videoId: 'v-p2-3' }],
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
  }
}
