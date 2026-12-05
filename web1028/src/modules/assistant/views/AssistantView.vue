<script setup>
import { computed, nextTick, onBeforeUnmount, onMounted, ref, watch } from 'vue'
import { useRoute, useRouter } from 'vue-router'
import { fromStudentPage } from '../../student/learning/navigation.js'
import { sessionUser } from '../../../auth/session'
import AppIcon from '../../../components/AppIcon.vue'
import AnswerText from '../components/AnswerText.vue'
import { loadHistory, saveHistory, modelHistory } from '../history'
import { askAssistant } from '../api'
import { assistantPlaybackLocation } from '../playback.js'

const route = useRoute(), router = useRouter()
const expanded = ref(new Set())
const conversations = ref([]), activeId = ref(null), question = ref(''), busy = ref(false), notice = ref('')
const messagesPane = ref(null), input = ref(null)
const active = computed(() => conversations.value.find(c => c.id === activeId.value))
const sorted = computed(() => [...conversations.value].sort((a, b) => b.updated - a.updated))
let owner = null, controller = null, generation = 0
const id = () => globalThis.crypto?.randomUUID?.() || `${Date.now()}-${Math.random().toString(36).slice(2)}`
function persist() {
  try { saveHistory(localStorage, owner, conversations.value, activeId.value) }
  catch { notice.value = '浏览器未能保存对话记录，请检查可用空间或隐私设置。' }
}
watch(() => sessionUser.value?.id, userId => {
  generation++; controller?.abort(); busy.value = false; owner = userId; question.value = ''; notice.value = ''
  conversations.value = []; activeId.value = null
  try { const saved = loadHistory(localStorage, owner); conversations.value = saved.conversations; activeId.value = saved.activeId }
  catch { notice.value = '本地对话记录无法读取，可以新建对话继续。' }
}, { immediate: true })
function recommendations(message) {
  return expanded.value.has(message.id) ? message.recommendations : message.recommendations.slice(0, 2)
}
function toggleRecommendations(id) {
  if (expanded.value.has(id)) expanded.value.delete(id)
  else expanded.value.add(id)
}
function play(resource, messageId) {
  const target = assistantPlaybackLocation(resource)
  if (!target) return null
  const from = router.resolve({ path: route.path, query: { chat: activeId.value, message: messageId } }).fullPath
  return fromStudentPage(target, from)
}
onMounted(async () => {
  if (!conversations.value.some(chat => chat.id === route.query.chat)) return
  activeId.value = route.query.chat
  if (typeof route.query.message !== 'string') return
  expanded.value.add(route.query.message)
  await nextTick()
  const node = Array.from(messagesPane.value?.querySelectorAll('[data-message-id]') || [])
    .find(item => item.dataset.messageId === route.query.message)
  node?.scrollIntoView({ block: 'start' })
})
function scroll() { nextTick(() => { if (messagesPane.value) messagesPane.value.scrollTop = messagesPane.value.scrollHeight }) }
function newChat() { activeId.value = null; question.value = ''; persist(); nextTick(() => input.value?.focus()) }
function switchChat(chatId) { activeId.value = chatId; question.value = ''; persist(); scroll() }
function removeChat(chatId) {
  if (busy.value || !window.confirm('删除这段对话？删除后无法恢复。')) return
  conversations.value = conversations.value.filter(c => c.id !== chatId)
  if (activeId.value === chatId) activeId.value = conversations.value[0]?.id || null
  persist()
}
async function ask(chat) {
  const version = generation
  busy.value = true; notice.value = ''
  const userMessage = chat.messages.at(-1)
  const history = modelHistory(chat.messages.slice(0, -1))
  const pending = { id: id(), role: 'assistant', content: '', pending: true, recommendations: [] }
  chat.messages.push(pending); persist(); scroll()
  controller = new AbortController()
  try {
    const data = await askAssistant(userMessage.content, history, controller.signal)
    if (version !== generation) return
    Object.assign(pending, { content: data.answer, recommendations: data.recommendations, pending: false })
  } catch (error) {
    if (version !== generation) return
    Object.assign(pending, { content: error instanceof TypeError ? '连接中断，请检查服务后重试。' : error.message, pending: false, error: true })
  } finally {
    if (version === generation) { chat.updated = Date.now(); busy.value = false; persist(); scroll() }
  }
}
async function send() {
  const text = question.value.trim()
  if (busy.value || !owner || !text || text.length > 6000) return
  let chat = active.value
  if (!chat) { conversations.value.unshift({ id: id(), title: text.slice(0, 26), updated: Date.now(), messages: [] }); activeId.value = conversations.value[0].id; chat = active.value }
  chat.messages.push({ id: id(), role: 'user', content: text }); question.value = ''
  await ask(chat)
}
function retry(chat) { if (!busy.value) { chat.messages.pop(); ask(chat) } }
function onEnter(event) { if (!event.shiftKey && !event.isComposing) { event.preventDefault(); send() } }
async function copy(text) { try { await navigator.clipboard.writeText(text); notice.value = '回答已复制。' } catch { notice.value = '请选中回答文字手动复制。' } }
const time = ms => `${String(Math.floor((ms || 0) / 60000)).padStart(2, '0')}:${String(Math.floor((ms || 0) / 1000) % 60).padStart(2, '0')}`
onBeforeUnmount(() => { generation++; controller?.abort() })
</script>

<template>
  <div class="page-container assistant-page">
    <h1 class="sr-only">智能助手</h1>
    <div class="assistant-layout">
      <aside class="panel history-panel"><div class="history-heading"><h2>对话记录</h2><button class="secondary-button" :disabled="busy" @click="newChat">＋ 新对话</button></div>
        <nav aria-label="历史对话" class="history-list">
          <p v-if="!sorted.length" class="muted">你的学习对话将保存在这里。</p>
          <div v-for="chat in sorted" :key="chat.id" class="history-row">
            <button class="history-open control-row" :aria-pressed="activeId === chat.id" :disabled="busy" :title="chat.title" @click="switchChat(chat.id)"><AppIcon name="list" :size="15" /><span>{{ chat.title }}</span></button>
            <button type="button" class="delete-chat icon-button danger-button" :disabled="busy" :aria-label="`删除对话：${chat.title}`" @click="removeChat(chat.id)"><AppIcon name="trash" :size="15" /></button>
          </div>
        </nav>
        <p class="history-note">对话保存在当前浏览器中，仅在当前学生账号下显示。</p>
      </aside>
      <section class="panel chat-panel" aria-label="智能助手对话"><header class="chat-heading"><div class="assistant-mark"><AppIcon name="spark" :size="23" /></div><div><h2>{{ active?.title || '你的学习伙伴' }}</h2><p>专业知识解答 · 相关资源推荐</p></div></header>
        <div ref="messagesPane" class="messages-pane" aria-live="polite" :aria-busy="busy">
          <div v-if="!active?.messages.length" class="chat-welcome"><div class="welcome-spark"><AppIcon name="spark" :size="35" /></div><h2>从一个问题开始</h2><p>概念理解、解题思路或学习建议，都可以在这里交流。<br />我会结合知识库整理回答，并推荐相关学习片段。</p><button class="example-question secondary-button" @click="question = '如何用初等行变换求逆矩阵？推荐相关讲解。'; input?.focus()">试着问：如何用初等行变换求逆矩阵？ <AppIcon name="arrow" :size="16" /></button></div>
          <article v-for="(message, index) in active?.messages || []" :key="message.id || index" class="message" :class="message.role" :data-message-id="message.id"><div class="message-avatar"><AppIcon :name="message.role === 'assistant' ? 'spark' : 'user'" :size="18" /></div><div class="message-main"><span class="message-author">{{ message.role === 'user' ? '我' : '学习助手' }}</span><div class="message-bubble" :class="{ failed: message.error }"><p v-if="message.pending" class="waiting"><span class="waiting-dot"></span>正在理解问题、检索知识并整理回答，首次使用需要加载模型…</p><AnswerText v-else :text="message.content" /></div>
            <div v-if="message.recommendations?.length && !message.error" class="recommendations"><h3>相关学习资源 <span>{{ message.recommendations.length }}</span></h3><article v-for="resource in recommendations(message)" :key="resource.segment_id" class="resource-card"><div class="resource-heading"><span class="resource-icon"><AppIcon name="play" :size="17" /></span><h4>{{ resource.title }}</h4><span class="resource-duration">{{ time(resource.duration_ms) }}</span></div><div class="resource-tags"><span v-for="tag in resource.knowledge_points" :key="tag">{{ tag }}</span><span v-for="tag in resource.teaching_roles" :key="`role-${tag}`" class="role-tag">{{ tag }}</span></div><p>{{ resource.summary }}</p><p v-if="resource.reason" class="resource-reason">推荐理由：{{ resource.reason }}</p><footer><span>片段 {{ time(resource.start_ms) }} – {{ time(resource.end_ms) }}</span><router-link v-if="assistantPlaybackLocation(resource)" :to="play(resource, message.id)" class="resource-play secondary-button" :aria-label="`播放片段：${resource.title}`"><AppIcon name="play" :size="14" />播放片段</router-link><span v-else class="resource-play-unavailable">缺少有效片段编号</span><details><summary>资源信息</summary><p>视频：{{ resource.video_id || resource.vedio_id }}<br />片段：{{ resource.segment_id }}</p></details></footer></article><button v-if="message.recommendations.length > 2" type="button" class="tertiary-button" :aria-expanded="expanded.has(message.id)" @click="toggleRecommendations(message.id)">{{ expanded.has(message.id) ? '收起其余资源' : '查看全部 ' + message.recommendations.length + ' 项资源' }}</button></div>
            <button v-if="message.error && index === active.messages.length - 1" class="tertiary-button" :disabled="busy" @click="retry(active)">重新回答</button><button v-else-if="message.role === 'assistant' && !message.pending && !message.error" class="tertiary-button" @click="copy(message.content)">复制回答</button>
          </div></article>
        </div>
        <form class="composer" @submit.prevent="send"><p v-if="notice" role="status" class="notice">{{ notice }}</p><label for="assistant-question" class="sr-only">输入学习问题</label><div class="composer-box"><textarea id="assistant-question" ref="input" v-model="question" placeholder="输入你的学习问题，或继续追问…" maxlength="6000" rows="3" :disabled="busy" @keydown.enter="onEnter"></textarea><button class="primary-button" :disabled="busy || !question.trim()" type="submit"><AppIcon name="arrow" :size="16" />{{ busy ? '正在回答' : '发送' }}</button></div><div class="composer-hint"><span>Enter 发送 · Shift + Enter 换行</span><span>{{ question.length }} / 6000</span></div></form>
      </section>
    </div>
  </div>
</template>

<style scoped>
.history-row .delete-chat { width: 26px; height: 26px; }
.assistant-page{padding-top:16px;padding-bottom:16px}.assistant-layout{display:grid;grid-template-columns:235px minmax(0,1fr);gap:18px;height:calc(100dvh - 160px);min-height:360px}.history-panel{display:flex;flex-direction:column;overflow:hidden}.history-heading{display:flex;align-items:center;justify-content:space-between;padding:20px 16px;border-bottom:1px solid var(--line)}.history-heading h2{font-size:13px}.history-list{padding:12px 9px;flex:1;overflow:auto}.muted,.history-note{font-size:11px;color:var(--muted);line-height:1.9}.muted{padding:12px}.history-note{border-top:1px solid var(--line);padding:15px}.history-row{display:flex;align-items:center;border-radius:7px;margin-bottom:5px}.history-open{display:flex;gap:9px;align-items:center;flex:1;min-width:0;padding:12px 9px;background:none;border:0;text-align:left;font-size:12px;color:#70798e}.history-open span{overflow:hidden;text-overflow:ellipsis;white-space:nowrap}.delete-chat{font-size:19px}.chat-panel{display:flex;flex-direction:column;overflow:hidden}.chat-heading{display:flex;align-items:center;gap:11px;padding:18px 24px;border-bottom:1px solid var(--line)}.assistant-mark,.welcome-spark{display:grid;place-items:center;color:#847bd0;background:#f0edfc;border-radius:12px;width:42px;height:42px;flex-shrink:0}.chat-heading h2{font-size:14px;line-height:1.5;overflow-wrap:anywhere}.chat-heading p{font-size:10px;color:var(--muted);margin-top:4px}.messages-pane{flex:1;min-height:0;overflow:auto;padding:25px 28px;scroll-behavior:smooth}.chat-welcome{display:flex;align-items:center;justify-content:center;flex-direction:column;text-align:center;min-height:330px;height:100%;gap:16px}.welcome-spark{width:68px;height:68px;border-radius:21px}.chat-welcome h2{font-size:22px;font-weight:500}.chat-welcome p{font-size:12px;line-height:2;color:var(--muted)}.example-question{text-align:left;margin-top:5px}.message{display:flex;gap:11px;margin-bottom:28px}.message-avatar{display:grid;place-items:center;background:#eeebfa;color:#8d83d1;border-radius:9px;width:32px;height:32px;flex-shrink:0}.user .message-avatar{background:#edf3f8;color:#8096ae}.message-main{min-width:0;flex:1}.message-author{font-size:11px;color:#969eb0;display:block;margin:0 0 8px}.message-bubble{border:1px solid #eeedf5;background:#fcfcfe;border-radius:0 12px 12px;padding:15px 17px}.user .message-bubble{background:#f3f1fc;border-color:#f3f1fc}.message-bubble.failed{background:#fff7f8;border-color:#f1d9df}.waiting{font-size:12px;color:var(--muted);line-height:1.9}.waiting-dot{display:inline-block;width:7px;height:7px;border-radius:50%;background:#9b91db;margin-right:7px;animation:pulse 1.2s infinite}.recommendations{margin-top:18px}.recommendations h3{font-size:12px;font-weight:500;color:#777088;margin-bottom:10px}.recommendations h3>span{font-size:10px;border-radius:10px;padding:2px 6px;background:#eeeaf8}.resource-card{border:1px solid #e7e5f1;border-radius:10px;padding:15px 16px;margin-top:10px;background:#fff}.resource-heading{display:flex;gap:9px;align-items:center}.resource-icon{display:grid;place-items:center;color:#9086c7;background:#f3f0fb;width:30px;height:30px;border-radius:8px;flex-shrink:0}.resource-heading h4{font-size:13px;line-height:1.6;flex:1}.resource-duration{font-size:10px;color:var(--muted)}.resource-tags{display:flex;flex-wrap:wrap;gap:5px;margin:11px 0}.resource-tags>span{font-size:10px;padding:3px 7px;border-radius:5px;background:#f1eefb;color:#8a7fb3}.resource-tags>span.role-tag{background:#eef6f3;color:#739d91}.resource-card>p{font-size:12px;color:#9299a8;line-height:1.9}.resource-card>p.resource-reason{color:#7c7898;margin-top:7px}.resource-card footer{display:flex;justify-content:space-between;align-items:start;gap:10px;border-top:1px solid #f0eff5;margin-top:12px;padding-top:10px;font-size:10px;color:#a0a6b5}.resource-card details{text-align:right;overflow-wrap:anywhere;max-width:65%}.resource-card summary{cursor:pointer}.resource-card details p{margin-top:7px;line-height:1.8}.composer{padding:17px 24px 16px;border-top:1px solid var(--line);background:#fff}.composer-box{border:1px solid #dfdbea;border-radius:10px;padding:10px;display:flex;gap:10px;align-items:end}.composer-box:focus-within{border-color:#a69ad8;box-shadow:0 0 0 3px #a69ad810}.composer textarea{border:0;resize:vertical;min-height:65px;max-height:190px;flex:1;min-width:0;font:inherit;font-size:13px;color:var(--ink);padding:5px;background:transparent;line-height:1.8}.composer-hint{display:flex;justify-content:space-between;color:#a4a9b7;font-size:10px;margin-top:9px}.notice{font-size:12px;color:#977a52;margin-bottom:10px;line-height:1.7}.sr-only{position:absolute;clip:rect(0,0,0,0);width:1px;height:1px;overflow:hidden}button:disabled{opacity:.5;cursor:not-allowed}@keyframes pulse{50%{opacity:.35}}@media(max-width:1100px){.assistant-layout{grid-template-columns:190px minmax(0,1fr)}.messages-pane{padding:20px}.chat-heading,.composer{padding:16px}}@media(max-width:700px){.assistant-layout{display:flex;flex-direction:column;height:auto;min-height:0;max-height:none;gap:12px}.history-panel{max-height:180px}.history-list{display:flex;gap:5px;min-height:42px}.history-row{flex-shrink:0;max-width:230px}.history-note{display:none}.history-heading{padding:12px}.chat-panel{height:75dvh;min-height:520px}.messages-pane{padding:18px 12px}.message{gap:8px}.message-avatar{width:26px;height:26px}.message-bubble{padding:12px}.chat-welcome{min-height:260px}.chat-welcome h2{font-size:20px}.composer-hint{font-size:9px}.composer{padding:13px}}@media(prefers-reduced-motion:reduce){.waiting-dot{animation:none}.messages-pane{scroll-behavior:auto}}
</style>

<style scoped>
.resource-play{white-space:nowrap}.resource-play-unavailable{font-size:11px;color:var(--muted)}
</style>
