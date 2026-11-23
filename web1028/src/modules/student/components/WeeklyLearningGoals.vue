<script setup>
import GoalAdjustment from './GoalAdjustment.vue'
import { computed, ref, watch } from 'vue'
const props = defineProps({ goals: Object, options: { type: Array, default: () => [] }, busy: Boolean, today: String })
const emit = defineEmits(['change-goal', 'save-stage', 'plan-updated'])
const selection = ref(''), chapterIds = ref([]), dueDate = ref(''), goalId = ref(crypto.randomUUID()), revision = ref(1)
const pending = ref(false)
const course = computed(() => props.options.find(item => item.courseId === selection.value))
watch(selection, () => { chapterIds.value = (course.value?.chapters || []).map(ch => ch.chapterId) })
watch(() => props.goals, () => {
  if (pending.value && props.goals.items.some(g => g.goalId === goalId.value && g.revision === revision.value)) reset()
})
function reset() { selection.value = ''; chapterIds.value = []; dueDate.value = ''; goalId.value = crypto.randomUUID(); revision.value = 1; pending.value = false }
function save() {
  pending.value = true
  emit('save-stage', goalId.value, { courseId: selection.value, chapterIds: chapterIds.value, dueDate: dueDate.value, revision: revision.value, selected: true })
}
const adjustment=ref(null), cancelAdjustment=ref(false), communication=ref(''), copyStatus=ref('')
function edit(goal, cancel=false){adjustment.value=goal;cancelAdjustment.value=cancel}
function adjusted(plan){adjustment.value=null;emit('plan-updated',plan)}
async function explain(goal){
  communication.value=`教师阶段目标：${goal.title || goal.courseTitle}；课程：${goal.courseTitle}；截止：${goal.dueDate}。剩余视频${goal.remainingVideos}项、测验${goal.remainingQuizzes}项，预计还需${goal.remainingMinutes}分钟；截止前时间缺口${goal.shortfallMinutes}分钟，预计完成日期${goal.estimatedFinishDate || '暂无法确定'}。${goal.unavailableItems.map(i=>i.title+'：'+i.reason).join('；')}。希望协商截止日期或目标范围。`
  try{await navigator.clipboard.writeText(communication.value);copyStatus.value='已复制说明，请自行发送给教师。'}catch{copyStatus.value='未能自动复制，请从下方文本框手动复制。'}
}
const statuses = { completed: '已完成', blocked: '内容暂不可用', overdue: '已逾期', at_risk: '有延期风险', on_track: '按计划推进' }
</script>
<template>
  <section class="panel weekly-goals" aria-label="阶段学习目标">
    <h2>阶段学习目标</h2>
    <p class="goal-help">设定截止日期和章节范围，完成所选章节的视频与测验有效提交。目标跨周保留。教师要求自动合并到同一份排期，重叠内容只安排一次。</p>
    <form @submit.prevent="save">
      <div class="goal-picker">
        <label for="stage-course">选择课程</label>
        <select id="stage-course" v-model="selection" :disabled="busy" required><option value="">请选择已加入的课程</option><option v-for="item in options" :key="item.courseId" :value="item.courseId">{{ item.courseTitle }}</option></select>
      </div>
      <fieldset v-if="course" :disabled="busy"><legend>目标章节</legend>
        <button type="button" @click="chapterIds=course.chapters.map(ch=>ch.chapterId)">选择整门课</button>
        <label v-for="chapter in course.chapters" :key="chapter.chapterId" class="chapter-option"><input type="checkbox" v-model="chapterIds" :value="chapter.chapterId">{{ chapter.title }}</label>
      </fieldset>
      <label>截止日期 <input type="date" v-model="dueDate" :min="today" :disabled="busy" required></label>
      <button type="button" :disabled="busy" @click="dueDate=goals.weekEnd">本周日截止</button>
      <p class="goal-help">所选章节内的内容按当前课程目录计算；截止时间为当日23:59，目前支持未来365天内的目标。</p>
      <button type="submit" class="primary-button" :disabled="busy || !chapterIds.length">{{ revision > 1 ? '保存修改' : '添加阶段目标' }}</button>
      <button type="button" :disabled="busy" @click="reset">新建目标</button>
    </form>
    <GoalAdjustment v-if="adjustment" :key="adjustment.goalId+':'+cancelAdjustment" :goal="goals.items.find(g=>g.goalId===adjustment.goalId) || adjustment" :options="options" :today="today" :cancel="cancelAdjustment" @saved="adjusted" @close="adjustment=null" />
    <div v-if="communication"><p role="status">{{copyStatus}}</p><textarea aria-label="教师沟通说明" readonly :value="communication" rows="4" style="width:100%;box-sizing:border-box" /></div>
    <p v-if="!goals.items.length">尚未设置阶段目标。</p>
    <ul class="goal-list"><li v-for="item in goals.items" :key="item.goalId || item.courseId">
      <div class="goal-title"><strong>{{ item.title ? item.title + ' · ' : '' }}{{ item.courseTitle }} · {{ item.chapterIds ? item.chapterIds.length + '章' : '整门课' }}</strong>
        <p>截止 {{ item.dueDate }} · {{ item.source === 'teacher' ? '教师布置' : '自主目标' }} · {{ statuses[item.status] || '进行中' }}</p>
        <p v-if="item.contentChanged">目标内课程内容已变化，进度和排期已按当前目录重新计算。</p>
        <p>视频 {{ item.completedVideos }} / {{ item.videoCount }} · 测验 {{ item.completedQuizzes }} / {{ item.quizCount }}</p>
        <p v-if="item.status !== 'completed'">剩余约 {{ item.remainingMinutes }} 分钟 · {{ item.requiredDailyMinutes === null ? '期限已过' : '平均每天需约' + item.requiredDailyMinutes + '分钟' }} · 预计完成 {{ item.estimatedFinishDate || '暂无法确定' }}</p>
        <p v-if="item.shortfallMinutes">截止前预计缺少 {{ item.shortfallMinutes }} 分钟。{{item.source==='teacher' ? '教师目标不能自行延期，请与教师协商。' : '可预览调整截止日期、保留章节或取消目标的影响。'}}</p>
        <p v-for="(blocked,index) in item.unavailableItems" :key="index">{{ blocked.title }} · {{ blocked.reason }}</p>
      </div>
      <p v-if="item.recoveryForecastEnd">完成日期为额外预测至 {{item.recoveryForecastEnd}} 的估算，原截止日期未修改。</p>
      <details v-if="item.history?.length"><summary>目标调整记录</summary><p v-for="h in item.history" :key="h.revision">第{{h.revision}}版 · 截止{{h.dueDate}} · {{h.chapterIds.length}}章 · {{h.status==='active'?'有效':'已取消/归档'}}{{h.baseline?'（迁移时基线）':''}}</p></details>
      <button v-if="item.source==='teacher' && item.status!=='completed'" type="button" :disabled="busy" @click="explain(item)">复制延期沟通说明</button>
      <button v-if="item.goalId && item.source==='student'" type="button" :disabled="busy" @click="edit(item)">调整目标</button>
      <button v-if="item.source==='student'" type="button" :disabled="busy" @click="item.goalId ? edit(item,true) : emit('change-goal',item.courseId,false)">{{ item.status==='completed' ? '归档' : '取消目标' }}</button>
    </li></ul>
  </section>
</template>
<style scoped>
.weekly-goals { padding: 24px; margin: 20px 0; min-width: 0; }
h2 { margin: 0; font-size: 19px; }
.goal-help, .goal-title p { margin: 5px 0; font-size: 13px; color: var(--muted); }
.goal-picker { display: grid; grid-template-columns: max-content minmax(0, 1fr) max-content; align-items: center; gap: 12px; margin: 14px 0; }
select { width: 100%; padding: 9px; border: 1px solid var(--line); border-radius: 8px; font: inherit; background: #fff; }
.goal-list { list-style: none; padding: 0; margin: 14px 0 0; }
.goal-list li { display: flex; align-items: center; flex-wrap: wrap; gap: 12px; padding: 12px 0; border-top: 1px solid var(--line); font-size: 14px; }
.goal-title { flex: 1 1 200px; min-width: 0; overflow-wrap: anywhere; }
.remove-goal { background: transparent; color: var(--muted); border: 1px solid var(--line); border-radius: 6px; padding: 6px 10px; cursor: pointer; }
button:disabled { opacity: .6; cursor: default; }
select:focus-visible, button:focus-visible { outline: 2px solid var(--brand); outline-offset: 3px; }
@media (max-width: 600px) { .goal-picker { grid-template-columns: minmax(0, 1fr); } }
fieldset { min-width:0; border:1px solid var(--line); margin:12px 0; } .chapter-option {display:block; margin:8px 0;} form button {margin:8px;} input[type=date] {padding:8px; max-width:100%;} </style>
