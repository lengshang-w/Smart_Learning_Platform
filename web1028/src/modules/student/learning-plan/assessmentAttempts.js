function matches(row, test) {
  return (test.attemptId && row.attemptId === test.attemptId) ||
    (test.resultId && row.resultId === test.resultId)
}

function pointsForAttempt(course, test) {
  return course.points.flatMap(point => {
    const evidence = point.evidence.filter(item => matches(item, test) && item.maxScore > 0)
    if (!evidence.length) return []

    const score = evidence.reduce((total, item) => total + item.score, 0)
    const maxScore = evidence.reduce((total, item) => total + item.maxScore, 0)
    const ratio = point.aggregation === 'question_mean'
      ? evidence.reduce((total, item) => total + item.score / item.maxScore, 0) / evidence.length
      : score / maxScore
    return [{
      pointId: point.pointId,
      name: point.name,
      percentage: Math.round(ratio * 10000) / 100,
      status: ratio * 100 < course.threshold ? 'failed' : 'passed',
      evidence,
    }]
  }).sort((a, b) => a.percentage - b.percentage)
}

export function assessmentAttempts(courses) {
  return courses.flatMap(course => course.tests.map(test => ({
    course,
    test,
    points: pointsForAttempt(course, test),
  })))
}
