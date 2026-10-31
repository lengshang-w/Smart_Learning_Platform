// Infrastructure only: expose Python's health endpoint through the page origin.
// Business routing and identity forwarding will be added with actual API modules.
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
