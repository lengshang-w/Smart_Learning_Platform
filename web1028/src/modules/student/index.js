// A: Active student pages; learning is a dedicated framework with real progress context.
export const studentViews = {
  '/student/home': () => import('./views/HomeView.vue'),
  '/student/student-twin': () => import('./views/PortraitView.vue'),
  '/student/learning': () => import('./views/LearningPathView.vue'),
  '/student/player': () => import('./views/PlayerView.vue'),
}
