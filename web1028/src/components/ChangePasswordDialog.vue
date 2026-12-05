<script setup>
import { ref, useId } from 'vue'
import { changePassword } from '../auth/session.js'

const emit = defineEmits(['changed'])
const headingId = useId()
const dialog = ref(null), current = ref(''), password = ref(''), confirmation = ref('')
const busy = ref(false), error = ref('')

defineExpose({ open: () => dialog.value?.showModal() })

function reset() {
  current.value = ''; password.value = ''; confirmation.value = ''; error.value = ''
}

async function submit() {
  if (busy.value) return
  error.value = ''
  if (password.value !== confirmation.value) { error.value = '两次输入的新密码不一致。'; return }
  busy.value = true
  try {
    await changePassword(current.value, password.value)
    reset()
    emit('changed')
  } catch (failure) { error.value = failure.message }
  finally { busy.value = false }
}
</script>

<template>
  <dialog ref="dialog" class="password-dialog" :aria-labelledby="headingId" @close="reset" @cancel="busy && $event.preventDefault()">
    <h2 :id="headingId">修改密码</h2>
    <form @submit.prevent="submit">
      <fieldset :disabled="busy">
        <label>当前密码<input v-model="current" type="password" autocomplete="current-password" maxlength="128" required autofocus></label>
        <label>新密码<input v-model="password" type="password" autocomplete="new-password" minlength="8" maxlength="128" required></label>
        <label>确认新密码<input v-model="confirmation" type="password" autocomplete="new-password" minlength="8" maxlength="128" required></label>
      </fieldset>
      <p class="hint">新密码须为 8–128 个字符。保存后请重新登录。</p>
      <p v-if="error" class="error" role="alert">{{ error }}</p>
      <div class="actions">
        <button type="button" class="secondary-button" :disabled="busy" @click="dialog.close()">取消</button>
        <button type="submit" class="primary-button" :disabled="busy">{{ busy ? '正在保存…' : '保存新密码' }}</button>
      </div>
    </form>
  </dialog>
</template>

<style scoped>
.password-dialog { width: min(400px, calc(100vw - 32px)); max-height: 90dvh; padding: 20px; border: 1px solid var(--line); border-radius: 12px; color: var(--ink); }
.password-dialog::backdrop { background: rgb(30 35 54 / .45); }
h2 { margin: 0 0 14px; font-size: 18px; }
fieldset { border: 0; margin: 0; padding: 0; display: grid; gap: 10px; }
label { display: grid; gap: 5px; font-size: 13px; }
.hint, .error { margin: 10px 0 0; font-size: 13px; }
.hint { color: var(--muted); }
.error { color: #9e3f34; }
.actions { display: flex; justify-content: flex-end; gap: 8px; margin-top: 14px; }
</style>
