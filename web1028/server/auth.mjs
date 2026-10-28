import { randomBytes, scryptSync, timingSafeEqual } from 'node:crypto'
import { mkdir, readFile, writeFile } from 'node:fs/promises'
import { dirname } from 'node:path'

const ROLE_IDS = ['student', 'teacher', 'admin']
export const DEMO_ACCOUNTS = [
  { id: 'demo-student', username: 'student', password: 'Student123!', role: 'student', name: '演示学生' },
  { id: 'demo-teacher', username: 'teacher', password: 'Teacher123!', role: 'teacher', name: '演示教师' },
  { id: 'demo-admin', username: 'admin', password: 'Admin123!', role: 'admin', name: '演示管理员' },
]
const COOKIE = 'zhixue_session'
const SESSION_MS = 8 * 60 * 60 * 1000
const publicUser = ({ id, username, role, name }) => ({ id, username, role, name })
function send(res, status, data, headers = {}) {
  res.writeHead(status, { 'Content-Type': 'application/json; charset=utf-8', 'Cache-Control': 'no-store', ...headers })
  res.end(JSON.stringify(data))
}
async function readBody(req) {
  let text = ''
  for await (const chunk of req) {
    text += chunk
    if (Buffer.byteLength(text) > 4096) throw new Error('请求过大')
  }
  return JSON.parse(text)
}
export async function createAuth({ file, now = Date.now, sessionMs = SESSION_MS, secure = false }) {
  let users
  try { users = JSON.parse(await readFile(file, 'utf8')) } catch (error) {
    if (error.code !== 'ENOENT') throw error
    users = DEMO_ACCOUNTS.map(({ password, ...user }) => {
      const salt = randomBytes(16).toString('hex')
      return { ...user, salt, hash: scryptSync(password, salt, 64).toString('hex') }
    })
    await mkdir(dirname(file), { recursive: true })
    await writeFile(file, JSON.stringify(users, null, 2), { flag: 'wx', mode: 0o600 })
  }
  if (!Array.isArray(users) || users.some(u => !ROLE_IDS.includes(u.role) || !u.salt || !/^[a-f0-9]{128}$/.test(u.hash))) throw new Error('账号数据格式无效')
  const sessions = new Map()
  const failures = new Map()
  const cookie = (token = '', maxAge = 0) => `${COOKIE}=${token}; HttpOnly; SameSite=Strict; Path=/api; Max-Age=${maxAge}${secure ? '; Secure' : ''}`
  const tokenOf = req => (req.headers.cookie || '').split(';').map(x => x.trim()).find(x => x.startsWith(`${COOKIE}=`))?.slice(COOKIE.length + 1)
  function getUser(req) {
    const token = tokenOf(req)
    const session = sessions.get(token)
    if (!session || session.expiresAt <= now()) { sessions.delete(token); return null }
    return users.find(u => u.id === session.userId) || null
  }
  // Future protected business endpoints must call this on the server too.
  function requireRole(req, res, allowed) {
    const user = getUser(req)
    if (!user) { send(res, 401, { message: '请先登录' }); return null }
    if (!allowed.includes(user.role)) { send(res, 403, { message: '当前账号无权访问' }); return null }
    return publicUser(user)
  }
  async function handle(req, res) {
    const path = new URL(req.url, 'http://localhost').pathname
    if (!path.startsWith('/api/auth/')) return false
    try {
      for (const [key, value] of sessions) if (value.expiresAt <= now()) sessions.delete(key)
      for (const [key, value] of failures) if (value.until <= now()) failures.delete(key)
      if (req.method === 'POST') {
        // Dev middleware and production endpoints both use same-origin requests.
        const origin = req.headers.origin
        if ((origin && new URL(origin).host !== req.headers.host) || req.headers['sec-fetch-site'] === 'cross-site') {
          send(res, 403, { message: '请求来源无效' }); return true
        }
      }
      if (path === '/api/auth/session' && req.method === 'GET') {
        const user = getUser(req)
        send(res, user ? 200 : 401, user ? { user: publicUser(user) } : { message: '登录已失效，请重新登录' })
      } else if (path === '/api/auth/login' && req.method === 'POST') {
        if (!req.headers['content-type']?.startsWith('application/json')) { send(res, 415, { message: '请求格式无效' }); return true }
        let body
        try { body = await readBody(req) } catch { send(res, 400, { message: '登录信息格式无效' }); return true }
        if (!body || typeof body.username !== 'string' || typeof body.password !== 'string' || !ROLE_IDS.includes(body.role) || body.username.length > 80 || body.password.length > 128) {
          send(res, 400, { message: '请填写账号、密码并选择身份' }); return true
        }
        const key = req.socket.remoteAddress || 'local'
        const attempts = failures.get(key)
        if (attempts?.count >= 10) { send(res, 429, { message: '尝试次数过多，请在 5 分钟后重试' }); return true }
        const user = users.find(u => u.username === body.username.trim())
        const hash = scryptSync(body.password, user?.salt || 'unknown-account', 64)
        const matches = timingSafeEqual(hash, Buffer.from(user?.hash || '0'.repeat(128), 'hex'))
        if (!user || !matches || user.role !== body.role) {
          failures.set(key, { count: (attempts?.count || 0) + 1, until: attempts?.until || now() + 300000 })
          send(res, 401, { message: '账号、密码或所选身份不匹配' }); return true
        }
        failures.delete(key)
        sessions.delete(tokenOf(req))
        const token = randomBytes(32).toString('hex')
        sessions.set(token, { userId: user.id, expiresAt: now() + sessionMs })
        send(res, 200, { user: publicUser(user) }, { 'Set-Cookie': cookie(token, Math.floor(sessionMs / 1000)) })
      } else if (path === '/api/auth/logout' && req.method === 'POST') {
        sessions.delete(tokenOf(req))
        send(res, 200, { success: true }, { 'Set-Cookie': cookie() })
      } else send(res, 404, { message: '接口不存在' })
    } catch { send(res, 500, { message: '登录服务暂不可用' }) }
    return true
  }
  return { handle, requireRole }
}
