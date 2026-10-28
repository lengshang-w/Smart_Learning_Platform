<script setup>
import { computed } from 'vue'
import { useRoute } from 'vue-router'
import { roles, findPage, homeLinks } from '../../config/platform'
import AppIcon from '../../components/AppIcon.vue'
import EmptyRegion from '../../components/EmptyRegion.vue'
const route = useRoute()
const role = computed(() => roles.find(item => item.id === route.meta.role))
const page = computed(() => findPage(route.path))
const links = computed(() => homeLinks[role.value.id].map(findPage))
const student = computed(() => role.value.id === 'student')
</script>
<template>
 <div class="page-container">
  <div class="page-heading"><div><p class="eyebrow">{{ role.id.toUpperCase() }} WORKSPACE</p><h1>{{ page.title }}</h1><p class="page-description">{{ page.description }}</p></div><span class="outline-badge"><span></span>框架预览</span></div>
  <section class="welcome-banner"><div class="welcome-copy"><span class="welcome-kicker">{{ student ? '开启有方向的学习' : role.id === 'teacher' ? '从内容到教学，连接每一步' : '协同管理，有序连接' }}</span><h2>{{ role.tagline }}</h2><p>{{ role.description }}</p><router-link class="primary-button" :to="links[0].path">{{ student ? '浏览课程框架' : role.id === 'teacher' ? '进入课程组织' : '查看管理入口' }}<AppIcon name="arrow" :size="17" /></router-link></div><div class="welcome-art" aria-hidden="true"><div class="art-orbit orbit-one"></div><div class="art-orbit orbit-two"></div><div class="art-tile art-main"><AppIcon :name="student ? 'book' : role.id === 'teacher' ? 'layers' : 'chart'" :size="62" /></div><div class="art-tile art-small"><AppIcon name="spark" :size="26" /></div><div class="art-tile art-bottom"><AppIcon name="path" :size="29" /></div><span class="art-point point-one"></span><span class="art-point point-two"></span></div></section>
  <div v-if="page.proposed" class="context-notice"><AppIcon name="layers" :size="18" /><span>管理员入口为框架建议，具体功能与访问权限待小组确认。</span></div>
  <section class="entry-section" aria-labelledby="entry-title"><div class="section-heading"><h2 id="entry-title">{{ student ? '学习入口' : role.id === 'teacher' ? '常用工作入口' : '管理入口' }}</h2><span>从这里进入各个模块</span></div><div class="entry-grid" :class="{ three: links.length === 3 }"><router-link v-for="(item, i) in links" :key="item.path" :to="item.path" class="entry-card"><span class="entry-icon" :class="`tone-${i}`"><AppIcon :name="item.icon" :size="23" /></span><div><h3>{{ item.title }}</h3><p>{{ item.description }}</p></div><AppIcon class="entry-arrow" name="arrow" :size="17" /></router-link></div></section>
  <div class="dashboard-grid"><EmptyRegion :title="page.areas[0]" :message="student ? '接入课程与学习记录后，在这里查看今日学习安排。' : '接入模块数据后，在这里查看最新动态。'" :icon="student ? 'book' : 'list'" /><section class="panel next-panel"><header class="panel-header"><h2>{{ student ? '学习支持' : '工作区导航' }}</h2><span class="pending-label">入口已预留</span></header><template v-if="student"><div class="support-mark"><AppIcon name="spark" :size="31" /></div><h3>遇到问题，找到下一步</h3><p>智能助手将连接专业知识库与资源库，为问题提供解释和相关学习资源。</p><router-link to="/student/assistant" class="text-link">查看智能助手框架 <AppIcon name="arrow" :size="16" /></router-link></template><template v-else><router-link v-for="item in links.slice(1)" :key="item.path" :to="item.path" class="compact-link"><AppIcon :name="item.icon" /><span>{{ item.title }}</span><AppIcon name="chevron" :size="16" /></router-link></template></section></div>
  <div class="framework-caption"><span class="caption-dot"></span>当前展示页面结构与导航，学习数据和业务操作将在后续模块接入后启用。</div>
 </div>
</template>
