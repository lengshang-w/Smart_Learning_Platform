import { readonly, ref } from 'vue'
const currentUser = ref(null)
const serviceError = ref('')
export const sessionUser = readonly(currentUser)
export const sessionError = readonly(serviceError)
async function request(path, body) {
  let response
  try {
    response = await fetch(`/api/auth/${path}`, {
      method: body ? 'POST' : 'GET', credentials: 'same-origin', cache: 'no-store',
      ...(body ? { headers: { 'Content-Type': 'application/json' }, body: JSON.stringify(body) } : {}),
      signal: AbortSignal.timeout(8000),
    })
  } catch { throw new Error('无法连接登录服务，请确认服务已启动后重试。') }
  const data = await response.json().catch(() => ({}))
  if (!response.ok) {
    const error = new Error(data.message || '登录服务暂不可用，请稍后重试。')
    error.status = response.status
    throw error
  }
  return data
}
export async function refreshSession() {
  try { currentUser.value = (await request('session')).user; serviceError.value = '' }
  catch (error) { currentUser.value = null; serviceError.value = error.status === 401 ? '' : error.message }
  return currentUser.value
}
export async function login(credentials) {
  const { user } = await request('login', credentials)
  currentUser.value = user
  serviceError.value = ''
  return user
}
export async function logout() {
  await request('logout', {})
  currentUser.value = null
}
