<script setup>
import { computed, ref, watch } from 'vue'
import { previewStageGoal, setStageGoal } from '../learning-plan/api.js'
const props=defineProps({goal:Object, options:Array, today:String, cancel:Boolean})
const emit=defineEmits(['saved','close'])
const chapters=ref([...props.goal.chapterIds]), due=ref(props.goal.dueDate), cancel=ref(props.cancel)
const baseRevision=props.goal.revision, preview=ref(null), busy=ref(false), error=ref('')
const course=computed(()=>props.options.find(c=>c.courseId===props.goal.courseId))
const payload=computed(()=>({courseId:props.goal.courseId,chapterIds:chapters.value,dueDate:due.value,revision:baseRevision+1,selected:!cancel.value}))
watch(payload,()=>{preview.value=null},{deep:true})
watch(()=>props.goal.revision,()=>{preview.value=null;error.value='目标版本已变化，请关闭窗口后重新调整。'})
const states={completed:'已完成',blocked:'内容缺失，不能确认完成日期',overdue:'已逾期',at_risk:'仍有延期风险',on_track:'预计可按期完成'}
async function inspect(){
  busy.value=true;error.value=''
  try{preview.value=(await previewStageGoal(props.goal.goalId,payload.value)).adjustmentPreview}
  catch(e){error.value=e.message}finally{busy.value=false}
}
async function save(){
  if(!preview.value || busy.value)return
  busy.value=true;error.value=''
  try{const plan=await setStageGoal(props.goal.goalId,payload.value);emit('saved',plan)}
  catch(e){error.value=e.message;preview.value=null}finally{busy.value=false}
}
</script>
<template>
 <section class="adjustment" aria-label="调整学习目标">
  <h3>调整自主目标 · {{goal.courseTitle}}</h3>
  <p>原截止 {{goal.dueDate}}，原范围 {{goal.chapterIds.length}} 章。已完成的视频与测验记录保留。</p>
  <p v-if="error" role="alert">{{error}}</p>
  <form @submit.prevent="inspect">
   <fieldset :disabled="busy"><legend>调整内容</legend>
    <label><input type="checkbox" v-model="cancel">取消／归档这个自主目标</label>
    <template v-if="!cancel">
     <label>新截止日期 <input type="date" v-model="due" :min="today" required></label>
     <button class="secondary-button" v-if="goal.estimatedFinishDate && goal.estimatedFinishDate>=today" type="button" @click="due=goal.estimatedFinishDate">采用预计完成日期</button>
     <p>勾选需要保留的章节；缩小范围不会删除学习记录。</p>
     <label v-for="ch in course?.chapters || []" :key="ch.chapterId"><input type="checkbox" v-model="chapters" :value="ch.chapterId">{{ch.title}}</label>
    </template>
   </fieldset>
   <button class="secondary-button" type="submit" :disabled="busy || (!cancel && !chapters.length) || goal.revision!==baseRevision">预览调整影响</button>
   <button class="secondary-button" type="button" :disabled="busy" @click="emit('close')">放弃调整</button>
  </form>
  <section v-if="preview" class="preview" aria-label="调整影响预览">
   <p v-if="preview.cancelled">确认后取消此自主目标。课程仍可学习；重叠的教师要求继续有效。</p>
   <template v-else>
    <p>截止：{{preview.before.dueDate}} → {{preview.after.dueDate}}；范围：{{preview.before.chapterIds.length}} → {{preview.after.chapterIds.length}} 章。</p>
    <p>剩余视频 {{preview.after.remainingVideos}} 项、测验 {{preview.after.remainingQuizzes}} 项，约 {{preview.after.remainingMinutes}} 分钟。</p>
    <p>{{states[preview.after.status]}}；截止前缺口 {{preview.after.shortfallMinutes}} 分钟；预计完成 {{preview.after.estimatedFinishDate || '暂无法确定'}}。</p>
    <p v-for="(item,index) in preview.after.unavailableItems" :key="index">{{item.title}}：{{item.reason}}</p>
   </template>
   <p v-for="g in preview.teacherGoals.filter(g=>g.courseId===goal.courseId)" :key="g.goalId">教师要求仍有效：{{g.title || g.courseTitle}}，截止 {{g.dueDate}}，{{states[g.status]}}（缺口 {{g.shortfallMinutes}} 分钟）。</p>
   <p>以上为当前数据下的估算。保存时会按最新课程、成绩与教师要求重新计算，每日预算规则保持不变。</p>
   <button class="primary-button" :disabled="busy" @click="save">确认保存调整</button>
  </section>
 </section>
</template>
<style scoped>
.adjustment{border:1px solid var(--line);border-radius:12px;padding:20px;margin:18px 0}.adjustment p{font-size:13px;line-height:1.8;overflow-wrap:anywhere}fieldset{min-width:0}label{display:block;margin:10px 0}button{margin:8px 8px 8px 0}.preview{background:#f4f7fb;padding:16px;margin-top:16px;border-radius:8px}
</style>
