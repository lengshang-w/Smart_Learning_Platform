// 演示数据：全部为本地 mock，字段与 docs/学生端接口契约.md 一致
// 真实接口接入时，只需替换 src/api/index.js

export const student = {
  id: '2023110234',
  name: '林知遥',
  className: '计算机 2301',
  major: '计算机科学与技术',
  avatarText: '林'
}

export const course = {
  id: 'cs-ml-01',
  name: '机器学习基础',
  teacher: '王老师',
  totalPoints: 12,
  sections: [
    {
      id: 's1',
      title: '第 1 章 · 机器学习概述',
      points: [
        { id: 'p1-1', title: '什么是机器学习', status: 'done', mastery: 0.82, evidence: 6, quiz: true },
        { id: 'p1-2', title: '监督学习与无监督学习', status: 'done', mastery: 0.74, evidence: 5, quiz: true },
        { id: 'p1-3', title: '模型评估初识', status: 'done', mastery: 0.63, evidence: 4, quiz: true }
      ]
    },
    {
      id: 's2',
      title: '第 2 章 · 线性模型',
      points: [
        { id: 'p2-1', title: '线性回归', status: 'done', mastery: 0.68, evidence: 5, quiz: true },
        { id: 'p2-2', title: '最小二乘', status: 'learning', mastery: 0.55, evidence: 3, quiz: true },
        { id: 'p2-3', title: '梯度下降', status: 'learning', mastery: 0.41, evidence: 3, quiz: true },
        { id: 'p2-4', title: '正则化', status: 'todo', mastery: 0, evidence: 0, quiz: false }
      ]
    },
    {
      id: 's3',
      title: '第 3 章 · 分类与模型评估',
      points: [
        { id: 'p3-1', title: '逻辑回归', status: 'todo', mastery: 0, evidence: 0, quiz: false },
        { id: 'p3-2', title: '混淆矩阵与精确率召回率', status: 'todo', mastery: 0, evidence: 0, quiz: false },
        { id: 'p3-3', title: 'ROC 与 AUC', status: 'todo', mastery: 0, evidence: 0, quiz: false }
      ]
    },
    {
      id: 's4',
      title: '第 4 章 · 神经网络入门',
      points: [
        { id: 'p4-1', title: '感知机', status: 'todo', mastery: 0, evidence: 0, quiz: false },
        { id: 'p4-2', title: '反向传播', status: 'todo', mastery: 0.28, evidence: 1, quiz: false },
        { id: 'p4-3', title: '过拟合与正则化', status: 'todo', mastery: 0, evidence: 0, quiz: false }
      ]
    }
  ]
}

// 视频知识点打点（来自成员 1 的视频理解结果）
export const videoTimeline = [
  { pointId: 'p2-3', title: '梯度下降的直觉', startSec: 0, endSec: 186 },
  { pointId: 'p2-3', title: '学习率的影响', startSec: 186, endSec: 372 },
  { pointId: 'p2-3', title: '批量 / 随机 / 小批量', startSec: 372, endSec: 561 },
  { pointId: 'p2-3', title: '收敛性判断', startSec: 561, endSec: 742 }
]

export const home = {
  stats: { completion: 0.62, mastery: 0.71, hours: 12.5, deltaMastery: -0.02 },
  position: {
    chapter: '第 2 章',
    section: '线性模型',
    point: '梯度下降',
    pointId: 'p2-3',
    sec: 412,
    at: '昨天 21:40'
  },
  tasks: [
    { id: 't1', type: 'path', title: '继续学习：梯度下降 · 学习率的影响', meta: '个性化路径 · 第 1 个节点', minutes: 22, done: false },
    { id: 't2', type: 'quiz', title: '2.3 梯度下降 · 小节测验（5 题）', meta: '提交后统一判分 · 约 8 分钟', minutes: 8, done: false },
    { id: 't4', type: 'path', title: '回看：最小二乘的几何解释', meta: '已完成 · 掌握度 0.55', minutes: 15, done: true }
  ],
  profileSummary: {
    risk: 'medium',
    summary: '你在「模型评估」上表现稳定，但「梯度下降」掌握度 0.41，且连续两天没有新增证据，建议本周优先补齐。',
    source: 'agent',
    strengths: [{ name: '什么是机器学习', mastery: 0.82 }, { name: '监督与无监督', mastery: 0.74 }],
    weaknesses: [{ name: '梯度下降', mastery: 0.41 }, { name: '反向传播', mastery: 0.28 }],
    trend: [0.58, 0.6, 0.59, 0.63, 0.66, 0.68, 0.69, 0.71]
  },
  notices: [
    { id: 'n1', title: '第 3 章课程视频已上传', time: '2 小时前' },
    { id: 'n3', title: '2.4 正则化 · 小节测验已发布', time: '昨天' }
  ]
}

export const twin = {
  updatedAt: '2026-10-26 00:10',
  radar: [
    { key: 'knowledge', label: '知识掌握', value: 68, evidence: '12 条测验证据', ready: true },
    { key: 'quiz', label: '测验表现', value: 61, evidence: '2 次小节测验（平均 78%）', ready: true },
    { key: 'engagement', label: '学习投入', value: 78, evidence: '近 30 天 12.5 小时', ready: true },
    { key: 'stability', label: '学习稳定', value: 54, evidence: '掌握度日波动 ±0.09', ready: true },
    { key: 'inquiry', label: '探究深度', value: 0, evidence: '证据不足：仅 1 次主动提问', ready: false }
  ],
  trend: [
    { date: '09-27', mastery: 0.42 }, { date: '09-30', mastery: 0.45 }, { date: '10-03', mastery: 0.44 },
    { date: '10-06', mastery: 0.49 }, { date: '10-09', mastery: 0.52 }, { date: '10-12', mastery: 0.55 },
    { date: '10-15', mastery: 0.57 }, { date: '10-18', mastery: 0.56 }, { date: '10-21', mastery: 0.6 },
    { date: '10-24', mastery: 0.63 }, { date: '10-26', mastery: 0.61, anomaly: true }
  ],
  strengths: [
    { point: '什么是机器学习', mastery: 0.82, evidence: 6 },
    { point: '监督与无监督学习', mastery: 0.74, evidence: 5 },
    { point: '线性回归', mastery: 0.68, evidence: 5 }
  ],
  weaknesses: [
    { point: '反向传播', mastery: 0.28, evidence: 1, note: '证据不足，暂列"待评估"，不作为结论' },
    { point: '梯度下降', mastery: 0.41, evidence: 3 },
    { point: '最小二乘', mastery: 0.55, evidence: 3 }
  ],
  risk: {
    level: 'medium',
    reasons: [
      { rule: 'mastery_drop', text: '掌握度 10-24 到 10-26 下滑 0.02（阈值 0.01）', ref: 'trend_1026' },
      { rule: 'idle_days', text: '距最近一次学习证据 2 天（阈值 3 天，未触发）', ref: null, triggered: false }
    ],
    suggestion: '优先补「梯度下降」：复习 3 分钟视频片段 + 重做 5 题小节测验，预计掌握度可回到 0.6 以上。'
  },
  diagnosis: {
    source: 'agent',
    text: '你的知识掌握（68）与投入（78）都不错，短板在稳定性和深度：10-24 到 10-26 有一次 0.02 的下滑，集中在「梯度下降」；探究深度只有 1 次主动提问，暂不足以评价。建议先补齐梯度下降的推导，再尝试用自己的话复述一遍。',
    keyPoints: ['梯度下降 0.41', '稳定性 54', '探究深度证据不足'],
    fallbackText: '你在「梯度下降」上掌握度 0.41，建议先补齐该知识点；「探究深度」证据不足，暂不下结论。'
  },
  evidences: [
    { id: 'e1', type: 'quiz', title: '2.3 梯度下降 · 小节测验', point: '梯度下降', detail: '5 题对 3 题，耗时 6 分 12 秒', at: '2026-10-24 20:12' },
    { id: 'e2', type: 'resource', title: '视频《梯度下降的直觉》', point: '梯度下降', detail: '播放至 03:12–04:40，未标记完成', at: '2026-10-25 21:40' },
    { id: 'e3', type: 'quiz', title: '2.2 最小二乘 · 小节测验', point: '最小二乘', detail: '5 题对 2 题，耗时 7 分 03 秒', at: '2026-10-27 18:30' },
    { id: 'e4', type: 'quiz', title: '1.3 模型评估初识 · 小节测验', point: '模型评估初识', detail: '4 题对 3 题', at: '2026-10-18 19:30' }
  ]
}
