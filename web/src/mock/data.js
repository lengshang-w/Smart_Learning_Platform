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
    { id: 't2', type: 'quiz', title: '第 2 章即时测验（3 题）', meta: '预计 6 分钟 · 错题优先', minutes: 6, done: false },
    { id: 't3', type: 'homework', title: '作业 2：线性回归实现', meta: '截止 10-28 23:59 · 还剩 2 天', minutes: 40, done: false },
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
  alerts: [
    {
      level: 'medium',
      text: '「梯度下降」掌握度 0.41，低于课程均值的 0.66，且已有 2 天没有新的学习证据。',
      rule: 'mastery_below_class_avg',
      refs: [
        { label: '第 2 章小测（3/5）', at: '10-24 20:12' },
        { label: '视频停留 03:12–04:40', at: '10-25 21:40' }
      ]
    }
  ],
  notices: [
    { id: 'n1', title: '第 3 章课程视频已上传', time: '2 小时前' },
    { id: 'n2', title: '作业 2 将于 10-28 截止', time: '昨天' }
  ]
}

export const learningPath = {
  version: 'v3',
  goal: '两周内补上梯度下降和反向传播，能自己推导一遍',
  createdAt: '2026-10-26 00:12',
  basis: '依据：第 2 章小测、作业 1 得分、画像薄弱点；2 个前置知识点未掌握',
  totalMinutes: 260,
  nodes: [
    {
      id: 'n1', order: 1, pointId: 'p2-3', title: '梯度下降', mastery: 0.41, minutes: 45,
      reason: '掌握度 0.41，是当前路径里最薄弱的一环，且是反向传播的前置。',
      source: 'agent',
      resources: [
        { id: 'r1', title: '梯度下降直观理解', type: 'video', duration: '12:22', score: 0.94, reason: '与你薄弱的「学习率与收敛」直接对应，3 分钟处有学习率对比实验。' },
        { id: 'r2', title: '动手实现一个一维梯度下降', type: 'doc', duration: '20 min', score: 0.88, reason: '代码示例覆盖了你作业 1 里出错的学习率设置。' }
      ]
    },
    {
      id: 'n2', order: 2, pointId: 'p2-2', title: '最小二乘', mastery: 0.55, minutes: 30,
      reason: '梯度下降的目标函数来自最小二乘，先补齐它再看优化过程更顺。',
      source: 'agent', resources: [{ id: 'r3', title: '最小二乘的几何解释', type: 'video', duration: '08:05', score: 0.9, reason: '用投影解释为什么残差平方和最小。' }]
    },
    {
      id: 'n3', order: 3, pointId: 'p4-2', title: '反向传播', mastery: 0.28, minutes: 50,
      reason: '你的目标里点名了它；掌握度 0.28 且只有 1 条证据，属于「证据不足 + 待提升」。',
      source: 'agent', resources: [{ id: 'r4', title: '计算图与链式法则', type: 'doc', duration: '25 min', score: 0.86, reason: '先补链式法则，再看反向传播推导。' }]
    },
    {
      id: 'n4', order: 4, pointId: 'p4-1', title: '感知机', mastery: 0, minutes: 25,
      reason: '反向传播的前置：没有感知机的输出定义，推导会断层。',
      source: 'rule', resources: []
    },
    {
      id: 'n5', order: 5, pointId: 'p2-4', title: '正则化', mastery: 0, minutes: 40,
      reason: '目标要求「能推导」，正则项是推导里最容易漏的一项。',
      source: 'rule', resources: [{ id: 'r5', title: 'L1 / L2 正则的直观区别', type: 'video', duration: '09:40', score: 0.81, reason: '用等高线图解释稀疏性。' }]
    },
    {
      id: 'n6', order: 6, pointId: 'p3-1', title: '逻辑回归', mastery: 0, minutes: 70,
      reason: '超出两周预算，建议放到下一阶段；保留在路径里是为了不丢依赖关系。',
      source: 'rule', deferred: true, resources: []
    }
  ],
  trace: [
    { key: 'intent', label: '解析学习目标', detail: '「两周内补上梯度下降和反向传播」→ 主题 2 个、期限 14 天、深度「能推导」', source: 'agent', ms: 900 },
    { key: 'graph', label: '检查知识点依赖', detail: '取目标知识点及其前置闭包，共 6 个节点，无环', source: 'code', ms: 300 },
    { key: 'rank', label: '按掌握度与拓扑排序', detail: '同层内薄弱优先：梯度下降 0.41 → 最小二乘 0.55', source: 'code', ms: 120 },
    { key: 'budget', label: '时间预算裁剪', detail: '260 分钟 ≤ 14 天 × 30 分钟，逻辑回归延后', source: 'code', ms: 90 },
    { key: 'reason', label: '生成每个节点的理由', detail: '6 条理由，均引用了掌握度或依赖关系', source: 'agent', ms: 1400 }
  ]
}

export const twin = {
  updatedAt: '2026-10-26 00:10',
  radar: [
    { key: 'knowledge', label: '知识掌握', value: 68, evidence: '12 条测验证据', ready: true },
    { key: 'practice', label: '实践应用', value: 61, evidence: '2 次作业（1 次已评分）', ready: true },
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
    suggestion: '优先补「梯度下降」：45 分钟视频 + 5 道即时测验，预计掌握度可回到 0.6 以上。'
  },
  diagnosis: {
    source: 'agent',
    text: '你的知识掌握（68）与投入（78）都不错，短板在稳定性和深度：10-24 到 10-26 有一次 0.02 的下滑，集中在「梯度下降」；探究深度只有 1 次主动提问，暂不足以评价。建议先补齐梯度下降的推导，再尝试用自己的话复述一遍。',
    keyPoints: ['梯度下降 0.41', '稳定性 54', '探究深度证据不足'],
    fallbackText: '你在「梯度下降」上掌握度 0.41，建议先补齐该知识点；「探究深度」证据不足，暂不下结论。'
  },
  evidences: [
    { id: 'e1', type: 'quiz', title: '第 2 章即时测验', point: '梯度下降', detail: '5 题对 3 题，耗时 6 分 12 秒', at: '2026-10-24 20:12' },
    { id: 'e2', type: 'resource', title: '视频《梯度下降的直觉》', point: '梯度下降', detail: '播放至 03:12–04:40，未标记完成', at: '2026-10-25 21:40' },
    { id: 'e3', type: 'homework', title: '作业 1：线性回归实现', point: '线性回归', detail: '教师终审 82 分，学习率设置失分', at: '2026-10-20 23:05' },
    { id: 'e4', type: 'quiz', title: '第 1 章小测', point: '模型评估初识', detail: '4 题对 3 题', at: '2026-10-18 19:30' }
  ]
}
