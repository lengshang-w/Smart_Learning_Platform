import { playbackLocation } from '../playback/api.js'

export function courseLocation(courseId, sectionId) {
  return courseId
    ? { path: '/student/courses/' + encodeURIComponent(courseId), query: sectionId ? { sectionId } : {} }
    : { path: '/student/course-content' }
}

export function fromStudentPage(location, from) {
  return { ...location, query: { ...location.query, from } }
}

export function studentReturn(from, fallback) {
  if (typeof from !== 'string') return fallback
  const path = from.split(/[?#]/, 1)[0]
  if (/^\/student\/(?:home|course-content|courses\/[^/\\]+|learning|resources|student-twin|assistant)$/.test(path)) return from
  return fallback
}

export function taskLocation(item, from) {
  const location = item.videoId
    ? playbackLocation({ ...item, source: 'course' })
    : courseLocation(item.courseId, item.sectionId)
  return fromStudentPage(location, from)
}
