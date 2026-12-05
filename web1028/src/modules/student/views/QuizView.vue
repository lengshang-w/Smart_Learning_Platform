<script setup>
import { computed, onBeforeUnmount, ref, watch } from 'vue'
import { useRoute, useRouter } from 'vue-router'
import { sessionUser } from '../../../auth/session.js'
import { createQuizActivity } from '../learning/quiz-activity.js'
import { learningRequest } from '../learning/api.js'
import { courseLocation, studentReturn } from '../learning/navigation.js'
const route=useRoute(), router=useRouter()
const attempt=ref(null), answers=ref({}), busy=ref(false), error=ref(''), note=ref(''), pending=ref(false)
let alive=true, turn=0
const activityError=ref('')
const activity=createQuizActivity({request:learningRequest,document,report:message=>{if(alive)activityError.value=message}})
const activityEvents=['pointerdown','keydown','scroll']
const pulse=()=>activity.pulse()
for(const event of activityEvents)window.addEventListener(event,activity.interact,{passive:true})
document.addEventListener('visibilitychange',pulse)
window.addEventListener('blur',pulse)
window.addEventListener('focus',pulse)
const activityTimer=setInterval(pulse,15000)
const back = computed(() => studentReturn(route.query.from, courseLocation(attempt.value?.paper.courseId, attempt.value?.paper.sectionId)))
const submitted=computed(()=>attempt.value?.status==='submitted')
const answered=computed(()=>Object.values(answers.value).filter(v=>v.length).length)
const key=()=>`quiz-draft-v1:${sessionUser.value?.id}:${attempt.value?.attemptId}`
function packet(){return {revision:attempt.value.revision,answers:attempt.value.paper.items.map(q=>({questionId:q.questionId,selectedOptionIds:answers.value[q.questionId] || []}))}}
function retain(){
  if(!attempt.value || submitted.value)return
  try{sessionStorage.setItem(key(),JSON.stringify({...packet(),pending:pending.value})); note.value='答案已暂存在本标签页；可点击“保存作答”同步到服务器。'}
  catch{note.value='浏览器暂存不可用，请点击“保存作答”同步到服务器。'}
}
function accept(result,restore=false){
  attempt.value=result
  answers.value=Object.fromEntries(result.answers.map(a=>[a.question_id,a.answer.selected_option_ids]))
  pending.value=false
  if(result.status==='submitted'){activity.stop();try{sessionStorage.removeItem(key())}catch{};return}
  activity.start(result.attemptId)
  if(restore){
    try{
      const draft=JSON.parse(sessionStorage.getItem(key()) || 'null')
      if(draft?.revision===result.revision){answers.value=Object.fromEntries(draft.answers.map(a=>[a.questionId,a.selectedOptionIds]));pending.value=Boolean(draft.pending);note.value='已恢复本标签页暂存答案。'}
      else if(draft)note.value='服务器版本已更新，当前显示服务器答案；旧版本暂存仍保留在本标签页。'
    }catch{note.value='未能读取浏览器暂存，当前显示服务器已保存答案。'}
  }
}
async function load(){
  activity.stop()
  const version=++turn; busy.value=true;error.value='';note.value='';attempt.value=null
  try{
    if(typeof route.query.attemptId!=='string')throw new Error('请从“我的课程”的小节测验入口进入。')
    const result=await learningRequest(`/api/student/quiz-attempts/${encodeURIComponent(route.query.attemptId)}`)
    if(alive && version===turn)accept(result,true)
  }catch(e){if(alive && version===turn)error.value=e.message}
  finally{if(alive && version===turn)busy.value=false}
}
async function write(submit=false){
  if(busy.value || !attempt.value)return
  if(submit && !pending.value && !window.confirm(`已作答 ${answered.value}/${attempt.value.paper.items.length} 题。未作答题按 0 分计，确定提交？`))return
  busy.value=true;error.value=''
  const payload=packet()
  if(submit)pending.value=true
  retain()
  try{
    const path=`/api/student/quiz-attempts/${encodeURIComponent(attempt.value.attemptId)}`
    if(submit)await activity.pulse()
    const result=submit ? await learningRequest(`${path}/submit`,payload) : await learningRequest(`${path}/answers`,payload,{method:'PUT'})
    if(!alive)return
    accept(result)
    if(!submit){retain();note.value='作答已保存到服务器。'}
  }catch(e){
    if(!alive)return
    error.value=e.message
    // A lost response may follow a successful commit. Read back before permitting edits.
    if(submit){
      try{const result=await learningRequest(`/api/student/quiz-attempts/${encodeURIComponent(attempt.value.attemptId)}`);if(alive && result.status==='submitted'){accept(result);error.value=''}}catch{}
    }
    if(e.status===409 && alive)error.value+='；请重新读取服务器记录。'
  }finally{if(alive)busy.value=false}
}
async function retake(){
  if(busy.value)return
  busy.value=true;error.value=''
  try{const result=await learningRequest(`/api/student/quizzes/${encodeURIComponent(attempt.value.quizId)}/attempts`,{requestKey:crypto.randomUUID()});await router.replace({path:'/student/quiz',query:{...route.query,attemptId:result.attemptId}})}
  catch(e){error.value=e.message}finally{busy.value=false}
}
watch(()=>route.fullPath,load,{immediate:true})
onBeforeUnmount(()=>{activity.stop();alive=false;++turn;clearInterval(activityTimer);for(const event of activityEvents)window.removeEventListener(event,activity.interact);document.removeEventListener('visibilitychange',pulse);window.removeEventListener('blur',pulse);window.removeEventListener('focus',pulse)})
</script>
<template>
  <div class="page-container quiz-page" :aria-busy="busy">
    <header class="page-heading"><div><p class="eyebrow">SECTION QUIZ</p><h1>小节测验</h1><p>按开始作答时的试卷作答，提交后查看得分与解析。</p></div><router-link :to="back" class="secondary-button">{{ route.query.from ? '返回来源页面' : '返回我的课程' }}</router-link></header>
    <div v-if="error" class="panel alert" role="alert">{{error}} <button class="secondary-button" :disabled="busy" @click="load">重新读取服务器记录</button></div>
    <p v-if="busy" role="status">正在处理测验…</p>
    <template v-if="attempt">
      <section class="panel quiz-summary"><h2>{{attempt.paper.title}}</h2><p>{{attempt.paper.courseTitle}} · {{attempt.paper.sectionTitle}} · {{attempt.paper.items.length}} 题 · 满分 {{attempt.totalMaxScore}}</p><p>课程版本 V{{attempt.paper.courseVersion}} · 小节版本 V{{attempt.paper.sectionRevision}} · 开始于 {{new Date(attempt.startedAt).toLocaleString('zh-CN')}}</p>
        <p v-if="submitted" class="result" role="status">已提交 · 得分 {{attempt.totalScore}} / {{attempt.totalMaxScore}}</p>
        <p v-if="submitted"><router-link class="secondary-button" :to="{ path: '/student/learning', query: { view: 'review', courseId: attempt.paper.courseId, attemptId: attempt.attemptId } }">查看薄弱点与学习安排</router-link> · 打开后会按最近有效提交更新；未关联知识点的题目仅计入测验总分。</p>
        <template v-else><p>已作答 {{answered}} / {{attempt.paper.items.length}} 题。单选答对得满分；多选全对得满分，少选且无错选得一半分，错选或未选得 0 分。</p><p>支持重复作答，每次提交保留独立记录。勾选选项后在本标签页暂存，关闭前请保存到服务器。</p></template>
      </section>
      <p v-if="!submitted">作答页可见、有焦点且近60秒内有操作时，每15秒同步活动时长；切换页面、空闲或断网期间不补计。该记录不等于专注度。</p>
      <p v-if="activityError" role="status">{{activityError}}（不影响保存答案与提交）</p>
      <form @submit.prevent="write(true)">
        <fieldset v-for="(item,index) in attempt.paper.items" :key="item.questionId" class="panel question" :disabled="busy || submitted || pending">
          <legend>{{index+1}}. {{item.questionType==='single_choice'?'单选题':'多选题'}} · {{item.maxScore}} 分</legend>
          <p class="stem">{{item.stem}}</p>
          <label v-for="option in item.options" :key="option.option_id" class="option">
            <input v-if="item.questionType==='single_choice'" type="radio" :name="item.questionId" :checked="answers[item.questionId]?.includes(option.option_id)" @change="answers[item.questionId]=[option.option_id];retain()">
            <input v-else type="checkbox" :checked="answers[item.questionId]?.includes(option.option_id)" @change="answers[item.questionId]=$event.target.checked?[...(answers[item.questionId] || []),option.option_id]:(answers[item.questionId] || []).filter(id=>id!==option.option_id);retain()">
            <span>{{option.text}}</span>
          </label>
          <button v-if="!submitted && item.questionType==='single_choice' && answers[item.questionId]?.length" type="button" class="secondary-button" @click="answers[item.questionId]=[];retain()">清除本题选择</button>
          <section v-if="submitted" class="answer-review"><p>本题得分：{{attempt.answers.find(a=>a.question_id===item.questionId)?.score}} / {{item.maxScore}}</p><p>正确答案：{{item.options.filter(o=>item.correctOptionIds.includes(o.option_id)).map(o=>o.text).join('；')}}</p><p>解析：{{item.explanation || '暂无解析'}}</p></section>
        </fieldset>
        <div class="panel actions"><template v-if="!submitted"><button type="button" class="secondary-button" :disabled="busy || pending" @click="write(false)">保存作答</button><button class="primary-button" type="submit" :disabled="busy">{{pending?'重试提交同一份答案':'提交并查看结果'}}</button><p v-if="pending">提交结果待确认，答案已锁定；可重试提交或重新读取服务器记录。</p><p v-if="note" role="status">{{note}}</p></template><button v-else type="button" class="secondary-button" :disabled="busy" @click="retake">重新作答</button></div>
      </form>
    </template>
  </div>
</template>
<style scoped>
.quiz-page p{line-height:1.8;color:var(--muted);font-size:14px}.quiz-summary,.alert,.actions{padding:24px;margin:20px 0}.quiz-summary h2{font-size:20px}.quiz-summary .result{font-size:22px;color:var(--brand);font-weight:700}.question{min-width:0;padding:22px;margin:24px 0;border:1px solid var(--line);overflow-wrap:anywhere}.question legend{padding:0 8px;font-size:14px}.question .stem{white-space:pre-wrap;color:var(--ink);font-size:16px}.option{display:flex;align-items:flex-start;gap:12px;padding:14px;border:1px solid var(--line);border-radius:10px;margin:12px 0;cursor:pointer}.option input{margin-top:4px;flex-shrink:0;accent-color:var(--brand)}.option span{white-space:pre-wrap;overflow-wrap:anywhere}.answer-review{padding:12px;background:#eef7f2;border-radius:10px}.actions{display:flex;gap:16px;flex-wrap:wrap;align-items:center}.actions p{width:100%}@media(max-width:600px){.question{padding:14px}.quiz-summary,.actions{padding:18px}}
</style>
