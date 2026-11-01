// B: Teacher/admin business views. Shared login: src/auth + backend/app/core/auth.py.
export const teachingViews = {
  '/teacher/results': () => import('./views/StudentResultsView.vue'),
  '/teacher/students/:studentId/portrait': () => import('./views/StudentPortraitView.vue'),
}
