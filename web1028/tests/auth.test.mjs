import test from 'node:test'
import assert from 'node:assert/strict'
import { routeDecision, loginDestination } from '../src/auth/policy.js'
import { changePassword, refreshSession, sessionUser } from '../src/auth/session.js'

test('路由守卫拒绝未登录与跨角色访问，回跳不接受外站', () => {
  const student = { role: 'student' }
  assert.equal(routeDecision({ path: '/login' }, null), true)
  assert.equal(routeDecision({ path: '/login' }, student), '/student/home')
  assert.equal(routeDecision({ path: '/teacher/home', fullPath: '/teacher/home', meta: { role: 'teacher' } }, null).path, '/login')
  assert.equal(routeDecision({ path: '/teacher/home', meta: { role: 'teacher' } }, student).path, '/student/home')
  assert.equal(routeDecision({ path: '/student/home', meta: { role: 'student' } }, student), true)
  for (const redirect of ['https://evil.example', '//evil.example', undefined]) assert.equal(loginDestination(redirect, student, () => { throw new Error('must not resolve external URL') }), '/student/home')
  assert.equal(loginDestination('/admin/home', student, () => ({ meta: { role: 'admin' } })), '/student/home')
  assert.equal(loginDestination('/student/player?x=1', student, path => ({ meta: { role: 'student' }, fullPath: path })), '/student/player?x=1')
})

test('改密后由登录页导航守卫清理会话，避免对话框提前卸载', async ({ mock }) => {
  const user = { id: 'teacher-id', role: 'teacher' }
  let revoked = false
  mock.method(globalThis, 'fetch', async (url, options) => {
    if (url === '/api/auth/change-password') {
      assert.equal(options.method, 'POST')
      revoked = true
      return { ok: true, json: async () => ({ success: true }) }
    }
    assert.equal(url, '/api/auth/session')
    return { ok: !revoked, status: revoked ? 401 : 200, json: async () => ({ user }) }
  })

  await refreshSession()
  await changePassword('previous', 'replacement')
  assert.deepEqual(sessionUser.value, user)
  assert.equal(routeDecision({ path: '/login' }, await refreshSession()), true)
  assert.equal(sessionUser.value, null)
})
