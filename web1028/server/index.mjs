import { createServer } from 'node:http'
import { readFile, stat } from 'node:fs/promises'
import { fileURLToPath } from 'node:url'
import { extname, resolve, sep } from 'node:path'
import { createAuth } from './auth.mjs'
import { handleBackendHealth, handleBackendResources } from './backend.mjs'

const projectRoot = fileURLToPath(new URL('../', import.meta.url))
const dist = resolve(projectRoot, 'dist')
const auth = await createAuth({ file: resolve(projectRoot, '.runtime/auth/users.json'), secure: process.env.AUTH_SECURE_COOKIE === 'true' })
const staticMode = process.argv.includes('--static')
const port = Number(process.env.AUTH_PORT || (staticMode ? 5188 : 5190))
const types = { '.html': 'text/html; charset=utf-8', '.js': 'text/javascript; charset=utf-8', '.css': 'text/css; charset=utf-8', '.svg': 'image/svg+xml', '.png': 'image/png', '.ico': 'image/x-icon' }
const server = createServer(async (req, res) => {
  if (await auth.handle(req, res)) return
  if (await handleBackendHealth(req, res)) return
  if (await handleBackendResources(req, res)) return
  if (req.url.startsWith('/api/')) { res.writeHead(404); res.end('API not found'); return }
  if (!staticMode || !['GET', 'HEAD'].includes(req.method)) { res.writeHead(404); res.end('Not found'); return }
  try {
    const pathname = decodeURIComponent(new URL(req.url, 'http://localhost').pathname)
    const target = resolve(dist, `.${pathname === '/' ? '/index.html' : pathname}`)
    if (!target.startsWith(dist + sep) || !(await stat(target)).isFile()) throw new Error('Not found')
    const body = await readFile(target)
    res.writeHead(200, { 'Content-Type': types[extname(target)] || 'application/octet-stream', 'X-Content-Type-Options': 'nosniff', 'Cache-Control': 'no-cache' })
    res.end(req.method === 'HEAD' ? undefined : body)
  } catch { res.writeHead(404); res.end('Not found') }
})
server.on('error', error => { console.error(`启动失败：${error.message}`); process.exit(1) })
server.listen(port, '127.0.0.1', () => console.log(`${staticMode ? '智学平台' : '登录服务'} http://127.0.0.1:${port}`))
