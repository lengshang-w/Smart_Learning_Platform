<script setup>
import { computed, onMounted, ref } from 'vue'
const file = ref(null), title = ref(''), busy = ref(false), progress = ref(0)
const message = ref(''), result = ref(null), pending = ref([]), videos = ref([]), config = ref(null)
const page = ref(1), total = ref(0)
const phase = computed(() => busy.value ? (progress.value < 100 ? `传送到后端 ${progress.value}%` : '后端校验、保存 OSS 与登记中，请等待…') : '')
const formatDuration = ms => `${String(Math.floor(ms / 60000)).padStart(2, '0')}:${String(Math.floor(ms / 1000) % 60).padStart(2, '0')}`
const pendingLabel = state => ({ uploading: '上传结果待确认', pending_registration: '已保存，待恢复登记' }[state] || '待处理')
async function request(path, options = {}) {
  const response = await fetch(`/api/resources${path}`, { credentials: 'same-origin', ...options })
  const data = await response.json().catch(() => ({}))
  if (!response.ok) throw new Error(data.message || data.detail || '请求失败，请稍后重试')
  return data
}
async function refresh() {
  try {
    const [settings, jobs, list] = await Promise.all([request('/upload-config'), request('/uploads/pending'), request(`/videos?page=${page.value}&pageSize=10`)])
    config.value = settings; pending.value = jobs.items; videos.value = list.items; total.value = list.total
  } catch (error) { message.value = error.message }
}
function choose(event) {
  file.value = event.target.files[0] || null
  if (file.value) title.value = file.value.name.replace(/\.mp4$/i, '')
  result.value = null; message.value = ''
}
async function upload() {
  if (!file.value || busy.value) return
  if (config.value && file.value.size > config.value.maxBytes) { message.value = '视频超过上传大小上限'; return }
  busy.value = true; progress.value = 0; message.value = ''; result.value = null
  const form = new FormData(); form.append('file', file.value); form.append('title', title.value)
  try {
    result.value = await new Promise((resolve, reject) => {
      const xhr = new XMLHttpRequest()
      xhr.open('POST', '/api/resources/uploads'); xhr.withCredentials = true; xhr.timeout = 600000
      xhr.upload.onprogress = event => { if (event.lengthComputable) progress.value = Math.round(event.loaded * 100 / event.total) }
      xhr.onload = () => {
        let data
        try { data = JSON.parse(xhr.responseText) } catch { reject(new Error('上传响应异常，请先检查待登记记录')); return }
        if (xhr.status >= 200 && xhr.status < 300) resolve(data)
        else reject(new Error(data.message || data.detail || '上传未完成，请先检查待登记记录'))
      }
      xhr.onerror = xhr.ontimeout = () => reject(new Error('连接中断或等待超时，请先刷新待登记记录，不要立即重复上传。'))
      xhr.send(form)
    })
    message.value = result.value.urlError || '视频已保存并登记。模型分析与审核将在后续步骤接入。'
  } catch (error) { message.value = error.message }
  finally { busy.value = false; await refresh() }
}
async function recover(job) {
  busy.value = true; progress.value = 100; message.value = ''
  try { result.value = await request(`/uploads/${job.uploadId}/recover`, { method: 'POST' }); message.value = result.value.urlError || '登记已恢复，未重新上传。' }
  catch (error) { message.value = error.message }
  finally { busy.value = false; await refresh() }
}
async function abandon(job) {
  if (!window.confirm('确认放弃此上传？系统仅在确认未登记且对象属于本次上传时尝试清理。')) return
  busy.value = true
  try { await request(`/uploads/${job.uploadId}/abandon`, { method: 'POST' }); message.value = '此上传已放弃，未删除已登记或复用的视频。' }
  catch (error) { message.value = error.message }
  finally { busy.value = false; await refresh() }
}
async function playback(video) {
  try { result.value = { ...video, ...await request(`/videos/${video.videoId}/playback`) }; message.value = '签名地址已获取，仅用于当前验证。' }
  catch (error) { message.value = error.message }
}
async function movePage(offset) { page.value += offset; await refresh() }
onMounted(refresh)
</script>

<template>
  <div class="page-container upload-page">
    <header><h1>视频理解</h1><p>上传 MP4 视频并保存到视频库。分析任务与草稿审核将在后续步骤接入。</p></header>
    <p v-if="message" class="notice" role="status">{{ message }}</p>
    <section class="panel upload-panel">
      <h2>视频上传</h2>
      <p>单文件上限 {{ config ? Math.floor(config.maxBytes / 1024 / 1024) : 100 }} MiB，时长不超过 60 分钟。重复文件仅提示，不重复上传或分析。</p>
      <p v-if="config && !config.ossConfigured" class="notice">OSS 密钥尚未配置，请在本机 backend/.env 填写后重启 Python 后端。</p>
      <form @submit.prevent="upload">
        <label>视频文件<input type="file" accept=".mp4,video/mp4" :disabled="busy" required @change="choose" /></label>
        <label>视频名称<input v-model="title" maxlength="200" :disabled="busy" required /></label>
        <button class="primary-button" type="submit" :disabled="busy || !file || !config?.ossConfigured">{{ busy ? '正在处理…' : '上传并保存' }}</button>
      </form>
      <div v-if="busy" role="status"><progress :value="progress" max="100"></progress><p>{{ phase }}</p></div>
    </section>
    <section v-if="result" class="panel upload-panel">
      <h2>{{ result.title }}</h2><p>视频 ID：{{ result.videoId }} · {{ formatDuration(result.durationMs) }}</p>
      <p v-if="result.expiresAt">访问地址有效期至 {{ new Date(result.expiresAt).toLocaleString() }}</p>
      <video v-if="result.playUrl" :key="result.playUrl" :src="result.playUrl" controls preload="metadata" @error="message = '播放地址不可用或已过期，可在视频列表重新获取。'"></video>
      <p v-else>{{ result.urlError }}</p>
    </section>
    <section class="panel upload-panel">
      <div class="section-title"><h2>待处理上传</h2><button class="secondary-button" :disabled="busy" @click="refresh">刷新</button></div>
      <p>OSS 已保存但登记失败时先恢复登记；结果未确认时不会自动重传或删除。</p>
      <p v-if="!pending.length">暂无待处理上传</p>
      <div v-for="job in pending" :key="job.uploadId" class="record"><div><strong>{{ job.title }}</strong><p>{{ pendingLabel(job.state) }} · {{ new Date(job.createdAt).toLocaleString() }}</p></div><div><button :disabled="busy" @click="recover(job)">恢复登记</button><button :disabled="busy" @click="abandon(job)">明确放弃</button></div></div>
    </section>
    <section class="panel upload-panel">
      <h2>已保存视频（含尚未审核的视频）</h2><p>这里只确认上传和登记成功，不代表已经正式审核发布。</p>
      <p v-if="!videos.length">暂无已保存视频</p>
      <div v-for="video in videos" :key="video.videoId" class="record"><div><strong>{{ video.title }}</strong><p>{{ formatDuration(video.durationMs) }} · {{ (video.sizeBytes / 1024 / 1024).toFixed(1) }} MiB</p></div><button :disabled="busy" @click="playback(video)">获取播放地址</button></div>
      <div class="pagination"><button :disabled="busy || page <= 1" @click="movePage(-1)">上一页</button><span>第 {{ page }} 页 · 共 {{ total }} 条</span><button :disabled="busy || page * 10 >= total" @click="movePage(1)">下一页</button></div>
    </section>
  </div>
</template>

<style scoped>
.upload-page header p,.upload-panel p{color:var(--muted);font-size:13px;line-height:1.8;margin:8px 0}.upload-panel{padding:24px;margin-top:20px}.upload-panel h2{font-size:17px}.upload-panel form{display:grid;gap:16px;margin:20px 0}.upload-panel label{display:grid;gap:8px;font-size:13px}.upload-panel input{max-width:100%;border:1px solid var(--line);border-radius:8px;padding:10px;background:white}.upload-panel form button{justify-self:start}.upload-panel video{width:100%;max-height:440px;background:#111;border-radius:8px;margin-top:12px}.notice{padding:12px;background:#fff7e7;border-radius:8px;line-height:1.8;margin-top:16px}.record{display:flex;justify-content:space-between;align-items:center;gap:14px;padding:16px 0;border-bottom:1px solid var(--line);overflow-wrap:anywhere}.record button,.pagination button{padding:8px 12px;background:white;border:1px solid var(--line);border-radius:6px;margin-left:6px}.section-title,.pagination{display:flex;justify-content:space-between;gap:12px;align-items:center}.pagination{margin-top:20px;font-size:12px}progress{width:100%}@media(max-width:600px){.record{align-items:flex-start;flex-direction:column}.upload-panel{padding:16px}}
</style>
