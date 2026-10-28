import test from 'node:test'
import assert from 'node:assert/strict'
import { createServer } from 'node:http'
import { mkdtemp, readFile, rm } from 'node:fs/promises'
import { tmpdir } from 'node:os'
import { join, resolve } from 'node:path'
import { createAuth, DEMO_ACCOUNTS } from '../server/auth.mjs'
import { routeDecision, loginDestination } from '../src/auth/policy.js'

test('真实 HTTP 登录、会话、角色和退出', async t => {
  const prefix = join(tmpdir(), 'zhixue-auth-test-')
  const directory = await mkdtemp(prefix)
  let clock = Date.now()
  const file = join(directory, 'users.json')
  const auth = await createAuth({ file, now: () => clock, sessionMs: 1000 })
  const server = createServer(async (req, res) => {
    if (await auth.handle(req, res)) return
    const user = auth.requireRole(req, res, ['admin'])
    if (user) { res.writeHead(200); res.end('admin allowed') }
  })
  await new Promise((resolve, reject) => { server.once('error', reject); server.listen(0, '127.0.0.1', resolve) })
  t.after(async () => {
    await new Promise(resolve => server.close(resolve))
    assert(resolve(directory).startsWith(resolve(prefix)), 'cleanup must stay in test directory')
    await rm(directory, { recursive: true, force: true })
  })
  const base = `http://127.0.0.1:${server.address().port}`
  const post = (path, body, cookie = '', origin = base) => fetch(base + path, { method: 'POST', headers: { 'Content-Type': 'application/json', Cookie: cookie, Origin: origin }, body: JSON.stringify(body) })
  const session = cookie => fetch(base + '/api/auth/session', { headers: { Cookie: cookie } })
  const signIn = account => post('/api/auth/login', account)
  await t.test('未登录返回 401；账号落盘只有哈希', async () => {
    assert.equal((await session('')).status, 401)
    const stored = await readFile(file, 'utf8')
    for (const account of DEMO_ACCOUNTS) assert(!stored.includes(account.password))
    assert.equal(JSON.parse(stored).length, 3)
  })
  await t.test('错误密码、错误角色、伪造 Cookie 均不可登录', async () => {
    assert.equal((await signIn({ ...DEMO_ACCOUNTS[0], password: 'wrong' })).status, 401)
    assert.equal((await signIn({ ...DEMO_ACCOUNTS[0], role: 'admin' })).status, 401)
    assert.equal((await session('zhixue_session=admin')).status, 401)
  })
  await t.test('三种账号角色正确；会话不泄露密码；退出立即失效', async () => {
    for (const account of DEMO_ACCOUNTS) {
      const response = await signIn(account)
      assert.equal(response.status, 200)
      const header = response.headers.get('set-cookie')
      assert.match(header, /HttpOnly/)
      assert.match(header, /SameSite=Strict/)
      const cookie = header.split(';')[0]
      assert.deepEqual(await response.json(), { user: { id: account.id, username: account.username, role: account.role, name: account.name } })
      assert.equal((await (await session(cookie)).json()).user.role, account.role)
      assert.equal((await fetch(base + '/admin-only', { headers: { Cookie: cookie } })).status, account.role === 'admin' ? 200 : 403)
      assert.equal((await post('/api/auth/logout', {}, cookie)).status, 200)
      assert.equal((await session(cookie)).status, 401)
    }
  })
  await t.test('跨站请求拒绝；会话过期失效', async () => {
    assert.equal((await post('/api/auth/login', DEMO_ACCOUNTS[0], '', 'https://other.example')).status, 403)
    const cookie = (await signIn(DEMO_ACCOUNTS[0])).headers.get('set-cookie').split(';')[0]
    clock += 1001
    assert.equal((await session(cookie)).status, 401)
  })
  await t.test('账号文件重读可用；服务重启不会恢复旧会话', async () => {
    const otherAuth = await createAuth({ file })
    const result = otherAuth.requireRole({ headers: { cookie: 'zhixue_session=old' } }, { writeHead(status) { assert.equal(status, 401) }, end() {} }, ['admin'])
    assert.equal(result, null)
  })
  await t.test('错误尝试限流，窗口过后恢复', async () => {
    for (let i = 0; i < 10; i++) assert.equal((await signIn({ ...DEMO_ACCOUNTS[0], password: 'wrong' })).status, 401)
    assert.equal((await signIn(DEMO_ACCOUNTS[0])).status, 429)
    clock += 300001
    assert.equal((await signIn(DEMO_ACCOUNTS[0])).status, 200)
  })
})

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
