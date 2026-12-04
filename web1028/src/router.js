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
  scrollBehavior: () => ({ top: 0 }),
  routes: [
    { path: '/', redirect: '/login' },
    { path: '/login', component: () => import('./views/framework/LoginView.vue'), meta: { title: '登录', public: true } },
    ...pages.map(page => ({
      path: page.path,
      component: moduleViews[page.path] || (page.home ? () => import('./views/framework/WorkbenchView.vue') : () => import('./views/framework/ModuleView.vue')),
      meta: { title: page.title, role: page.role, pagePath: page.path },
    })),
    { path: '/student/quiz', component: () => import('./modules/student/views/QuizView.vue'), meta: {title:'小节测验',role:'student',pagePath:'/student/course-content'} },
    { path: '/:pathMatch(.*)*', component: () => import('./views/framework/NotFoundView.vue'), meta: { title: '页面未找到' } },
  ],
})
router.beforeEach(async to => routeDecision(to, await refreshSession()))
export const retryNavigation = installNavigationRecovery(router)
export default router
