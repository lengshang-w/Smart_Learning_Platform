<script setup>
import { computed, ref, watch } from 'vue'
import { useRoute, useRouter } from 'vue-router'
import { sessionUser, logout } from './auth/session'
import { roles, rolePages } from './config/platform'
import AppIcon from './components/AppIcon.vue'
import { navigationFailure } from './navigation'
import { retryNavigation } from './router'
const route = useRoute()
const router = useRouter()
const loggingOut = ref(false)
const logoutError = ref('')
async function signOut() {
  if (loggingOut.value) return
  loggingOut.value = true
  logoutError.value = ''
  try { await logout(); await router.replace('/login') }
  catch (error) { logoutError.value = error.message }
  finally { loggingOut.value = false }
}
function focusContent() {
  const target = document.getElementById('main-content')
  target?.focus()
  target?.scrollIntoView({ block: 'start' })
}
const role = computed(() => roles.find(item => item.id === sessionUser.value?.role) || roles[0])
const quizPage = computed(() => route.meta.pagePath === '/teacher/sections/:sectionId/quiz')
const courseReturn = computed(() => ({ path: '/teacher/courses', query: {
  courseId: route.query.courseId, sectionId: quizPage.value ? route.params.sectionId : undefined,
} }))
const activeModule = computed(() => {
  if (quizPage.value) return '/teacher/courses'
  if (route.meta.pagePath === '/teacher/students/:studentId/portrait') return '/teacher/results'
  return route.meta.pagePath || route.path
})
const navigation = computed(() => rolePages(role.value.id))
const viewKey = computed(() => route.meta.pagePath === '/teacher/portraits' ? route.meta.pagePath : route.path)
watch(() => route.fullPath, () => {
  document.title = `${route.meta.title || '智学'} · 智学平台`
}, { immediate: true })
</script>
<template>
 <p v-if="navigationFailure && (route.meta.public || !sessionUser)" class="session-notice error" role="alert">{{ navigationFailure.message }} <button class="secondary-button" @click="retryNavigation">刷新页面</button></p>
 <router-view v-if="route.meta.public" />
 <div v-else-if="sessionUser" class="platform-shell">
  <button class="skip-link" @click="focusContent">跳到主要内容</button>
  <div class="workspace" :class="{ 'student-workspace': role.id === 'student', 'teacher-controls': role.id === 'teacher' }">
   <header class="topbar"><div class="breadcrumb"><span>{{ role.label }}</span><AppIcon name="chevron" :size="13" /><template v-if="quizPage"><router-link :to="courseReturn">课程组织</router-link><AppIcon name="chevron" :size="13" /></template><strong>{{ route.meta.title }}</strong></div><div class="header-right"><span class="signed-in-user">{{ sessionUser.name }}<small>{{ role.label }}</small></span><span class="avatar" aria-hidden="true">{{ role.short }}</span><button class="logout-button" :class="{ 'secondary-button': role.id === 'student' }" :disabled="loggingOut" @click="signOut">{{ loggingOut ? '正在退出…' : '退出登录' }}</button></div></header>
   <nav class="workspace-nav" aria-label="模块导航">
    <router-link v-for="item in navigation" :key="item.path" :to="item.path"
      :class="{ current: item.path === activeModule }"
      :aria-current="item.path === activeModule ? 'page' : undefined">{{ item.title }}</router-link>
   </nav>
   <p v-if="navigationFailure" class="session-notice error" role="alert">{{ navigationFailure.message }} <button class="secondary-button" @click="retryNavigation">刷新页面</button></p>
   <p v-if="logoutError" class="session-notice error" role="alert">退出失败：{{ logoutError }} 当前登录状态仍保留。</p>
   <p v-if="route.query.access === 'denied'" class="session-notice" role="status">当前账号无权访问其他身份的工作区，已返回{{ role.label }}。</p>
   <main id="main-content" tabindex="-1"><router-view :key="viewKey" /></main>
  </div>
 </div>
 <div v-else class="session-loading" role="status">正在检查登录状态…</div>
</template>
