<script setup>
import { computed, onBeforeUnmount, onMounted, ref } from 'vue'
import { loadPathContext } from '../learning-plan/api.js'
import { playbackLocation } from '../playback/api.js'
import { formatTime } from '../playback/controller.js'

const context = ref(null), busy = ref(false), error = ref(''), selectedStage = ref('learn')
let requestVersion = 0
const resume = computed(() => context.value?.learningPosition)
const resumeLocation = computed(() => resume.value ? playbackLocation({ videoId: resume.value.videoId,
  source: resume.value.source, courseId: resume.value.courseId, chapterId: resume.value.chapterId, sectionId: resume.value.sectionId }) : '/student/player')
const stages = [
  { id: 'learn', title: '学习课程内容', badge: '待关联课程', description: '按教师设置的章与小节顺序学习，回到上次观看的位置。', fields: ['小节标题与学习顺序', '正式视频与片段入口', '播放位置与完成标记'] },
  { id: 'assess', title: '检查掌握情况', badge: '后续开放', description: '完成视频后，通过可用的测验了解掌握情况；没有测验时保持待评估。', fields: ['可用测验与作答入口', '最近一次已提交的成绩', '达标条件与评估状态'] },
  { id: 'review', title: '安排针对性复习', badge: '后续开放', description: '有评估依据后，再确定需要复习的内容，并说明安排原因。', fields: ['需复习的小节', '推荐理由与相关证据', '可执行的复习动作'] },
  { id: 'adjust', title: '更新学习安排', badge: '后续开放', description: '学习记录变化后提醒你，由你主动重新规划，并保留过去的版本。', fields: ['学情更新提醒', '新旧路径版本', '规划依据与执行过程'] },
]
const stage = computed(() => stages.find(item => item.id === selectedStage.value))
async function load() {
  const turn = ++requestVersion
  busy.value = true; error.value = ''; context.value = null
  try { const data = await loadPathContext(); if (turn === requestVersion) context.value = data }
  catch (failure) { if (turn === requestVersion) error.value = failure.message }
  finally { if (turn === requestVersion) busy.value = false }
}
onMounted(load)
onBeforeUnmount(() => { ++requestVersion })
</script>

<template>
  <div class="page-container path-page" :aria-busy="busy">
    <div class="page-heading"><div><p class="eyebrow">MY LEARNING PATH</p><h1>个性化学习路径</h1><p class="page-description">连接课程、学习记录与反馈，逐步明确下一步安排。</p></div><router-link to="/student/student-twin" class="secondary-button">查看我的画像</router-link></div>

    <section class="panel path-intro"><div><span class="phase-label">路径规划 · 准备中</span><h2>先接续学习，再逐步规划</h2><p>学习记录与续播已经可用。课程内容接入后，这里将按章节展示你的学习节点。</p></div><div class="readiness"><span><i class="available"></i>学习记录已接入</span><span><i></i>课程顺序待接入</span><span><i></i>测验与复习后续开放</span></div></section>

    <div class="context-line"><span v-if="busy" role="status">正在读取学习记录…</span><span v-else-if="context">已记录 {{ context.stats.videoCount }} 个视频 · 主动完成 {{ context.stats.completedVideoCount }} 个 · {{ context.stats.evidenceCount }} 条学习证据</span><span v-else>学习记录暂不可用</span><button class="text-button" @click="load" :disabled="busy">刷新学习记录</button></div>
    <p v-if="error" role="alert" class="context-error">{{ error }}</p>

    <div class="path-layout">
      <section class="panel course-path" aria-labelledby="course-path-title">
        <div class="section-heading"><h2 id="course-path-title">我的课程路径</h2><span class="quiet-badge">尚未生成</span></div>
        <div class="path-controls"><label>选择课程<select aria-label="选择课程" disabled aria-describedby="planning-unavailable"><option>等待可用课程</option></select></label><button class="primary-button" disabled aria-describedby="planning-unavailable">重新规划</button></div>
        <p id="planning-unavailable" class="helper">课程目录与路径生成尚未开放，暂时无法选择课程或重新规划。</p>
        <div class="path-empty"><div class="route-symbol" aria-hidden="true"><span></span><b></b><span></span><b></b><span></span></div><h3>还没有可展示的学习节点</h3><p>课程就绪后，将在这里展示待学习、待评估、需复习和已达标的节点，以及每一步的可用操作。</p><router-link to="/student/course-content" class="secondary-button">查看课程内容</router-link></div>
        <p class="path-note">观看时长和完成标记只说明学习过程；没有测验依据时，不判断是否薄弱或达标。</p>
      </section>

      <aside class="path-sidebar">
        <section class="panel next-step"><span class="eyebrow">CONTINUE LEARNING</span><h2>现在可以做什么</h2><template v-if="resume"><h3>{{ resume.title }}</h3><p>上次停在 {{ formatTime(resume.positionMs) }} / {{ formatTime(resume.videoDurationMs) }}</p><p>{{ resume.completed ? '已标记完成，可以回看巩固。' : '从已保存的位置继续观看。' }}</p><router-link :to="resumeLocation" class="primary-button">继续学习</router-link></template><template v-else><p>{{ busy ? '正在查找上次的位置。' : error ? '暂时读不到上次的位置，仍可通过资源编号打开视频。' : '还没有保存的播放位置，可以先打开教师提供的正式视频。' }}</p><router-link to="/student/player" class="primary-button">打开视频</router-link></template></section>
        <section class="panel version-card"><h2>版本与规划依据</h2><dl><div><dt>当前版本</dt><dd>未生成</dd></div><div><dt>历史版本</dt><dd>暂无</dd></div><div><dt>学习依据</dt><dd><router-link to="/student/student-twin">查看画像与证据 →</router-link></dd></div></dl><p>后续路径会说明节点安排的原因，并保留重新规划前的版本。</p></section>
      </aside>
    </div>

    <section class="panel future-flow" aria-labelledby="future-flow-title"><div class="section-heading"><h2 id="future-flow-title">后续学习流程</h2><span class="quiet-badge">功能预览</span></div><p class="helper">选择一个环节查看后续将提供的内容；以下不是你的个人学习节点或评估结果。</p>
      <div class="stage-layout"><div class="stage-list" role="group" aria-label="学习流程环节"><button v-for="(item, index) in stages" :key="item.id" class="stage-button" :class="{ selected: selectedStage === item.id }" :aria-pressed="selectedStage === item.id" aria-controls="path-stage-detail" @click="selectedStage = item.id"><span class="stage-number">0{{ index + 1 }}</span><span><strong>{{ item.title }}</strong><small>{{ item.badge }}</small></span><span class="stage-arrow" aria-hidden="true">→</span></button></div>
        <section id="path-stage-detail" class="stage-detail" aria-live="polite"><span class="eyebrow">环节详情 · 功能预览</span><h3>{{ stage.title }}</h3><p>{{ stage.description }}</p><ul><li v-for="field in stage.fields" :key="field">{{ field }}</li></ul><span class="detail-note">实际课程节点接入后，这里将展示对应的学习详情与操作。</span></section>
      </div>
    </section>
  </div>
</template>

<style scoped>
.path-intro{display:flex;justify-content:space-between;align-items:center;gap:28px;padding:28px 30px;background:linear-gradient(110deg,#f3f1ff,#fff 75%)}.phase-label{font-size:12px;color:var(--brand);font-weight:600}.path-intro h2{font-size:24px;margin:14px 0 10px}.path-page p{font-size:13px;line-height:1.8;color:var(--muted)}.path-intro p{margin-bottom:0;max-width:540px}.readiness{display:flex;flex-direction:column;gap:15px;flex-shrink:0;font-size:12px;color:var(--muted)}.readiness span{display:flex;align-items:center;gap:9px}.readiness i{width:7px;height:7px;border-radius:50%;background:#cbd2df}.readiness i.available{background:#3d9c7c}.context-line{display:flex;gap:14px;align-items:center;justify-content:space-between;margin:18px 0;font-size:12px;color:var(--muted)}.text-button{border:0;background:none;color:var(--brand);font:inherit;cursor:pointer;padding:6px}.context-error{padding:12px 16px;border:1px solid #ebd7ad;background:#fff9ed;border-radius:8px}.path-layout{display:grid;grid-template-columns:minmax(0,1fr) 310px;gap:20px;align-items:start}.course-path,.next-step,.version-card,.future-flow{padding:24px}.section-heading{display:flex;gap:12px;align-items:center;justify-content:space-between}.section-heading h2,.next-step h2,.version-card h2{font-size:17px;margin:0}.quiet-badge{font-size:11px;color:var(--muted);padding:5px 9px;border:1px solid var(--line);border-radius:20px}.path-controls{display:flex;gap:14px;align-items:flex-end;margin-top:24px}.path-controls label{display:flex;flex-direction:column;gap:8px;flex:1;min-width:0;font-size:12px;color:var(--muted)}.path-controls select{width:100%;padding:10px 12px;border:1px solid var(--line);border-radius:8px;min-height:40px;color:var(--muted);background:#f6f7fa;font:inherit}.path-controls button{flex-shrink:0}.path-page button:disabled,.path-page select:disabled{cursor:not-allowed;opacity:.55}.path-page button:focus-visible{outline:2px solid var(--brand);outline-offset:3px}.helper{margin:12px 0 0}.path-empty{padding:38px 22px;margin-top:22px;border:1px dashed #d6ddeb;border-radius:12px;text-align:center;background:#fbfcfe}.path-empty h3{font-size:17px;margin:18px 0 10px}.path-empty p{max-width:420px;margin:0 auto 20px}.route-symbol{display:flex;align-items:center;justify-content:center}.route-symbol span{width:14px;height:14px;border:3px solid #d7d3f8;border-radius:50%}.route-symbol span:first-child{border-color:var(--brand)}.route-symbol b{width:40px;border-top:2px dashed #d7d3f8}.path-note{border-top:1px solid var(--line);padding-top:16px;margin:20px 0 0}.path-sidebar{display:grid;gap:20px}.next-step h2{margin:12px 0 20px}.next-step h3{font-size:15px;line-height:1.7;overflow-wrap:anywhere}.next-step .primary-button{display:inline-flex;margin-top:8px}.version-card dl{margin:16px 0}.version-card dl>div{display:flex;justify-content:space-between;gap:12px;padding:11px 0;font-size:12px;border-bottom:1px solid var(--line)}.version-card dt{color:var(--muted)}.version-card dd{margin:0}.version-card p{margin-bottom:0}.future-flow{margin-top:22px}.stage-layout{display:grid;grid-template-columns:minmax(240px,1fr) minmax(0,1.25fr);gap:24px;margin-top:22px}.stage-list{display:flex;flex-direction:column;gap:10px}.stage-button{display:flex;gap:14px;align-items:center;width:100%;padding:16px;border:1px solid var(--line);border-radius:10px;background:white;color:var(--ink);text-align:left;cursor:pointer;font:inherit}.stage-button.selected{border-color:#b7aff3;background:#f4f2ff}.stage-number{font-size:12px;color:var(--brand);font-variant-numeric:tabular-nums}.stage-button strong{display:block;font-size:13px;font-weight:600}.stage-button small{display:block;font-size:11px;color:var(--muted);margin-top:7px}.stage-arrow{margin-left:auto;color:var(--muted)}.stage-detail{padding:26px;background:#f7f9fc;border-radius:12px;min-width:0}.stage-detail h3{font-size:19px;margin:18px 0 10px}.stage-detail ul{padding-left:18px;font-size:13px;line-height:2.3;color:var(--ink);margin:20px 0}.detail-note{display:block;border-top:1px solid var(--line);padding-top:18px;color:var(--muted);font-size:12px;line-height:1.8}@media(max-width:1150px){.path-layout{grid-template-columns:minmax(0,1fr)}.path-sidebar{grid-template-columns:repeat(2,minmax(0,1fr))}}@media(max-width:800px){.path-intro{align-items:flex-start;flex-direction:column}.readiness{flex-direction:row;flex-wrap:wrap}.stage-layout{grid-template-columns:1fr}}@media(max-width:600px){.path-sidebar{grid-template-columns:1fr}.path-controls,.context-line{align-items:flex-start;flex-direction:column}.path-controls label{width:100%}.path-intro,.course-path,.next-step,.version-card,.future-flow{padding:20px}}
</style>
