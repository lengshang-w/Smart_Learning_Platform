<script setup>
defineProps({ knowledge: Object, inquiry: Object })
const labels = { question: '问题', plan: '方案', evidence: '证据', reflection: '反思' }
</script>
<template>
  <section class="panel advanced-evidence">
    <h2>知识掌握与探究评分依据</h2>
    <p>以下门槛和量规权重为课设拟定参数。</p>
    <template v-if="knowledge">
      <h3>知识掌握</h3>
      <p>{{ knowledge.scopeLabel }}</p>
      <p>{{ knowledge.readyPointCount }} / {{ knowledge.scopeCount }} 个知识点证据充分，覆盖率 {{ knowledge.coverage === null ? '待确定' : (knowledge.coverage * 100).toFixed(1) + '%' }}。同题取近90天最新有效结果，重做只更新分数、不增加证据数。每点需3道不同题目证据，来自至少2次评估；至少3点且覆盖60%才聚合。</p>
      <p>{{ knowledge.axis.reason }}</p>
      <details v-for="point in knowledge.points" :key="point.courseId + point.pointId">
        <summary>{{ point.name }} · {{ point.ready ? (point.mastery * 100).toFixed(1) + '分' : '证据不足' }}</summary>
        <p>{{ point.reason }}</p>
        <ul><li v-for="e in point.evidence" :key="e.attemptId + e.questionId">{{ e.title }} · {{ e.score }} / {{ e.maxScore }} · {{ e.submittedAt }} · 作答编号 {{ e.attemptId }}</li></ul>
      </details>
    </template>
    <template v-if="inquiry">
      <h3>探究深度</h3>
      <p>近90天最近3个学生探究任务，至少2次不同任务提交。问题25%、方案25%、证据30%、反思20%，各项0–4级，按过程记录完整度自动计算。</p>
      <p>{{ inquiry.axis.reason }}</p>
      <details v-for="task in inquiry.tasks" :key="task.courseId + task.taskId">
        <summary>{{ task.title }} · {{ task.value }}分</summary>
        <p>记录版本 {{ task.revision }} · {{ task.submittedAt || task.confirmedAt }}</p>
        <p><span v-for="(score, key) in task.scores" :key="key">{{ labels[key] }} {{ score }}/4　</span></p>
        <ul><li v-for="ref in task.evidenceRefs" :key="ref">{{ ref }}</li></ul>
        <div v-for="(items, key) in task.responses" :key="key"><strong>{{ labels[key] }}</strong><ul><li v-for="(text, index) in items" :key="index">{{ text || '未填写' }}</li></ul></div>
      </details>
    </template>
  </section>
</template>
<style scoped>
.advanced-evidence { padding:24px; margin-top:22px; overflow-wrap:anywhere; }
h2 { font-size:18px; } h3 { font-size:15px; } p,li { font-size:13px; line-height:1.8; color:var(--muted); }
details { padding:10px 0; border-top:1px solid var(--line); } summary { cursor:pointer; }
</style>
