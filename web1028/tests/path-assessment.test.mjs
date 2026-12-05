import assert from 'node:assert/strict'
import test from 'node:test'
import { assessmentAttempts } from '../src/modules/student/learning-plan/assessmentAttempts.js'

test('a shared knowledge point uses only the selected attempt evidence', () => {
  const course = {
    threshold: 60,
    tests: [
      { resultId: 'a', attemptId: 'a', score: 6, maxScore: 24 },
      { resultId: 'b', attemptId: 'b', score: 10, maxScore: 10 },
      { resultId: 'c', attemptId: 'c', score: 5, maxScore: 5 },
    ],
    points: [{
      pointId: 'rank', name: '矩阵的秩', percentage: 50, status: 'failed', aggregation: 'question_mean',
      evidence: [
        { attemptId: 'a', questionId: 'a1', score: 0, maxScore: 2 },
        { attemptId: 'a', questionId: 'a2', score: 6, maxScore: 6 },
        { attemptId: 'b', questionId: 'b1', score: 10, maxScore: 10 },
      ],
    }],
  }
  const [a, b, c] = assessmentAttempts([course])
  assert.equal(a.points[0].percentage, 50)
  assert.equal(a.points[0].status, 'failed')
  assert.deepEqual(a.points[0].evidence.map(row => row.questionId), ['a1', 'a2'])
  assert.equal(b.points[0].percentage, 100)
  assert.equal(b.points[0].status, 'passed')
  assert.deepEqual(c.points, [])
})

test('historical reports keep weighted point scoring and match by result ID', () => {
  const [item] = assessmentAttempts([{
    threshold: 60,
    tests: [{ resultId: 'legacy', source: 'demo' }],
    points: [{
      pointId: 'rank', name: '矩阵的秩', aggregation: 'legacy_total',
      evidence: [
        { resultId: 'legacy', score: 0, maxScore: 2 },
        { resultId: 'legacy', score: 8, maxScore: 8 },
        { resultId: 'other', score: 0, maxScore: 8 },
      ],
    }],
  }])
  assert.equal(item.points[0].percentage, 80)
  assert.equal(item.points[0].status, 'passed')
  assert.equal(item.points[0].evidence.length, 2)
})
