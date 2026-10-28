// 路径 mock（1027d 版）：顺序来自教师预设小节，状态由「视频完成度 + 最新已提交测验」判定
// 字段与 docs/学生端接口契约.md §3 一致

const QUIZ = (score, total, at) => ({ score, total, submittedAt: at })

export const learningPath = {
  version: 'v5',
  updatedAt: '2026-10-27 18:30',
  stale: true,
  staleReason: '10-27 18:30 的「2.2 最小二乘」小节测验已提交，可重新规划',
  basis: '依据：教师预设小节顺序 + 最新一次已提交测验 + 视频完成度',
  threshold: 0.6,
  stats: { done: 3, review: 2, pending: 1, learn: 2, blocked: 1 },
  nodes: [
    {
      id: 'n1', order: 1, kind: 'done', sectionId: 'sec_1_1',
      title: '什么是机器学习', status: '已达标',
      videoDone: true, quiz: QUIZ(5, 5, '2026-10-12T20:10:00+08:00'),
      reason: '测验 5/5，已达标，不再安排任务。', source: 'rule',
      actions: []
    },
    {
      id: 'n2', order: 2, kind: 'done', sectionId: 'sec_1_2',
      title: '监督学习与无监督学习', status: '已达标',
      videoDone: true, quiz: QUIZ(4, 5, '2026-10-14T19:40:00+08:00'),
      reason: '测验 4/5，高于阈值 60%。', source: 'agent',
      actions: []
    },
    {
      id: 'n3', order: 3, kind: 'done', sectionId: 'sec_2_1',
      title: '线性回归', status: '已达标',
      videoDone: true, quiz: QUIZ(4, 5, '2026-10-18T21:05:00+08:00'),
      reason: '测验 4/5，视频已完成。', source: 'rule',
      actions: []
    },
    {
      id: 'n4', order: 4, kind: 'review', sectionId: 'sec_2_2',
      title: '最小二乘', status: '需复习',
      videoDone: true, quiz: QUIZ(2, 5, '2026-10-27T18:30:00+08:00'),
      reason: '最近一次测验 2/5（40%），低于阈值 60%，先看片段再重做。', source: 'agent',
      actions: [
        { type: 'video', label: '复习视频 00:00–08:05', videoId: 'v_p2_2', startMs: 0, endMs: 485000 },
        { type: 'quiz', label: '重做本节测验', quizId: 'quiz_p2_2' }
      ]
    },
    {
      id: 'n5', order: 5, kind: 'pending', sectionId: 'sec_2_3',
      title: '梯度下降', status: '待评估',
      videoDone: true, quiz: null,
      reason: '视频已看完，还没有测验记录——待评估，不算薄弱。', source: 'agent',
      actions: [{ type: 'quiz', label: '做本节测验', quizId: 'quiz_p2_3' }]
    },
    {
      id: 'n6', order: 6, kind: 'learn', sectionId: 'sec_2_4',
      title: '正则化', status: '待学习',
      videoDone: false, quiz: null,
      reason: '还没开始，按顺序学习即可。', source: 'rule',
      actions: [{ type: 'course', label: '学习本节', sectionId: 'sec_2_4' }]
    },
    {
      id: 'n7', order: 7, kind: 'learn', sectionId: 'sec_3_1',
      title: '逻辑回归', status: '待学习',
      videoDone: false, quiz: null,
      reason: '前置章节未完成，排在后面。', source: 'rule',
      actions: [{ type: 'course', label: '学习本节', sectionId: 'sec_3_1' }]
    },
    {
      id: 'n8', order: 8, kind: 'blocked', sectionId: 'sec_3_2',
      title: '混淆矩阵与精确率召回率', status: '不可用',
      blockedReason: 'NO_RESOURCE',
      videoDone: false, quiz: null,
      reason: '本节暂无可用资源，暂不可执行。', source: 'code',
      actions: []
    },
    {
      id: 'n9', order: 9, kind: 'review', sectionId: 'sec_4_2',
      title: '反向传播', status: '需复习',
      videoDone: true, quiz: QUIZ(1, 3, '2026-10-25T22:15:00+08:00'),
      reason: '测验 1/3（33%），低于阈值；先补计算图再看推导。', source: 'agent',
      actions: [
        { type: 'video', label: '复习视频 04:00–15:00', videoId: 'v_p4_2', startMs: 240000, endMs: 900000 },
        { type: 'quiz', label: '重做本节测验', quizId: 'quiz_p4_2' }
      ]
    }
  ],
  trace: [
    { key: 'order', label: '读取小节顺序', detail: '取教师预设的 9 个小节', source: 'code', ms: 60 },
    { key: 'score', label: '读取最新测验成绩', detail: '同一测验多次作答，只取最新一次已提交', source: 'code', ms: 90 },
    { key: 'judge', label: '判定状态', detail: '已达标 3 / 需复习 2 / 待评估 1 / 待学习 2 / 不可用 1', source: 'code', ms: 40 },
    { key: 'reason', label: '生成节点理由', detail: '理由均引用了分数与阈值，未出现与判定矛盾的说法', source: 'agent', ms: 820 }
  ]
}

export const pathVersions = [
  { version: 'v5', label: 'v5 · 2026-10-27 18:30', current: true },
  { version: 'v4', label: 'v4 · 2026-10-25 22:20', current: false },
  { version: 'v3', label: 'v3 · 2026-10-21 19:05', current: false }
]
