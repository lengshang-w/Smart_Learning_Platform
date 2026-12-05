// B: Teacher/admin business views. Shared login: src/auth + backend/app/core/auth.py.
export const teachingViews = {
  '/teacher/home': () => import('./views/TeacherHomeView.vue'),
  '/teacher/course-categories': () => import('./views/CourseCategoriesView.vue'),
  '/teacher/courses': () => import('./views/CoursesView.vue'),
  '/teacher/sections/:sectionId/quiz': () => import('./views/SectionQuizView.vue'),
  '/teacher/results': () => import('./views/StudentResultsView.vue'),
  '/teacher/portraits': () => import('./views/CourseProfileView.vue'),
  '/teacher/students/:studentId/portrait': () => import('./views/StudentPortraitView.vue'),
}
