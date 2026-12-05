<script setup>
import { rolePages } from '../../../config/platform.js'
import AppIcon from '../../../components/AppIcon.vue'

const destinations = {
  '/teacher/courses': '编辑目录、绑定资源与管理成员',
  '/teacher/results': '查看学生画像与学习证据',
  '/teacher/portraits': '查看课程、章和小节的学习表现',
  '/teacher/course-categories': '维护课程类别和知识点集',
  '/teacher/video-intake': '上传、分析和审核视频',
  '/teacher/document-intake': '上传 PDF 和更新知识库',
  '/teacher/questions': '录入题目并预览入库',
  '/teacher/resources': '查找正式视频、文档和题目',
}
const pages = rolePages('teacher').filter(page => !page.home)
const groups = ['教学工作', '资源制作'].map(title => ({ title, pages: pages.filter(page => page.group === title) }))
</script>

<template>
  <div class="page-container">
    <header class="page-heading"><h1>教学工作台</h1></header>
    <section v-for="group in groups" :key="group.title" class="workbench-group" :aria-label="group.title">
      <h2>{{ group.title }}</h2>
      <div class="workbench-grid">
        <router-link v-for="page in group.pages" :key="page.path" :to="page.path" class="panel workbench-link">
          <AppIcon :name="page.icon" :size="23" />
          <div><h3>{{ page.title }}</h3><p>{{ destinations[page.path] }}</p></div>
          <AppIcon name="chevron" :size="16" />
        </router-link>
      </div>
    </section>
  </div>
</template>

<style scoped>
.workbench-group + .workbench-group { margin-top: 24px; }
h2 { font-size: 16px; margin-bottom: 10px; }
.workbench-grid { display: grid; grid-template-columns: repeat(auto-fit, minmax(min(100%, 240px), 1fr)); gap: 12px; }
.workbench-link { display: flex; gap: 12px; align-items: center; padding: 14px 16px; text-decoration: none; }
.workbench-link:hover { border-color: var(--teacher-border); background: var(--teacher-quiet); }
.workbench-link svg { flex-shrink: 0; color: var(--muted); }
.workbench-link div { flex: 1; }
h3 { font-size: 15px; }
p { margin-top: 4px; font-size: 13px; color: var(--muted); }
</style>
