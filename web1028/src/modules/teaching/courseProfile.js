const root = '/teacher/portraits'

export function profileLocation(courseId, chapterId, sectionId, returnRowId) {
  let path = root
  if (chapterId) path += `/${encodeURIComponent(courseId)}/chapters/${encodeURIComponent(chapterId)}`
  if (sectionId) path += `/sections/${encodeURIComponent(sectionId)}`
  return {
    path,
    query: !chapterId && courseId ? { courseId } : {},
    ...(returnRowId ? { hash: `#${profileRowId(returnRowId)}` } : {}),
  }
}

export const profileRowId = id => `profile-row-${id}`

export function profileScope(profile, chapterId, sectionId) {
  const chapter = profile?.chapters.find(item => item.chapterId === chapterId)
  const sections = chapter ? profile.sections.filter(item => item.chapterId === chapterId) : []
  const section = sections.find(item => item.sectionId === sectionId)
  return { chapter, sections, section, current: sectionId ? section : chapterId ? chapter : profile }
}

export const percent = value => `${(value * 100).toFixed(1)}%`
export const minutes = value => `${(value / 60000).toFixed(1)} 分钟`
export const dateTime = value => value ? new Date(value).toLocaleString('zh-CN', { hour12: false }) : '—'
export const metricValue = (metric, format = percent, unavailable = '暂不可计算') =>
  metric?.ready ? format(metric.value) : unavailable

export const quizTitle = quiz => quiz?.publishedQuiz?.title || quiz?.students?.[0]?.title || ''

export function sectionSubmission(quiz) {
  if (!quizTitle(quiz)) return '暂无测验'
  return quiz.expectedStudents ? `${quiz.submittedStudents} / ${quiz.expectedStudents}` : '暂无应提交学生'
}

export function sectionStudentRows(section, quiz) {
  const attempts = new Map((quiz?.students || []).map(attempt => [attempt.studentId, attempt]))
  return (section?.students || []).map(student => ({ ...student, attempt: attempts.get(student.studentId) }))
}
