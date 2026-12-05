<script setup>
import { computed, onMounted, onUnmounted, ref, watch } from 'vue'
import { useRoute, useRouter } from 'vue-router'
import { sessionUser, logout } from './auth/session'
import { roles, rolePages } from './config/platform'
import AppIcon from './components/AppIcon.vue'
import ChangePasswordDialog from './components/ChangePasswordDialog.vue'
import { navigationFailure } from './navigation'
import { retryNavigation } from './router'
const route = useRoute()
const router = useRouter()
const loggingOut = ref(false)
const logoutError = ref('')
const accountMenu = ref(null), accountButton = ref(null), passwordDialog = ref(null)
const accountOpen = ref(false)
function closeAccountMenu(restoreFocus = false) {
  if (!accountOpen.value) return
  accountOpen.value = false
  if (restoreFocus) accountButton.value?.focus()
}
function closeOnOutside(event) {
  if (!accountMenu.value?.contains(event.target)) closeAccountMenu()
}
function closeOnFocusOut(event) {
  if (event.relatedTarget && !accountMenu.value?.contains(event.relatedTarget)) closeAccountMenu()
}
function openPasswordDialog() {
  closeAccountMenu(true)
  passwordDialog.value?.open()
}
onMounted(() => document.addEventListener('pointerdown', closeOnOutside))
onUnmounted(() => document.removeEventListener('pointerdown', closeOnOutside))
async function signOut() {
  if (loggingOut.value) return
  closeAccountMenu(true)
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
function returnAfterPasswordChange() {
  router.replace({ path: '/login', query: { passwordChanged: '1', role: route.meta.role } })
}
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
  closeAccountMenu()
  document.title = `${route.meta.title || '智学'} · 智学平台`
}, { immediate: true })
</script>
<template>
 <p v-if="navigationFailure && (route.meta.public || !sessionUser)" class="session-notice error" role="alert">{{ navigationFailure.message }} <button class="secondary-button" @click="retryNavigation">刷新页面</button></p>
 <router-view v-if="route.meta.public" />
 <div v-else-if="sessionUser" class="platform-shell">
  <button class="skip-link" @click="focusContent">跳到主要内容</button>
  <div class="workspace" :class="{ 'student-workspace': role.id === 'student', 'teacher-controls': role.id === 'teacher', 'admin-workspace': role.id === 'admin' }">
   <header class="topbar">
    <div class="breadcrumb"><span>{{ role.label }}</span><AppIcon name="chevron" :size="13" /><template v-if="quizPage"><router-link :to="courseReturn">课程组织</router-link><AppIcon name="chevron" :size="13" /></template><strong>{{ route.meta.title }}</strong></div>
    <div class="header-right">
     <span class="signed-in-user">{{ sessionUser.name }}<small>{{ role.label }}</small></span>
     <div ref="accountMenu" class="account-menu" @focusout="closeOnFocusOut" @keydown.esc="closeAccountMenu(true)">
      <button ref="accountButton" type="button" class="account-avatar teacher-row" :aria-label="`${sessionUser.name}的账号菜单`"
        :aria-expanded="accountOpen" aria-controls="account-options" :disabled="loggingOut" @click="accountOpen = !accountOpen">{{ role.short }}</button>
      <div v-show="accountOpen" id="account-options" class="account-options">
       <button v-if="role.id === 'student' || role.id === 'teacher'" type="button" class="account-option teacher-row" aria-haspopup="dialog" @click="openPasswordDialog">修改密码</button>
       <button type="button" class="account-option teacher-row" @click="signOut">退出登录</button>
      </div>
     </div>
     <ChangePasswordDialog v-if="role.id === 'student' || role.id === 'teacher'" ref="passwordDialog" @changed="returnAfterPasswordChange" />
    </div>
   </header>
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

<style scoped>
.account-menu { position: relative; }
.account-avatar { display: grid; place-items: center; width: 34px; height: 34px; padding: 0; border: 1px solid #d7d9ef; border-radius: 50%; background: #e9eaf9; color: #4f4ba8; font-size: 13px; }
.account-avatar:hover, .account-avatar[aria-expanded='true'] { background: #dfe1f7; }
.account-options { position: absolute; inset-block-start: calc(100% + 8px); inset-inline-end: 0; min-width: 130px; padding: 4px; border: 1px solid var(--line); border-radius: 8px; background: var(--surface); box-shadow: 0 6px 20px rgb(32 43 68 / .12); }
.account-option { display: block; width: 100%; padding: 8px 10px; border: 0; border-radius: 5px; background: transparent; color: var(--ink); text-align: start; font-size: 13px; white-space: nowrap; }
.account-option:hover, .account-option:focus-visible { background: #f3f5f9; }
.account-menu button:focus-visible { outline: 2px solid var(--brand); outline-offset: 2px; }
</style>
