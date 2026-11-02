// B: Teacher/admin business views. Shared login: src/auth + backend/app/core/auth.py.
export const teachingViews = {
  '/teacher/courses': () => import('./views/CoursesView.vue'),
  '/teacher/results': () => import('./views/StudentResultsView.vue'),
  '/teacher/portraits': () => import('./views/CourseProfileView.vue'),
  '/teacher/students/:studentId/portrait': () => import('./views/StudentPortraitView.vue'),
}
