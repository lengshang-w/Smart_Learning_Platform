<script setup>
import { courseLocation } from '../learning/navigation.js'

defineProps({ plan: { type: Object, required: true } })
const stateLabel = {
  pending_video: '待完成视频',
  pending_quiz: '待提交测验',
  completed: '已完成',
  empty: '暂无可执行内容',
}
const minutes = value => (Number(value || 0) / 60000).toFixed(1)
</script>

<template>
  <details class="panel explanation">
    <summary>学习计划是怎么排出来的</summary>
    <div class="explanation-grid">
      <section>
        <h3>一天排多少</h3>
        <p><strong>{{ plan.budgetMinutes }} 分钟</strong> · {{ plan.budgetSource }}</p>
        <template v-if="plan.budgetEvidence">
          <p>取最近三个已结束日期的平均有效学习时长与 {{ plan.budgetEvidence.floorMinutes ?? 120 }} 分钟中的较大值。当前日均 {{ plan.budgetEvidence.averageMinutes }} 分钟，预算按整分钟取值。</p>
          <details v-if="plan.budgetEvidence.days?.length">
            <summary>查看三天的记录</summary>
            <ul><li v-for="day in plan.budgetEvidence.days" :key="day.date">
              {{ day.date }} · {{ minutes(day.effectiveMs) }} 分钟<template v-if="!day.coverageKnown"> · 采集覆盖不完整</template>
            </li></ul>
          </details>
        </template>
        <p>个人时长目标用于画像中的学习投入与规律性。自动排期按上面的每日预算执行。</p>
        <router-link class="secondary-button" :to="{ path: '/student/student-twin', query: { view: 'engagement' } }">查看个人学习目标</router-link>
      </section>
      <section>
        <h3>哪些任务排在前面</h3>
        <p>系统先安排已逾期或 48 小时内到期的教师任务，再安排已解锁的测验。其余任务参考测验薄弱点、阶段目标和课程顺序。</p>
        <p>同一门课按小节推进，完成当前小节要求的视频后，再作答已配置的测验。</p>
        <details v-if="plan.courseSequence?.courses?.length">
          <summary>查看各课程当前推进位置</summary>
          <div v-for="course in plan.courseSequence.courses" :key="course.courseId" class="course-position">
            <router-link class="text-link" :to="courseLocation(course.courseId, course.currentSectionId)">{{ course.courseTitle }}</router-link>
            <p v-for="section in course.sections.filter(item => item.sectionId === course.currentSectionId)" :key="section.sectionId">
              {{ section.chapterTitle }} / {{ section.title }} · {{ stateLabel[section.state] }}
            </p>
          </div>
        </details>
      </section>
      <section>
        <h3>哪些任务现在能做</h3>
        <p>首页「今日待办」与这里的「今天可以做」使用同一批可执行任务。「等待前序内容」是已经预排、要等前面的内容完成才会开放的任务。</p>
        <p>未来日期显示预计安排，进度变化后会重新排。规划期内暂时排不进去的任务，可在阶段排期底部查看。</p>
        <p v-if="plan.missing?.length || plan.unavailableVideos" class="data-state">
          <template v-if="plan.missing?.length">暂缺{{ plan.missing.join('、') }}。 </template>
          <template v-if="plan.unavailableVideos">{{ plan.unavailableVideos }} 项视频暂不可用。</template>
        </p>
      </section>
    </div>
  </details>
</template>

<style scoped>
.explanation { padding: 18px 20px; margin-bottom: 16px; }
summary { cursor: pointer; }
.explanation > summary { font-weight: 650; }
.explanation-grid { display: grid; grid-template-columns: repeat(3, minmax(0, 1fr)); gap: 12px; margin-top: 12px; }
section { border: 1px solid var(--line); border-radius: 10px; padding: 12px; min-width: 0; overflow-wrap: anywhere; }
h3 { margin: 0 0 8px; font-size: 1rem; }
p, li, section summary { color: var(--muted); font-size: .85rem; line-height: 1.55; }
.course-position { margin-top: 8px; }
.course-position p { margin: 3px 0; }
.data-state { background: #fff4e6; padding: 6px; }
@media (max-width: 800px) { .explanation-grid { grid-template-columns: 1fr; } }
</style>
