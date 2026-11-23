<script setup>
defineProps({summary:{type:Object,required:true}, readOnly:Boolean})
</script>
<template>
 <section class="panel quiz-evidence" aria-label="正式测验证据"><h2>正式测验与薄弱点依据</h2>
 <p>近 30 天每个测验取最近有效提交，测验得分率等权平均。知识点按关联题目得分率平均；未测不算零分，试卷快照不随教师后续修改而变化。</p>
 <p v-if="!summary.tests.length">本窗口暂无有效正式成绩。</p>
 <article v-for="test in summary.tests" :key="test.attemptId"><strong>{{test.title}} · {{test.score}} / {{test.maxScore}} · {{(test.rate*100).toFixed(1)}}%</strong><p v-if="!readOnly"><router-link :to="{path:'/student/quiz',query:{attemptId:test.attemptId}}">查看本次作答与解析 →</router-link></p></article>
 <article v-for="point in summary.points" :key="point.courseId+':'+point.pointId"><strong>{{point.name}} · {{point.percentage}}% · {{point.status==='failed'?'需优先复习':'达到参考线'}}</strong><details><summary>查看逐题依据</summary><p v-for="e in point.evidence" :key="e.attemptId+e.questionId">{{e.questionTitle}} · {{e.score}} / {{e.maxScore}}</p></details></article>
 <router-link v-if="!readOnly" to="/student/learning">查看复习安排 →</router-link>
 </section>
</template>
<style scoped>.quiz-evidence{padding:24px;margin-top:22px;overflow-wrap:anywhere}.quiz-evidence p{font-size:13px;color:var(--muted);line-height:1.8}.quiz-evidence article{border-top:1px solid var(--line);padding:14px 0}.quiz-evidence summary{cursor:pointer}</style>
