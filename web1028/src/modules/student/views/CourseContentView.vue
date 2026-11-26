<script setup>
import { onMounted, ref } from 'vue'
import { useRouter, useRoute } from 'vue-router'
import { teachingRequest } from '../../teaching/api.js'
import { playbackLocation } from '../playback/api.js'
import { formatTime } from '../playback/controller.js'
import { downloadDocument, formatBytes } from '../../resources/documents.js'

const router = useRouter()
const route = useRoute()
const courses = ref([]), courseId = ref(''), tree = ref(null)
const downloadingDocument = ref(''), documentError = ref('')
async function downloadPdf(section, item) {
  downloadingDocument.value = item.documentId; documentError.value = ''
  try { await downloadDocument(`/api/student/courses/${encodeURIComponent(tree.value.courseId)}/sections/${encodeURIComponent(section.sectionId)}/documents/${encodeURIComponent(item.documentId)}/download`) }
  catch (caught) { documentError.value = caught.message }
  finally { downloadingDocument.value = '' }
}
courseId.value = typeof route.query.courseId === 'string' ? route.query.courseId : ''
const scopeNotice=ref(''), previousScopes=new Map()
const loading = ref(false), error = ref('')
const catalog=ref([]), progress=ref(null), applying=ref(false)
const quizzes=ref([]), quizError=ref(''), quizBusy=ref(false), startKeys=new Map()
async function beginQuiz(quiz){
 if(quizBusy.value)return
 quizBusy.value=true;quizError.value=''
 try{
  if(!startKeys.has(quiz.quizId))startKeys.set(quiz.quizId,crypto.randomUUID())
  const result=await teachingRequest(`/api/student/quizzes/${encodeURIComponent(quiz.quizId)}/attempts`,{method:'POST',body:{requestKey:startKeys.get(quiz.quizId)}})
  startKeys.delete(quiz.quizId)
  await router.push({path:'/student/quiz',query:{attemptId:result.attemptId}})
 }catch(e){quizError.value=e.message}finally{quizBusy.value=false}
}
const requestLabels={pending:'待教师审核',rejected:'申请已拒绝，可重新申请',approved:'历史申请已通过',cancelled:'申请已撤回'}
function membershipLabel(course){
 if(course.membership==='joined')return course.status==='published'?'已加入':'已加入 · 暂未开放学习'
 if(course.requestStatus==='pending')return requestLabels.pending
 return {left:'已退出，可重新申请',removed:'已被移除，可重新申请'}[course.memberStatus] || requestLabels[course.requestStatus] || '尚未加入'
}
async function leaveOrCancel(course,leave=false){
 if(leave && !window.confirm('确定退出课程？学习记录会保留，重新加入需要教师批准。'))return
 applying.value=true;error.value=''
 try{
  const base=`/api/student/courses/${encodeURIComponent(course.courseId)}`
  await teachingRequest(leave?`${base}/leave`:`${base}/join-requests/${encodeURIComponent(course.requestId)}/cancel`,{method:'POST',...(leave?{body:{revision:course.membershipRevision}}:{})});await load()
 }catch(e){error.value=e.message}finally{applying.value=false}
}
async function apply(course) {
  applying.value=true; error.value=''
  try { await teachingRequest(`/api/student/courses/${encodeURIComponent(course.courseId)}/join-requests`,{method:'POST'}); await load() }
  catch(e){error.value=e.message} finally{applying.value=false}
}
function completed(section, video){return progress.value?.completedItems?.some(i=>i.sectionId===section.sectionId && i.videoId===video.videoId)}
let requestVersion = 0
async function loadTree() {
  const version = ++requestVersion
  documentError.value = ''
  tree.value = null; progress.value=null; quizzes.value=[];quizError.value='';error.value = ''; loading.value = true
  try {
    if (courseId.value) {
      const current=courses.value.find(c=>c.courseId===courseId.value)
      if(current?.status!=='published') return
      const [result,stat,tests] = await Promise.all([teachingRequest(`/api/student/courses/${encodeURIComponent(courseId.value)}/tree`),teachingRequest(`/api/student/courses/${encodeURIComponent(courseId.value)}/progress`),teachingRequest(`/api/student/courses/${encodeURIComponent(courseId.value)}/quizzes`).catch(e=>({items:[],error:e.message}))])
      if (version === requestVersion) {
        tree.value = result;progress.value=stat
        quizzes.value=tests.items;quizError.value=tests.error || ''
        scopeNotice.value=previousScopes.has(courseId.value) && previousScopes.get(courseId.value)!==stat.scopeRevision ? '课程安排或可用资源已变化，进度已重新计算。' : ''
        previousScopes.set(courseId.value,stat.scopeRevision)
      }
    }
  } catch (e) { if (version === requestVersion) error.value = e.message }
  finally { if (version === requestVersion) loading.value = false }
}
async function load() {
  loading.value = true; error.value = ''
  try {
    const [result,discovery] = await Promise.all([teachingRequest('/api/student/courses'),teachingRequest('/api/student/course-catalog')])
    courses.value = result.items
    catalog.value=discovery.items
    if (!courses.value.some(c => c.courseId === courseId.value)) courseId.value = courses.value[0]?.courseId || ''
    await loadTree()
  } catch (e) { error.value = e.message; loading.value = false }
}
function openVideo(chapter, section, video) {
  router.push(playbackLocation({ videoId: video.videoId, source: 'course', courseId: tree.value.courseId,
    chapterId: chapter.chapterId, sectionId: section.sectionId }))
}
onMounted(load)
</script>

<template>
  <div class="page-container course-content-page">
    <div class="page-heading"><div><p class="eyebrow">STUDENT WORKSPACE</p><h1>我的课程</h1><p class="page-description">加入课程后，按章和小节学习。教师审核通过后点击刷新查看。</p></div></div>
    <section class="panel discovery"><h2>发现课程与加入申请</h2><p v-if="!catalog.length">暂无可申请的已发布课程。</p><article v-for="course in catalog" :key="course.courseId"><div><strong>{{ course.name }}</strong><p>{{ course.teacher || '授课教师待填写' }} · {{ membershipLabel(course) }}</p></div><div class="membership-actions"><button v-if="course.membership==='joined'" class="secondary-button" :disabled="applying" @click="leaveOrCancel(course,true)">退出课程</button><template v-else-if="course.requestStatus==='pending'"><button class="secondary-button" disabled>等待审核</button><button class="secondary-button" :disabled="applying" @click="leaveOrCancel(course)">撤回申请</button></template><button v-else class="secondary-button" :disabled="applying || course.status!=='published'" @click="apply(course)">{{ course.status==='published'?'申请加入':'暂未开放申请' }}</button></div></article></section>
    <section class="panel course-selector"><label>当前课程<select v-model="courseId" :disabled="loading || !courses.length" @change="loadTree"><option v-if="!courses.length" value="">暂无已发布课程</option><option v-for="course in courses" :key="course.courseId" :value="course.courseId">{{ course.name }}</option></select></label><button class="secondary-button" :disabled="loading" @click="load">刷新</button></section>
    <div v-if="error" class="panel course-state" role="alert"><p>{{ error }}</p><button class="secondary-button" @click="load">重试</button></div>
    <p v-else-if="loading" class="course-state" role="status">正在加载课程目录…</p>
    <section v-else-if="tree" class="panel course-catalog">
      <p v-if="progress">本课程有效学习 {{ (progress.studyDurationMs/60000).toFixed(1) }} 分钟 · 必学完成 {{ progress.completion.ready ? (progress.completion.value*100).toFixed(1)+'%' : progress.completion.reason }}</p>
      <p v-if="progress?.quiz">本课程测验表现 {{ progress.quiz.ready ? (progress.quiz.value * 100).toFixed(1) + '%' : progress.quiz.reason }}</p>
      <section v-if="progress" class="course-progress" aria-label="我的课程完成率">
        <strong v-if="progress.completion.ready">已完成 {{ progress.completedRequiredItems }} / {{ progress.requiredItemCount }} 项必学视频</strong>
        <progress v-if="progress.completion.ready" :value="progress.completedRequiredItems" :max="progress.requiredItemCount" aria-label="必学视频进度"></progress>
        <p>以主动标记完成为依据（有效观看需达到片长的 80%）；选学视频与测验不计入。按当前课程安排计算，安排变化后比例可能变化。</p>
        <p>课程版本 V{{ progress.courseVersion }} · 统计于 {{ new Date(progress.computedAt).toLocaleString('zh-CN') }}</p>
        <p v-if="progress.excludedRequiredCount">{{ progress.excludedRequiredCount }} 项因资源未发布或绑定失效，暂不计入分子和分母。</p>
        <p v-if="scopeNotice" role="status">{{ scopeNotice }}</p>
        <details v-if="progress.pendingItems.length"><summary>待完成必学视频（{{ progress.pendingItems.length }}）</summary><button v-for="item in progress.pendingItems" :key="item.sectionId+':'+item.videoId" class="video-resource" @click="openVideo({chapterId:item.chapterId},{sectionId:item.sectionId},item)">{{ item.sectionTitle }} · {{ item.title }} → 开始学习</button></details>
        <p v-else-if="progress.completion.ready">当前全部必学项已完成。</p>
      </section>
      <header class="catalog-heading"><h2>{{ tree.name }}</h2><p v-if="tree.teacher">授课教师：{{ tree.teacher }}</p></header>
      <p v-if="quizError" role="alert">测验：{{quizError}} <button @click="loadTree">重新读取</button></p>
      <p v-if="documentError" role="alert" class="document-error">{{ documentError }}</p>
      <p v-if="!tree.chapters.length" class="course-state">课程目录尚未配置。</p>
      <details v-for="chapter in tree.chapters" :key="`${tree.courseId}-${chapter.chapterId}`" class="chapter-card">
        <summary><strong>{{ chapter.title }}</strong><span class="chapter-chevron" aria-hidden="true">⌄</span></summary>
        <div class="chapter-content"><p v-if="!chapter.sections.length" class="course-state">本章暂无已发布小节。</p>
          <article v-for="section in chapter.sections" :key="section.sectionId" class="lesson-card">
            <h3>{{ section.title }}</h3><div class="lesson-resources"><p v-if="!section.videos.length" class="empty-resources">本小节暂未配置视频。</p>
              <button v-for="video in section.videos" :key="video.videoId" class="video-resource" @click="openVideo(chapter, section, video)"><span class="video-badge">{{ completed(section,video)?'已完成':'视频' }}</span><span class="video-title">{{ video.title }}</span><span v-if="video.required" class="required-label">必学</span><span class="video-duration">{{ formatTime(video.durationMs) }}</span></button>
              <section v-if="section.documents?.length" class="student-documents" aria-label="小节文档"><h4>文档资料</h4><div v-for="item in section.documents" :key="item.documentId" class="student-document"><div><strong>{{ item.title }}</strong><small>{{ formatBytes(item.sizeBytes) }}</small></div><button class="secondary-button" :disabled="!!downloadingDocument" :aria-label="`下载文档：${item.title}`" @click="downloadPdf(section,item)">{{ downloadingDocument === item.documentId ? '获取中…' : '下载' }}</button></div></section>
              <section v-for="quiz in quizzes.filter(q=>q.sectionId===section.sectionId)" :key="quiz.quizId" class="section-quiz" aria-label="小节测验">
                <h4>{{quiz.title}}</h4><p>{{quiz.questionCount}} 题 · 满分 {{quiz.totalMaxScore}} · 测验不计入必学视频完成率</p>
                <button class="secondary-button" :disabled="quizBusy || !quiz.ready" @click="beginQuiz(quiz)">{{quiz.resumable?'继续作答':!quiz.questionCount?'教师尚未配置题目':!quiz.ready?'需先完成本小节视频':quiz.attempts.some(a=>a.status==='submitted')?'再次作答':'开始测验'}}</button>
                <p v-if="quiz.unlock && !quiz.resumable">本小节视频已完成 {{quiz.unlock.completedVideos}} / {{quiz.unlock.videoCount}}<span v-if="!quiz.unlock.unlocked">，请完成上方未完成的视频后再开始测验。</span></p><p v-if="quiz.resumable">本次作答沿用开始时的解锁条件，后来新增视频不影响继续作答。</p>
                <details v-if="quiz.attempts.length"><summary>作答记录（{{quiz.attempts.length}}）</summary><p v-for="record in quiz.attempts" :key="record.attemptId"><router-link v-if="record.status==='submitted' || record.validity==='valid'" :to="{path:'/student/quiz',query:{attemptId:record.attemptId}}">{{record.status==='submitted'?`查看结果：${record.totalScore} / ${record.totalMaxScore}`:'继续未提交作答'}}</router-link><span v-else>旧成员关系下未提交作答，已失效</span> · {{new Date(record.submittedAt || record.startedAt).toLocaleString('zh-CN')}}</p></details>
              </section>
              <p v-if="!quizError && !quizzes.some(q=>q.sectionId===section.sectionId)" class="empty-resources">本小节暂未配置测验。</p>
            </div>
          </article>
        </div>
      </details>
    </section>
    <div v-else class="panel course-state"><h2>暂无可学习的已加入课程</h2><p>请先申请加入，或等待教师重新发布当前课程。</p></div>
  </div>
</template>

<style scoped>
.student-documents{padding:12px 0;border-top:1px solid var(--line);margin-top:12px}.student-documents h4{font-size:14px;font-weight:500}.student-document{display:flex;align-items:center;justify-content:space-between;gap:12px;padding:12px 0}.student-document>div{min-width:0;display:grid;gap:6px}.student-document strong{font-size:14px;font-weight:400;overflow-wrap:anywhere}.student-document small{font-size:12px;color:var(--muted)}.document-error{color:#a22;font-size:13px}
.section-quiz{border-top:1px solid var(--line);padding:16px 0}.section-quiz h4{margin:6px 0}.section-quiz p,.section-quiz summary{font-size:13px;color:var(--muted);line-height:1.8}.section-quiz details{margin-top:16px}.section-quiz a{overflow-wrap:anywhere}
.course-progress{padding:18px;background:#f3f6fc;border-radius:12px;margin-bottom:20px}.course-progress progress{display:block;width:100%;height:14px;margin:12px 0;accent-color:var(--brand)}.course-progress p{font-size:12px;color:var(--muted);line-height:1.8}.course-progress summary{cursor:pointer}
.discovery{padding:24px;margin-bottom:20px}.discovery article{display:flex;justify-content:space-between;gap:16px;align-items:center;border-top:1px solid var(--line);padding:16px 0}.discovery p{font-size:13px;color:var(--muted)}
.course-selector{display:flex;align-items:end;gap:16px;padding:20px 24px;margin-bottom:20px}.course-selector label{display:grid;gap:8px;font-size:13px;flex:1;max-width:460px}.course-selector select{padding:10px 12px;border:1px solid var(--line);border-radius:8px;background:var(--surface,#fff);font:inherit;color:var(--ink);width:100%}.course-catalog{padding:28px}.catalog-heading{margin-bottom:24px}.catalog-heading h2{font-size:21px;margin:0 0 8px}.catalog-heading p{color:var(--muted);font-size:13px}.chapter-card{background:#f3f6f6;border-radius:18px;margin:14px 0;overflow:hidden}.chapter-card summary{list-style:none;cursor:pointer;display:flex;justify-content:space-between;align-items:center;padding:22px 24px;gap:16px;line-height:1.6}.chapter-card summary::-webkit-details-marker{display:none}.chapter-chevron{font-size:22px;color:#889396;transition:transform .15s}.chapter-card[open] .chapter-chevron{transform:rotate(180deg)}.chapter-content{padding:0 14px 14px}.lesson-card{background:#fff;border-radius:18px;padding:20px 24px;margin-bottom:12px}.lesson-card:last-child{margin-bottom:0}.lesson-card h3{font-size:15px;font-weight:500;margin:0;padding-bottom:18px;border-bottom:1px solid var(--line);line-height:1.6}.lesson-resources{padding-top:8px}.video-resource{border:0;background:transparent;display:flex;align-items:center;gap:12px;padding:14px 0;width:100%;text-align:left;font:inherit;color:var(--ink);cursor:pointer;border-radius:6px}.video-resource:hover{background:#f0f7ff}.video-badge{padding:4px 10px;border-radius:14px;background:#e6faf4;color:#169f7b;font-size:12px;flex-shrink:0}.video-title{font-size:14px;line-height:1.6;overflow-wrap:anywhere}.required-label{font-size:11px;color:#169f7b;flex-shrink:0}.video-duration{margin-left:auto;font-size:12px;color:var(--muted);flex-shrink:0}.course-state{padding:24px;text-align:center;color:var(--muted);line-height:1.8}.course-state h2{font-size:18px;color:var(--ink)}.empty-resources{font-size:13px;color:var(--muted)}@media(max-width:640px){.course-catalog{padding:14px}.chapter-card summary{padding:18px 16px}.lesson-card{padding:18px 14px}.video-resource{gap:8px;flex-wrap:wrap}.course-selector{padding:16px}}
</style>
