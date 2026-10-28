<template>
  <div class="shell">
    <aside class="side">
      <div class="brand">
        <div class="logo">智</div>
        <div class="brand-text">
          <div class="brand-name">智学</div>
          <div class="brand-sub">多智能体学习平台</div>
        </div>
      </div>

      <div class="nav-group-label">学习</div>
      <router-link
        v-for="item in navMain"
        :key="item.path"
        :to="item.path"
        class="nav-item"
        :class="{ active: isActive(item.path), muted: item.soon }"
      >
        <el-icon><component :is="item.icon" /></el-icon>
        <span>{{ item.label }}</span>
        <span v-if="item.soon" class="soon">即将</span>
      </router-link>

      <div class="nav-group-label">我的</div>
      <router-link
        v-for="item in navMine"
        :key="item.path"
        :to="item.path"
        class="nav-item"
        :class="{ active: isActive(item.path), muted: item.soon }"
      >
        <el-icon><component :is="item.icon" /></el-icon>
        <span>{{ item.label }}</span>
        <span v-if="item.soon" class="soon">即将</span>
      </router-link>

      <div class="side-foot">
        <div class="agent-dot"></div>
        <div>
          <div class="foot-title">学习助手在线</div>
          <div class="foot-sub">4 个智能体待命</div>
        </div>
      </div>
    </aside>

    <div class="main">
      <header class="topbar">
        <div class="crumb">
          <span class="crumb-muted">学生端</span>
          <span class="crumb-sep">/</span>
          <span class="crumb-cur">{{ route.meta.title || '页面' }}</span>
        </div>
        <div class="top-actions">
          <el-input v-model="kw" class="search" placeholder="搜索知识点、课程" :prefix-icon="Search" />
          <el-badge :value="2" :max="9" class="bell">
            <el-button circle text><el-icon :size="18"><Bell /></el-icon></el-button>
          </el-badge>
          <div class="user">
            <el-avatar :size="30" class="avatar">林</el-avatar>
            <div class="user-meta">
              <div class="user-name">林知遥</div>
              <div class="user-id">2023110234</div>
            </div>
          </div>
        </div>
      </header>

      <main class="content">
        <router-view v-slot="{ Component }">
          <transition name="fade" mode="out-in">
            <component :is="Component" />
          </transition>
        </router-view>
      </main>
    </div>
  </div>
</template>

<script setup>
import { ref } from 'vue'
import { useRoute } from 'vue-router'
import {
  HomeFilled, Compass, Reading, DataAnalysis, EditPen, ChatDotRound,
  Bell, Search, User, Trophy, Setting, Files
} from '@element-plus/icons-vue'

const route = useRoute()
const kw = ref('')

const navMain = [
  { path: '/student/home', label: '今日学习', icon: HomeFilled },
  { path: '/student/learning', label: '个性化路径', icon: Compass },
  { path: '/student/course-content', label: '学习中心', icon: Reading },
  { path: '/student/resources', label: '资源中心', icon: Files },
  { path: '/student/student-twin', label: '我的画像', icon: DataAnalysis },
  { path: '/student/quiz', label: '作业测验', icon: EditPen, soon: true },
  { path: '/student/interaction', label: '互动答疑', icon: ChatDotRound, soon: true }
]

const navMine = [
  { path: '/student/intervention', label: '老师任务', icon: Trophy, soon: true },
  { path: '/student/profile', label: '设置', icon: Setting, soon: true }
]

const isActive = (p) => route.path === p
</script>

<style scoped>
.shell { display: flex; min-height: 100vh; }

.side {
  width: 228px;
  flex: 0 0 228px;
  background: linear-gradient(180deg, #151a2d 0%, #101425 100%);
  color: #cfd6e8;
  padding: 18px 14px;
  display: flex;
  flex-direction: column;
  position: sticky;
  top: 0;
  height: 100vh;
}

.brand { display: flex; align-items: center; gap: 10px; padding: 4px 6px 18px; }
.logo {
  width: 34px; height: 34px; border-radius: 10px;
  background: linear-gradient(135deg, #6366f1, #14b8a6);
  display: grid; place-items: center;
  font-weight: 700; color: #fff; font-size: 16px;
  box-shadow: 0 6px 16px rgba(99, 102, 241, 0.35);
}
.brand-name { font-size: 15px; font-weight: 650; color: #fff; letter-spacing: 1px; }
.brand-sub { font-size: 11px; color: #7d87a6; margin-top: 1px; }

.nav-group-label { font-size: 11px; color: #5f6987; padding: 12px 10px 6px; letter-spacing: 1px; }

.nav-item {
  display: flex; align-items: center; gap: 10px;
  padding: 10px 12px; margin-bottom: 2px;
  border-radius: 10px; color: #b9c2d8; text-decoration: none;
  font-size: 13.5px; transition: all 0.16s ease;
  position: relative;
}
.nav-item:hover { background: rgba(255, 255, 255, 0.06); color: #fff; }
.nav-item.active {
  background: linear-gradient(90deg, rgba(99, 102, 241, 0.28), rgba(20, 184, 166, 0.12));
  color: #fff;
}
.nav-item.active::before {
  content: ""; position: absolute; left: 0; top: 9px; bottom: 9px; width: 3px;
  border-radius: 2px; background: #6366f1;
}
.nav-item.muted { opacity: 0.62; }
.soon {
  margin-left: auto; font-size: 10px; padding: 1px 6px; border-radius: 999px;
  background: rgba(255, 255, 255, 0.08); color: #8b93a7;
}

.side-foot {
  margin-top: auto; display: flex; gap: 9px; align-items: center;
  padding: 12px; border-radius: 12px; background: rgba(255, 255, 255, 0.04);
  border: 1px solid rgba(255, 255, 255, 0.05);
}
.agent-dot {
  width: 8px; height: 8px; border-radius: 50%; background: #14b8a6;
  box-shadow: 0 0 0 4px rgba(20, 184, 166, 0.15);
}
.foot-title { font-size: 12px; color: #dfe4f2; }
.foot-sub { font-size: 11px; color: #6f7a99; margin-top: 2px; }

.main { flex: 1; min-width: 0; display: flex; flex-direction: column; }

.topbar {
  height: 60px; background: rgba(255, 255, 255, 0.85);
  backdrop-filter: blur(8px);
  border-bottom: 1px solid var(--line);
  display: flex; align-items: center; justify-content: space-between;
  padding: 0 26px; position: sticky; top: 0; z-index: 20;
}
.crumb { font-size: 13px; color: var(--ink-2); }
.crumb-muted { color: var(--ink-3); }
.crumb-sep { margin: 0 6px; color: #cfd5e3; }
.crumb-cur { font-weight: 600; color: var(--ink); }

.top-actions { display: flex; align-items: center; gap: 12px; }
.search { width: 230px; }
.bell :deep(.el-button) { color: var(--ink-2); }
.user { display: flex; align-items: center; gap: 8px; padding-left: 8px; border-left: 1px solid var(--line); }
.avatar { background: linear-gradient(135deg, #6366f1, #14b8a6); font-size: 13px; }
.user-name { font-size: 13px; font-weight: 600; line-height: 1.2; }
.user-id { font-size: 11px; color: var(--ink-3); }

.content { flex: 1; min-width: 0; }

.fade-enter-active, .fade-leave-active { transition: opacity 0.18s ease, transform 0.18s ease; }
.fade-enter-from { opacity: 0; transform: translateY(6px); }
.fade-leave-to { opacity: 0; }
</style>
