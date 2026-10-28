import { createRouter, createWebHashHistory } from 'vue-router'

const routes = [
  { path: '/', redirect: '/student/home' },
  { path: '/student/home', name: 'home', component: () => import('./views/HomeView.vue'), meta: { title: '今日学习' } },
  { path: '/student/learning', name: 'path', component: () => import('./views/PathView.vue'), meta: { title: '个性化学习路径' } },
  { path: '/student/course-content', name: 'course', component: () => import('./views/CourseView.vue'), meta: { title: '课程内容' } },
  { path: '/student/resources', name: 'resources', component: () => import('./views/ResourcesView.vue'), meta: { title: '资源中心' } },
  { path: '/student/student-twin', name: 'twin', component: () => import('./views/TwinView.vue'), meta: { title: '学生画像' } },
  { path: '/:pathMatch(.*)*', name: 'placeholder', component: () => import('./views/PlaceholderView.vue') }
]

export default createRouter({
  history: createWebHashHistory(),
  routes
})
