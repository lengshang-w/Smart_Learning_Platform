<script setup>
import { onMounted, reactive, ref } from 'vue'
import { sessionUser } from '../../auth/session.js'
import { teachingRequest } from '../teaching/api'

const roles = { student: '学生', teacher: '教师', admin: '管理员' }
const accounts = ref([])
const form = reactive({ username: '', name: '', role: 'student', password: '' })
const busy = ref(false), loading = ref(false), error = ref(''), success = ref('')
const changingId = ref(''), listError = ref(''), statusMessage = ref('')
async function load() {
  loading.value = true
  listError.value = ''
  try { accounts.value = (await teachingRequest('/api/admin/accounts')).accounts }
  catch (e) { listError.value = e.message }
  finally { loading.value = false }
}
async function changeStatus(account) {
  if (loading.value || changingId.value || account.id === sessionUser.value?.id) return
  const disabling = account.status === 'active'
  if (disabling && !window.confirm(`停用「${account.username}」？该账号将退出登录，已有记录会保留。`)) return
  changingId.value = account.id
  listError.value = ''; statusMessage.value = ''
  try {
    const { account: updated } = await teachingRequest(`/api/admin/accounts/${encodeURIComponent(account.id)}/status`, {
      method: 'PATCH', body: { status: disabling ? 'disabled' : 'active' },
    })
    accounts.value = accounts.value.map(item => item.id === updated.id ? updated : item)
    statusMessage.value = `已${disabling ? '停用' : '恢复启用'}账号 ${updated.username}。`
  } catch (e) { listError.value = e.message }
  finally { changingId.value = '' }
}
async function create() {
  if (busy.value) return
  busy.value = true
  error.value = ''
  success.value = ''
  try {
    const { account } = await teachingRequest('/api/admin/accounts', { method: 'POST', body: { ...form } })
    accounts.value = [account, ...accounts.value]
    success.value = `已创建${roles[account.role]}账号 ${account.username}，可使用初始密码登录。`
    form.username = ''
    form.name = ''
    form.password = ''
  } catch (e) { error.value = e.message }
  finally { busy.value = false }
}
onMounted(load)
</script>

<template>
  <header class="page-heading"><h1>账号与角色</h1></header>
  <section class="panel accounts">
    <h2>新建账号</h2>
    <form @submit.prevent="create">
      <fieldset :disabled="busy">
        <label>账号<input v-model="form.username" required maxlength="80" autocomplete="off" /></label>
        <label>姓名<input v-model="form.name" required maxlength="80" /></label>
        <label>身份<select v-model="form.role"><option v-for="(label, key) in roles" :key="key" :value="key">{{ label }}</option></select></label>
        <label>初始密码<input v-model="form.password" type="password" required minlength="8" maxlength="128" autocomplete="new-password" /></label>
        <button class="primary-button" type="submit">{{ busy ? '正在创建…' : '创建账号' }}</button>
      </fieldset>
    </form>
    <p v-if="error" role="alert">{{ error }}</p>
    <p v-if="success" role="status">{{ success }}</p>
  </section>
  <section class="panel accounts">
    <h2>账号列表</h2>
    <button class="secondary-button" :disabled="loading || busy || !!changingId" @click="load">刷新</button>
    <p v-if="listError" role="alert">{{ listError }}</p>
    <p v-if="statusMessage" role="status">{{ statusMessage }}</p>
    <p v-if="loading" role="status">正在读取…</p>
    <table v-else><thead><tr><th>账号</th><th>姓名</th><th>身份</th><th>状态</th><th>操作</th></tr></thead>
      <tbody><tr v-for="account in accounts" :key="account.id">
        <td>{{ account.username }}</td><td>{{ account.name }}</td><td>{{ roles[account.role] }}</td>
        <td>{{ account.status === 'active' ? '正常' : '已停用' }}</td>
        <td>
          <span v-if="account.id === sessionUser?.id">当前账号</span>
          <button v-else type="button" class="secondary-button" :class="{ 'danger-button': account.status === 'active' }"
            :disabled="!!changingId" @click="changeStatus(account)">
            {{ changingId === account.id ? '正在处理…' : account.status === 'active' ? '停用账号' : '恢复启用' }}
          </button>
        </td>
      </tr></tbody>
    </table>
  </section>
</template>

<style scoped>
.accounts{padding:24px;margin-bottom:20px;overflow-x:auto}.accounts h2{margin:0 0 18px}.accounts fieldset{border:0;padding:0;display:flex;flex-wrap:wrap;gap:16px;align-items:end}.accounts label{display:grid;gap:8px}.accounts input,.accounts select{font:inherit;padding:10px;border:1px solid var(--line);border-radius:8px;max-width:100%;box-sizing:border-box}.accounts table{width:100%;border-collapse:collapse;margin-top:16px}.accounts td,.accounts th{padding:12px;text-align:left;border-bottom:1px solid var(--line);overflow-wrap:anywhere}
</style>
