import { learningRequest } from '../learning/api.js'

export const getLearningPath = () => learningRequest('/api/student/learning-path')
export const refreshLearningPath = () => learningRequest('/api/student/learning-path/refresh', {})
export const checkLearningTask = (taskKey, checked, revision) => learningRequest('/api/student/learning-path/tasks', { taskKey, checked, revision })
export const setWeeklyLearningGoal = (weekKey, courseId, selected) =>
  learningRequest('/api/student/learning-path/weekly-goals', { weekKey, courseId, selected }, { method: 'PUT' })
export const startPathQuiz = (quizId, requestKey) =>
  learningRequest(`/api/student/quizzes/${encodeURIComponent(quizId)}/attempts`, { requestKey })

// Current framework reads real learning context only. Never calls the old mock API.
export async function loadPathContext(options = {}) {
  try { return await learningRequest('/api/student/home', undefined, options) }
  catch (error) {
    if (!error.status) throw new Error('暂时无法读取学习记录，请稍后重试。')
    throw error
  }
}

// Reserved v0.2 contract adapters. The view must not call these until the
// backend implements course bindings, versioning, staleness and idempotency.
export function fetchCurrentPlan(courseId, options = {}) {
  if (typeof courseId !== 'string' || !courseId.trim()) throw new Error('请先选择课程。')
  return learningRequest(`/api/learning-plan/current?courseId=${encodeURIComponent(courseId)}`, undefined, options)
}

export function requestReplan(courseId, options = {}) {
  if (typeof courseId !== 'string' || !courseId.trim()) throw new Error('请先选择课程。')
  return learningRequest('/api/learning-plan/replan', { courseId }, options)
}

export const setStageGoal = (id, data) => learningRequest('/api/student/learning-path/stage-goals/' + encodeURIComponent(id), data, { method: 'PUT' })

export const previewStageGoal = (id, data) => learningRequest(`/api/student/learning-path/stage-goals/${encodeURIComponent(id)}/preview`, data)
