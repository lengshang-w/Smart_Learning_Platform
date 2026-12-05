<script setup>
import { computed, ref } from 'vue'
import { useRoute, useRouter } from 'vue-router'
import { roles } from '../../config/platform'
import { login, sessionError } from '../../auth/session'
import { loginDestination } from '../../auth/policy'
import AppIcon from '../../components/AppIcon.vue'
const route = useRoute()
const router = useRouter()
const selectedRole = ref(route.query.passwordChanged === '1' && route.query.role === 'teacher' ? 'teacher' : 'student')
const username = ref('')
const password = ref('')
const error = ref('')
const submitting = ref(false)
const role = computed(() => roles.find(item => item.id === selectedRole.value))
async function submit() {
  if (submitting.value) return
  error.value = ''
  if (!username.value.trim() || !password.value) { error.value = '请填写账号和密码。'; return }
  submitting.value = true
  try {
    const user = await login({ username: username.value.trim(), password: password.value, role: selectedRole.value })
    password.value = ''
    await router.replace(loginDestination(route.query.redirect, user, path => router.resolve(path)))
  } catch (err) { error.value = err.message }
  finally { submitting.value = false }
}
</script>
<template>
 <main class="login-page">
  <section class="login-story"><div class="brand"><span class="brand-mark">智</span><span><strong>智学<span class="brand-dot">.</span></strong><small>智能学习平台</small></span></div><div class="login-story-body"><p class="eyebrow">CONNECTED LEARNING</p><h1>让教与学，<br>在这里相遇。</h1><p>连接课程、知识与学习反馈，<br>从属于你的工作区开始。</p><div class="login-illustration" aria-hidden="true"><span><AppIcon name="book" :size="76" /></span><i><AppIcon name="spark" :size="32" /></i></div></div><p class="login-story-footer">智学 · 多模块协同学习平台</p></section>
  <section class="login-form-side"><div class="login-card"><span class="login-kicker">欢迎来到智学</span><h2>登录你的工作区</h2><p class="login-description">选择账号所属身份，使用对应账号登录。</p>
   <p v-if="route.query.passwordChanged === '1'" class="login-description" role="status">密码已修改，请使用新密码登录。</p>
   <form @submit.prevent="submit" :aria-busy="submitting">
    <fieldset class="login-roles" :disabled="submitting"><legend>登录身份</legend><label v-for="item in roles" :key="item.id" :class="{ selected: selectedRole === item.id }"><input v-model="selectedRole" type="radio" name="role" :value="item.id" /><AppIcon :name="item.id === 'student' ? 'book' : item.id === 'teacher' ? 'users' : 'layers'" :size="21" /><span>{{ item.label }}</span></label></fieldset>
    <label class="login-field">账号<input v-model="username" name="username" autocomplete="username" maxlength="80" placeholder="请输入账号" required :disabled="submitting" /></label>
    <label class="login-field">密码<input v-model="password" name="password" type="password" autocomplete="current-password" maxlength="128" placeholder="请输入密码" required :disabled="submitting" /></label>
    <p v-if="error || sessionError" class="login-error" role="alert">{{ error || sessionError }}</p>
    <button class="primary-button login-submit" type="submit" :disabled="submitting">{{ submitting ? '正在登录…' : `登录${role.label}` }}<AppIcon name="arrow" :size="18" /></button>
   </form>
   <p class="login-hint"><AppIcon name="lock" :size="14" />账号须与所选身份匹配。更换身份请先退出登录。</p>
   <details class="demo-credentials"><summary>本地演示账号</summary><p>仅用于本地演示，请勿录入真实个人资料。</p><dl><div><dt>学生端</dt><dd>student / Student123!</dd></div><div><dt>教师端</dt><dd>teacher / Teacher123!</dd></div><div><dt>管理员端</dt><dd>admin / Admin123!</dd></div></dl></details>
  </div><p class="login-bottom">第 3 周 · 平台框架与统一登录</p></section>
 </main>
</template>
