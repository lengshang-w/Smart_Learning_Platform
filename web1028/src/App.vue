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
const menuOpen = ref(false)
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
const navigation = computed(() => rolePages(role.value.id))
watch(() => route.fullPath, () => {
  menuOpen.value = false
  document.title = `${route.meta.title || '智学'} · 智学平台`
}, { immediate: true })
</script>
<template>
 <p v-if="navigationFailure && (route.meta.public || !sessionUser)" class="session-notice error" role="alert">{{ navigationFailure.message }} <button class="secondary-button" @click="retryNavigation">刷新页面</button></p>
 <router-view v-if="route.meta.public" />
 <div v-else-if="sessionUser" class="platform-shell" @keydown.esc="menuOpen = false">
  <button class="skip-link" @click="focusContent">跳到主要内容</button>
  <button v-if="menuOpen" class="sidebar-scrim" aria-label="关闭导航" @click="menuOpen = false"></button>
  <aside id="app-sidebar" class="sidebar" :class="{ 'is-open': menuOpen }" aria-label="模块导航">
   <router-link :to="role.home" class="brand"><span class="brand-mark">智</span><span><strong>智学<span class="brand-dot">.</span></strong><small>智能学习平台</small></span></router-link>
   <div class="workspace-label"><span class="workspace-dot"></span>{{ role.label }}工作区<span class="workspace-version">W03</span></div>
   <nav class="side-navigation"><section v-for="section in role.sections" :key="section" class="nav-section"><h2>{{ section }}</h2><router-link v-for="item in navigation.filter(item => item.group === section)" :key="item.path" :to="item.path" class="nav-item" :class="{ active: (route.path === item.path || (quizPage && item.path === '/teacher/courses')), deferred: item.deferred }" :aria-current="(route.path === item.path || (quizPage && item.path === '/teacher/courses')) ? 'page' : undefined"><AppIcon :name="item.icon" :size="19" /><span>{{ item.title }}</span><small v-if="item.deferred">预留</small><span v-else-if="(route.path === item.path || (quizPage && item.path === '/teacher/courses'))" class="active-dot"></span></router-link></section></nav>
   <div class="sidebar-note"><span class="note-icon"><AppIcon name="layers" :size="18" /></span><div><strong>一起搭建学习的下一步</strong><p>第 3 周 · 框架预览</p></div></div>
   <div class="side-footer"><span>ZHIXUE PLATFORM</span><span>v0.2</span></div>
  </aside>
  <div class="workspace">
   <header class="topbar"><div class="breadcrumb"><button class="menu-toggle icon-button" :aria-expanded="menuOpen" aria-controls="app-sidebar" aria-label="切换导航" @click="menuOpen = !menuOpen"><AppIcon name="menu" /></button><span>{{ role.label }}</span><AppIcon name="chevron" :size="13" /><template v-if="quizPage"><router-link :to="courseReturn">课程组织</router-link><AppIcon name="chevron" :size="13" /></template><strong>{{ route.meta.title }}</strong></div><div class="header-right"><span class="signed-in-user">{{ sessionUser.name }}<small>{{ role.label }}</small></span><span class="avatar" aria-hidden="true">{{ role.short }}</span><button class="logout-button" :disabled="loggingOut" @click="signOut">{{ loggingOut ? '正在退出…' : '退出登录' }}</button></div></header>
   <p v-if="navigationFailure" class="session-notice error" role="alert">{{ navigationFailure.message }} <button class="secondary-button" @click="retryNavigation">刷新页面</button></p>
   <p v-if="logoutError" class="session-notice error" role="alert">退出失败：{{ logoutError }} 当前登录状态仍保留。</p>
   <p v-if="route.query.access === 'denied'" class="session-notice" role="status">当前账号无权访问其他身份的工作区，已返回{{ role.label }}。</p>
   <main id="main-content" tabindex="-1"><router-view :key="route.path" /></main>
   <footer class="workspace-footer"><span>智学 · 多模块协同学习平台</span><span>框架预览 · 业务功能待接入</span></footer>
  </div>
 </div>
 <div v-else class="session-loading" role="status">正在检查登录状态…</div>
</template>
