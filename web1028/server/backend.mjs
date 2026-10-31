import http from 'node:http'
import https from 'node:https'

// Same-origin transport only. Python resolves the forwarded cookie against the
// existing auth/session endpoint; arbitrary user headers never establish identity.
export async function handleBackendResources(req, res) {
  const url = new URL(req.url, 'http://localhost')
  const isPlayback = req.method === 'GET' && /^\/api\/(videos|segments)\/[^/]+\/playback$/.test(url.pathname)
  if (!url.pathname.startsWith('/api/resources/') && !isPlayback) return false
  const origin = req.headers.origin
  let invalidOrigin = false
  try { invalidOrigin = Boolean(origin && new URL(origin).host !== req.headers.host) } catch { invalidOrigin = true }
  if (req.method !== 'GET' && (invalidOrigin || req.headers['sec-fetch-site'] === 'cross-site')) {
    res.writeHead(403, { 'Content-Type': 'application/json; charset=utf-8' })
    res.end(JSON.stringify({ message: '请求来源无效' }))
    return true
  }
  const target = new URL(url.pathname + url.search, process.env.BACKEND_URL || 'http://127.0.0.1:8000')
  const headers = { ...req.headers, host: target.host }
  for (const name of ['connection', 'keep-alive', 'proxy-authorization', 'proxy-authenticate', 'upgrade', 'te', 'trailer', 'transfer-encoding', 'expect']) delete headers[name]
  const transport = target.protocol === 'https:' ? https : http
  const upstream = transport.request(target, { method: req.method, headers }, response => {
    res.writeHead(response.statusCode, { 'Content-Type': response.headers['content-type'] || 'application/json', 'Cache-Control': 'no-store' })
    response.pipe(res)
  })
  upstream.setTimeout(600000, () => upstream.destroy(new Error('Backend timeout')))
  upstream.on('error', () => {
    if (res.destroyed) return
    if (res.headersSent) return res.destroy()
    res.writeHead(503, { 'Content-Type': 'application/json; charset=utf-8' })
    res.end(JSON.stringify({ message: '无法连接 Python 上传服务；若已上传，请先检查待登记记录，避免重复上传。' }))
  })
  req.on('aborted', () => upstream.destroy())
  res.on('close', () => { if (!res.writableEnded) upstream.destroy() })
  req.pipe(upstream)
  return true
}

export async function handleBackendHealth(req, res) {
  const pathname = new URL(req.url, 'http://localhost').pathname
  if (pathname !== '/api/health' || req.method !== 'GET') return false
  try {
    const origin = process.env.BACKEND_URL || 'http://127.0.0.1:8000'
    const upstream = await fetch(new URL('/api/health', origin), {
      signal: AbortSignal.timeout(5000),
    })
    const data = await upstream.json()
    res.writeHead(upstream.status, { 'Content-Type': 'application/json; charset=utf-8', 'Cache-Control': 'no-store' })
    res.end(JSON.stringify(data))
  } catch {
    res.writeHead(503, { 'Content-Type': 'application/json; charset=utf-8', 'Cache-Control': 'no-store' })
    res.end(JSON.stringify({ detail: 'Python backend unavailable' }))
  }
  return true
}
