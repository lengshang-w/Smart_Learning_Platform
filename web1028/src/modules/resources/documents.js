export const formatBytes = bytes => bytes >= 1048576 ? `${(bytes / 1048576).toFixed(1)} MB` : `${Math.max(1, Math.ceil(bytes / 1024))} KB`

export async function documentRequest(path, { method = 'GET', body, signal } = {}) {
  const multipart = body instanceof FormData
  let response
  try {
    response = await fetch(path, {
      method, credentials: 'same-origin', cache: 'no-store',
      signal: signal ? AbortSignal.any([signal, AbortSignal.timeout(15000)]) : AbortSignal.timeout(multipart ? 600000 : 15000),
      ...(body === undefined ? {} : multipart ? { body } : { headers: { 'Content-Type': 'application/json' }, body: JSON.stringify(body) }),
    })
  } catch (error) {
    if (signal?.aborted) throw error
    throw new Error('连接中断或请求超时，请检查服务后重试。')
  }
  const data = await response.json().catch(() => ({}))
  if (!response.ok) {
    const detail = Array.isArray(data.detail) ? data.detail.map(item => item.msg).join('；') : data.detail
    const error = new Error(data.message || (typeof detail === 'string' ? detail : '请求失败，请重试。'))
    Object.assign(error, { status: response.status, code: data.code, uploadId: data.uploadId })
    throw error
  }
  return data
}

export async function downloadDocument(path) {
  const result = await documentRequest(path)
  const url = new URL(result.downloadUrl, window.location.origin)
  if (!['https:', 'http:'].includes(url.protocol)) throw new Error('下载地址无效，请重试。')
  const link = document.createElement('a')
  link.href = url.href; link.rel = 'noreferrer'; link.download = result.originalFilename || 'document.pdf'
  document.body.append(link); link.click(); link.remove()
}
