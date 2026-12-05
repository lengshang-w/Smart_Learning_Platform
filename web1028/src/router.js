import { createRouter, createWebHashHistory } from 'vue-router'
import { pages } from './config/platform'
import { studentViews } from './modules/student'
import { teachingViews } from './modules/teaching'
import { resourceViews } from './modules/resources'
import { assistantViews } from './modules/assistant'
import { refreshSession } from './auth/session'
import { routeDecision } from './auth/policy'
import { installNavigationRecovery } from './navigation'
const moduleViews = { '/admin/accounts': () => import('./modules/admin/AccountsView.vue'), '/admin/tasks': () => import('./modules/admin/ActivityView.vue'), ...studentViews, ...teachingViews, ...resourceViews, ...assistantViews }
const router = createRouter({
  history: createWebHashHistory(),
  scrollBehavior: (to, from, saved) => saved || (
    (to.meta.pagePath === '/teacher/portraits' && to.hash) ||
    (to.path === from.path && to.path.startsWith('/student/')) ? false : { top: 0 }),
  routes: [
    { path: '/', redirect: '/login' },
    { path: '/login', component: () => import('./views/framework/LoginView.vue'), meta: { title: '登录', public: true } },
    {
      path: '/student/course-content',
      component: studentViews['/student/course-content'],
      meta: { title: '我的课程', role: 'student', pagePath: '/student/course-content' },
    },
    { path: '/student/courses/:courseId', component: () => import('./modules/student/views/CourseView.vue'), meta: { title: '课程课件', role: 'student', pagePath: '/student/course-content' } },
    { path: '/student/discover-courses', component: () => import('./modules/student/views/DiscoverCoursesView.vue'), meta: { title: '发现课程', role: 'student', pagePath: '/student/course-content' } },
    { path: '/student/student-twin/evidence', component: () => import('./modules/student/views/StudentEvidenceView.vue'), meta: { title: '学习证据', role: 'student', pagePath: '/student/student-twin' } },
    { path: '/teacher/students/:studentId/evidence', component: () => import('./modules/student/views/StudentEvidenceView.vue'), props: true,
      meta: { title: '学习证据', role: 'teacher', pagePath: '/teacher/students/:studentId/portrait' } },
    { path: '/teacher/portraits/:courseId/chapters/:chapterId', component: teachingViews['/teacher/portraits'],
      meta: { title: '章画像', role: 'teacher', pagePath: '/teacher/portraits' } },
    { path: '/teacher/portraits/:courseId/chapters/:chapterId/sections/:sectionId', component: teachingViews['/teacher/portraits'],
      meta: { title: '小节画像', role: 'teacher', pagePath: '/teacher/portraits' } },
    ...pages.filter(page => page.path !== '/student/course-content').map(page => ({
      path: page.path,
      component: moduleViews[page.path] || (page.home ? () => import('./views/framework/WorkbenchView.vue') : () => import('./views/framework/ModuleView.vue')),
      meta: { title: page.title, role: page.role, pagePath: page.path },
    })),
    { path: '/student/quiz', component: () => import('./modules/student/views/QuizView.vue'), meta: {title:'小节测验',role:'student',pagePath:'/student/course-content'} },
    { path: '/:pathMatch(.*)*', component: () => import('./views/framework/NotFoundView.vue'), meta: { title: '页面未找到' } },
  ],
})
router.beforeEach(async to => {
  const decision = routeDecision(to, await refreshSession())
  if (decision === true && to.path === '/student/course-content' && typeof to.query.courseId === 'string' && to.query.courseId) {
    const { courseId, ...query } = to.query
    return { path: '/student/courses/' + encodeURIComponent(courseId), query, replace: true }
  }
  return decision
})
export const retryNavigation = installNavigationRecovery(router)
export default router
