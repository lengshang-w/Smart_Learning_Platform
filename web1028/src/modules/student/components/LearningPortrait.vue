<script setup>
import { nextTick, onBeforeUnmount, onMounted, ref } from 'vue'
import { learningRequest } from '../learning/api.js'
import { formatTime } from '../playback/controller.js'
const props = defineProps({ studentId: { type: String, default: '' } })
const portrait = ref(null), evidence = ref(null), versions = ref([]), selected = ref(''), detail = ref(null)
const error = ref(''), busy = ref(false), page = ref(1), detailError = ref('')
const detailPanel = ref(null)
let loadVersion = 0, detailVersion = 0
const base = props.studentId ? `/api/teacher/students/${encodeURIComponent(props.studentId)}` : '/api/student'
const portraitPath = props.studentId ? `${base}/portrait` : `${base}/student-twin`
const labels = { heartbeat: '有效观看', checkpoint: '位置保存', complete: '主动完成' }
const date = value => new Date(value).toLocaleString('zh-CN', { hour12: false })
async function load() {
  const turn = ++loadVersion
  busy.value = true; error.value = ''
  try {
    const p = await learningRequest(portraitPath + (selected.value ? `?snapshotId=${encodeURIComponent(selected.value)}` : ''))
    const [e, h] = await Promise.all([learningRequest(`${base}/evidence?page=${page.value}&pageSize=10`), learningRequest(`${base}/portrait-history`)])
    if (turn !== loadVersion) return
    portrait.value = p; evidence.value = e; versions.value = h.items
  } catch (e) { if (turn === loadVersion) error.value = e.message }
  finally { if (turn === loadVersion) busy.value = false }
}
async function showDetail(id) {
  const turn = ++detailVersion
  detail.value = null; detailError.value = ''
  try { const value = await learningRequest(`${base}/evidence/${encodeURIComponent(id)}`); if (turn === detailVersion) detail.value = value }
  catch (e) { if (turn === detailVersion) detailError.value = e.message }
  if (turn === detailVersion) { await nextTick(); detailPanel.value?.scrollIntoView({ block: 'center' }); detailPanel.value?.focus({ preventScroll: true }) }
}
onBeforeUnmount(() => { ++loadVersion; ++detailVersion })
function changePage(step) { page.value += step; load() }
onMounted(load)
</script>

<template>
  <div class="portrait-content" :aria-busy="busy">
    <div class="portrait-toolbar"><label>画像版本 <select v-model="selected" @change="load"><option value="">当前画像</option><option v-for="v in versions" :key="v.snapshotId" :value="v.snapshotId">V{{ v.version }} · {{ date(v.computedAt) }}</option></select></label><button class="secondary-button" @click="load" :disabled="busy">刷新数据</button></div>
    <p v-if="busy" role="status">正在读取…</p><p v-if="error" role="alert" class="status-error">{{ error }}</p>
    <template v-if="portrait">
      <section class="panel profile-intro"><div><span class="eyebrow">LEARNING EVIDENCE</span><h2>让每一项判断都有依据</h2><p>{{ portrait.diagnosis.text }}</p></div><div class="risk"><span>学习风险</span><strong>暂无法判断</strong><small>{{ portrait.risk.reasons.join('；') }}</small></div></section>
      <p class="metadata">画像 V{{ portrait.version }} · 规则 {{ portrait.ruleVersion }} · 计算于 {{ date(portrait.computedAt) }} · 证据截至 {{ date(portrait.asOf) }}<span v-if="selected"> · 正在查看历史快照，下面的证据列表为最新记录。</span></p>
      <div class="dimension-grid"><section v-for="item in portrait.radar" :key="item.key" class="panel dimension" :data-dimension="item.key"><h3>{{ item.label }}</h3><strong>{{ item.ready ? item.value.toFixed(2) : '数据不足' }}<small v-if="item.ready"> / 100</small></strong><div v-if="item.ready" class="score-track"><span :style="{ width: `${item.value}%` }"></span></div><p>{{ item.reason || '根据有效学习区间确定性计算' }}</p><p v-if="item.key === 'engagement'">近 {{ item.windowDays }} 天 · 每日目标 {{ item.targetMinutes ?? '未配置' }} 分钟</p><button v-if="item.evidenceRefs.length" class="text-link" @click="showDetail(item.evidenceRefs.at(-1))">查看相关证据</button></section></div>
      <section class="panel trend"><h2>近 30 天学习轨迹</h2><p>柱高表示有效观看分钟；掌握度缺失保留为空，不补零。</p><div class="day-chart" aria-label="每日学习时长图"><div v-for="day in portrait.trend" :key="day.date" :title="`${day.date}：${(day.studyDurationMs / 60000).toFixed(2)} 分钟`"><span :style="{ height: `${day.studyDurationMs ? Math.max(3, day.studyDurationMs / Math.max(...portrait.trend.map(d => d.studyDurationMs), 1) * 100) : 0}%` }"></span></div></div><div class="chart-axis"><span>{{ portrait.trend[0].date }}</span><span>{{ portrait.trend.at(-1).date }}</span></div><details><summary>查看每日数值</summary><div class="table-scroll"><table><thead><tr><th>日期</th><th>有效分钟</th><th>掌握度</th></tr></thead><tbody><tr v-for="day in portrait.trend" :key="day.date"><td>{{ day.date }}</td><td>{{ (day.studyDurationMs / 60000).toFixed(2) }}</td><td>{{ day.mastery === null ? '缺少证据' : `${(day.mastery * 100).toFixed(1)}%` }}</td></tr></tbody></table></div></details></section>
      <section class="panel points"><h2>知识点与待验证项</h2><p v-if="!portrait.points.length">暂无可计算的正式知识点。待课程知识点映射和完成证据接入后生成。</p><div v-for="point in portrait.points" :key="point.pointId" class="point"><strong>{{ point.name }}</strong><p>公式值 {{ (point.mastery * 100).toFixed(1) }}% · {{ point.evidenceCount }} 条有效证据 · {{ point.reason }}</p><button class="text-link" @click="showDetail(point.evidenceRefs[0])">查看完成依据</button></div><p>优势与薄弱项需满足证据数量门槛；当前仅显示待验证项。</p></section>
      <section class="panel evidence"><div class="section-heading"><h2>学习证据</h2><span v-if="evidence">{{ evidence.total }} 条</span></div><p>观看区间、位置保存和主动完成分别记录；重叠区间合并后才计入总时长。</p><div class="table-scroll"><table v-if="evidence?.items.length"><thead><tr><th>行为 / 视频</th><th>发生时间</th><th>位置</th><th>本条有效时长</th><th>详情</th></tr></thead><tbody><tr v-for="item in evidence.items" :key="item.eventId"><td><strong>{{ labels[item.kind] }}</strong><p>{{ item.title }}</p></td><td>{{ date(item.occurredAt) }}</td><td>{{ formatTime(item.positionMs) }}</td><td>{{ (item.observedDurationMs / 1000).toFixed(1) }} 秒</td><td><button class="text-link" @click="showDetail(item.eventId)">查看证据</button></td></tr></tbody></table><p v-else>暂无学习证据。实际播放正式视频后，这里会显示记录。</p></div><div v-if="evidence" class="pagination"><button class="secondary-button" :disabled="page <= 1 || busy" @click="changePage(-1)">上一页</button><span>第 {{ page }} 页</span><button class="secondary-button" :disabled="page * 10 >= evidence.total || busy" @click="changePage(1)">下一页</button></div></section>
      <p class="metadata">{{ portrait.limitations.join(' · ') }}</p>
    </template>
    <section v-if="detail || detailError" ref="detailPanel" class="panel evidence-detail" aria-label="证据详情" tabindex="-1"><div class="section-heading"><h2>证据详情</h2><button class="secondary-button" @click="detail = null; detailError = ''">关闭详情</button></div><p v-if="detailError" role="alert">{{ detailError }}</p><template v-if="detail"><dl><dt>事件编号</dt><dd>{{ detail.eventId }}</dd><dt>视频 / 行为</dt><dd>{{ detail.title }} · {{ labels[detail.kind] }}</dd><dt>位置 / 来源</dt><dd>{{ detail.positionMs }} ms · {{ detail.source === 'course' ? '已确认的课程绑定' : '独立视频学习' }}</dd><dt>发生 / 接收时间</dt><dd>{{ date(detail.occurredAt) }} / {{ date(detail.receivedAt) }}</dd><dt>是否形成首次完成事实</dt><dd>{{ detail.completionFact ? '是' : '否' }}</dd><dt>有效观看区间</dt><dd><p v-for="(r, i) in detail.activeRanges" :key="i">{{ date(r.startAt) }} — {{ date(r.endAt) }}</p><span v-if="!detail.activeRanges.length">无，位置保存或完成标记不增加时长。</span></dd></dl><p>{{ detail.note }}</p></template></section>
  </div>
</template>

<style scoped>
.text-link{border:0;background:transparent;padding:0;color:var(--brand);font:inherit;font-size:12px;cursor:pointer;text-decoration:underline;text-underline-offset:3px}.portrait-toolbar,.section-heading,.pagination{display:flex;align-items:center;justify-content:space-between;gap:12px}.portrait-toolbar{margin-bottom:20px;flex-wrap:wrap}.portrait-toolbar label{font-size:13px}.portrait-toolbar select{padding:8px;border:1px solid var(--line);border-radius:8px;max-width:100%;background:white;color:var(--ink)}.profile-intro{padding:28px;display:flex;gap:30px;justify-content:space-between}.profile-intro h2{font-size:22px}.portrait-content p{font-size:13px;line-height:1.8;color:var(--muted)}.risk{flex-shrink:0;display:flex;flex-direction:column;gap:10px;padding-left:24px;border-left:1px solid var(--line)}.risk span,.risk small{font-size:12px;color:var(--muted)}.risk strong{font-size:18px}.metadata{margin:14px 0 22px;overflow-wrap:anywhere}.dimension-grid{display:grid;grid-template-columns:repeat(5,minmax(0,1fr));gap:12px}.dimension{padding:20px}.dimension h3{font-size:14px;font-weight:500;margin:0 0 18px}.dimension strong{font-size:22px}.dimension small{font-size:11px;font-weight:400;color:var(--muted)}.score-track{height:5px;background:#eef0f4;margin-top:14px;border-radius:6px;overflow:hidden}.score-track span{display:block;height:100%;background:var(--brand)}.trend,.points,.evidence,.evidence-detail{padding:24px;margin-top:22px}.portrait-content h2{font-size:18px;margin-top:0}.day-chart{display:flex;gap:5px;height:120px;border-bottom:1px solid var(--line);margin-top:26px}.day-chart>div{flex:1;display:flex;align-items:flex-end;background:#f7f9fb}.day-chart span{width:100%;background:#728eed;border-radius:3px 3px 0 0}.chart-axis{display:flex;justify-content:space-between;font-size:11px;color:var(--muted);margin:8px 0 20px}.point{border-top:1px solid var(--line);padding:16px 0}.table-scroll{overflow:auto}table{width:100%;border-collapse:collapse;font-size:12px;min-width:560px}th,td{text-align:left;border-bottom:1px solid var(--line);padding:14px 10px;vertical-align:top}th{color:var(--muted);font-weight:500}td p{margin:4px 0 0}.pagination{justify-content:flex-end;font-size:12px;margin-top:18px}summary{cursor:pointer;font-size:13px}.evidence-detail{border:2px solid #aebce5;overflow-wrap:anywhere}.evidence-detail dt{font-size:12px;color:var(--muted);margin-top:18px}.evidence-detail dd{font-size:13px;margin:8px 0;line-height:1.7}.status-error{padding:16px;background:#fff1e5}@media(max-width:1250px){.dimension-grid{grid-template-columns:repeat(3,minmax(0,1fr))}}@media(max-width:850px){.dimension-grid{grid-template-columns:repeat(2,minmax(0,1fr))}.profile-intro{flex-direction:column}.risk{border-left:0;border-top:1px solid var(--line);padding:16px 0 0}}@media(max-width:500px){.dimension-grid{grid-template-columns:1fr}}
</style>
