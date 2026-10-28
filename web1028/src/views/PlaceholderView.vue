<template>
  <div class="page">
    <h2 class="page-title">{{ title }}</h2>
    <p class="page-sub">本期只做 4 个核心页面，这一页留了导航和接口位</p>

    <div class="card empty">
      <div class="ico">{{ icon }}</div>
      <h3>{{ title }} · 即将上线</h3>
      <p>接口已在《学生端接口契约》里预留，页面骨架等下一轮迭代补齐。</p>
      <div class="links">
        <el-button type="primary" @click="$router.push('/student/home')">回到今日学习</el-button>
        <el-button @click="$router.push('/student/learning')">看看学习路径</el-button>
      </div>
    </div>
  </div>
</template>

<script setup>
import { computed } from 'vue'
import { useRoute } from 'vue-router'

const route = useRoute()
const map = {
  '/student/quiz': ['在线测验', '📝'],
  '/student/homework': ['作业', '📚'],
  '/student/interaction': ['班级互动', '💬'],
  '/student/intervention': ['老师任务包', '🎯'],
  '/student/profile': ['个人中心', '⚙️']
}
const entry = computed(() => map[route.path] || ['页面', '🧩'])
const title = computed(() => entry.value[0])
const icon = computed(() => entry.value[1])
</script>

<style scoped>
.empty { text-align: center; padding: 54px 20px; }
.ico { font-size: 40px; margin-bottom: 8px; }
.empty h3 { margin: 6px 0; font-size: 16px; }
.empty p { color: var(--ink-3); font-size: 13px; }
.links { margin-top: 16px; display: flex; gap: 8px; justify-content: center; }
</style>
