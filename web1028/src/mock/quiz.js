// 小节测验 mock：题目与答案存放在"服务端"这一侧，取题时只下发不含答案的版本
// 对应 docs/学生端接口契约.md §7.1–7.3

export const quizBank = {
  quizId: 'quiz_p2_3',
  sectionId: 'sec_2_3',
  title: '2.3 梯度下降 · 小节测验',
  allowRetry: true,
  questions: [
    {
      questionId: 'q1',
      questionType: 'single_choice',
      points: 2,
      stem: '学习率设置过大时，最可能出现什么现象？',
      options: [
        { optionId: 'A', text: '收敛变慢，损失下降平缓' },
        { optionId: 'B', text: '损失震荡甚至发散，出现 NaN' },
        { optionId: 'C', text: '完全不受影响' }
      ],
      correctOptionIds: ['B'],
      explanation: '学习率过大时参数更新会跨过最低点，损失震荡甚至发散。',
      knowledgePointIds: ['p2-3']
    },
    {
      questionId: 'q2',
      questionType: 'true_false',
      points: 2,
      stem: '小批量梯度下降每次更新的计算量比批量梯度下降小。',
      options: [
        { optionId: 'true', text: '正确' },
        { optionId: 'false', text: '错误' }
      ],
      correctOptionIds: ['true'],
      explanation: '每次只用一小批样本算梯度，单次更新计算量更小。',
      knowledgePointIds: ['p2-3']
    },
    {
      questionId: 'q3',
      questionType: 'multiple_choice',
      points: 3,
      stem: '下面哪些做法有助于判断梯度下降是否收敛？（多选）',
      options: [
        { optionId: 'A', text: '观察参数更新幅度是否变小' },
        { optionId: 'B', text: '只看训练轮数是否到 100 轮' },
        { optionId: 'C', text: '观察损失是否趋于平稳' },
        { optionId: 'D', text: '看准确率是否达到 100%' }
      ],
      correctOptionIds: ['A', 'C'],
      explanation: '收敛判断看更新幅度或损失变化；轮数与 100% 准确率都不是判据。',
      knowledgePointIds: ['p2-3']
    }
  ]
}

export const quizStubs = {
  requiredItems: [
    { sectionId: 'sec_1_1', itemType: 'video', itemId: 'v_p1_1' },
    { sectionId: 'sec_2_3', itemType: 'video', itemId: 'v_p2_3' },
    { sectionId: 'sec_2_3', itemType: 'quiz', itemId: 'quiz_p2_3' }
  ]
}
