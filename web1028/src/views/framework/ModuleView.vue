<script setup>
import { computed, ref } from 'vue'
import { useRoute, useRouter } from 'vue-router'
import { findPage, roles } from '../../config/platform'
import AppIcon from '../../components/AppIcon.vue'
import EmptyRegion from '../../components/EmptyRegion.vue'
const route = useRoute()
const router = useRouter()
const page = computed(() => findPage(route.meta.pagePath || route.path))
const role = computed(() => roles.find(item => item.id === page.value.role))
const selectedTab = computed(() => page.value.tabs?.includes(route.query.tab) ? route.query.tab : page.value.tabs?.[0])
const areas = computed(() => page.value.tabAreas?.[selectedTab.value] || page.value.areas)
const deferred = computed(() => page.value.deferred || page.value.deferredTabs?.includes(selectedTab.value))
const studentIdInput = ref('')
function openPortrait() {
 const studentId = studentIdInput.value.trim()
 if (studentId) router.push(`/teacher/students/${encodeURIComponent(studentId)}/portrait`)
}
const setTab = tab => router.replace({ query: { ...route.query, tab } })
function moveTab(event, index) {
 const offsets = { ArrowRight: 1, ArrowLeft: -1, Home: -index, End: page.value.tabs.length - 1 - index }
 if (!(event.key in offsets)) return
 event.preventDefault()
 const next = (index + offsets[event.key] + page.value.tabs.length) % page.value.tabs.length
 setTab(page.value.tabs[next])
 document.getElementById(`module-tab-${next}`)?.focus()
}
</script>
<template>
 <div class="page-container module-page">
  <div class="page-heading"><div><p class="eyebrow">{{ page.role.toUpperCase() }} WORKSPACE</p><h1>{{ page.title }}</h1><p class="page-description">{{ page.description }}</p></div><span class="outline-badge"><span></span>{{ page.deferred ? '后续扩展' : '框架预览' }}</span></div>
  <div class="module-toolbar"><div class="context-selection"><AppIcon name="book" :size="18" /><span>{{ page.role === 'admin' ? '平台管理范围' : '课程上下文' }}</span><strong>{{ page.role === 'admin' ? '待确认' : '尚未接入课程' }}</strong></div><button v-if="page.action" class="primary-button" disabled title="当前仅展示框架，业务操作待接入">{{ page.action }}<AppIcon name="lock" :size="15" /></button></div>
  <div v-if="page.proposed" class="context-notice"><AppIcon name="layers" :size="18" /><span>此入口为框架建议；管理角色、权限范围与详细操作尚待确认。</span></div>
  <div v-if="page.studentPortrait" class="context-notice"><AppIcon name="user" :size="18" /><span>目标学生 ID：{{ route.params.studentId }}。画像和证据待接入，当前不展示虚构学情。</span><router-link :to="page.returnTo" class="text-link">{{ page.returnLabel }}</router-link></div>
  <div v-if="page.tabs" class="module-tabs" role="tablist" :aria-label="`${page.title}视图`"><button v-for="(tab, index) in page.tabs" :id="`module-tab-${index}`" :key="tab" role="tab" :aria-selected="selectedTab === tab" aria-controls="module-panel" :tabindex="selectedTab === tab ? 0 : -1" :class="{ selected: selectedTab === tab }" @click="setTab(tab)" @keydown="moveTab($event, index)">{{ tab }}{{ page.deferredTabs?.includes(tab) ? '（本周暂缓）' : '' }}</button></div>
  <form v-if="page.portraitEntry && !deferred" class="panel portrait-entry" @submit.prevent="openPortrait"><label for="portrait-student-id">学生画像入口预留</label><p>学生列表待 B 接入。可输入学生 ID 查看详情框架；此操作不查询或创建学生。</p><div><input id="portrait-student-id" v-model="studentIdInput" placeholder="输入目标学生 ID" required maxlength="128" /><button type="submit" class="secondary-button" :disabled="!studentIdInput.trim()">查看画像框架<AppIcon name="arrow" :size="16" /></button></div></form>
  <div v-if="deferred" id="module-panel" :role="page.tabs ? 'tabpanel' : undefined" :aria-labelledby="page.tabs ? `module-tab-${page.tabs.indexOf(selectedTab)}` : undefined" class="panel deferred-panel"><span class="empty-icon"><AppIcon :name="page.icon" :size="32" /></span><h2>本周暂缓，入口已预留</h2><p>{{ page.deferred ? page.description : `${selectedTab}本周暂缓实现。` }}</p><router-link :to="role.home" class="secondary-button">返回工作台<AppIcon name="arrow" :size="16" /></router-link></div>
  <div v-else id="module-panel" :role="page.tabs ? 'tabpanel' : undefined" :aria-labelledby="page.tabs ? `module-tab-${page.tabs.indexOf(selectedTab)}` : undefined" class="module-regions" :class="[page.layout || 'standard', { 'three-columns': page.tabAreas?.[selectedTab] }]"><EmptyRegion v-for="(area, index) in areas" :key="`${selectedTab}-${area}`" :title="area" :icon="index === 0 ? page.icon : 'empty'" :message="page.tabs ? `${selectedTab}视图 · 业务内容待接入` : '页面区域已预留，业务内容待接入'" /></div>
  <div class="module-bottom"><span><span class="caption-dot"></span>{{ deferred ? '本阶段仅保留入口' : '页面布局已预留，暂未接入业务数据' }}</span><router-link v-if="page.returnTo" :to="page.returnTo" class="text-link">{{ page.returnLabel }}<AppIcon name="arrow" :size="16" /></router-link><router-link v-else-if="page.related" :to="page.related" class="text-link">查看片段播放框架<AppIcon name="arrow" :size="16" /></router-link><router-link v-else-if="page.contextual" to="/student/resources" class="text-link">返回资源中心<AppIcon name="arrow" :size="16" /></router-link></div>
 </div>
</template>

<style scoped>
.portrait-entry { padding: 20px; margin-bottom: 20px; }
.portrait-entry label { font-size: 14px; font-weight: 600; }
.portrait-entry p { margin: 10px 0 14px; font-size: 12px; color: var(--muted); line-height: 1.8; }
.portrait-entry > div { display: flex; gap: 12px; flex-wrap: wrap; }
.portrait-entry input { min-width: 0; width: 240px; max-width: 100%; padding: 10px 12px; border: 1px solid var(--line); border-radius: 8px; }
.portrait-entry input:focus-visible { outline: 2px solid var(--brand); }
</style>
