<script setup>
import { computed } from 'vue'
import { useRoute, useRouter } from 'vue-router'
import { findPage, roles } from '../../config/platform'
import AppIcon from '../../components/AppIcon.vue'
import EmptyRegion from '../../components/EmptyRegion.vue'
const route = useRoute()
const router = useRouter()
const page = computed(() => findPage(route.path))
const role = computed(() => roles.find(item => item.id === page.value.role))
const selectedTab = computed(() => page.value.tabs?.includes(route.query.tab) ? route.query.tab : page.value.tabs?.[0])
const areas = computed(() => page.value.tabAreas?.[selectedTab.value] || page.value.areas)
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
  <div v-if="page.tabs" class="module-tabs" role="tablist" :aria-label="`${page.title}视图`"><button v-for="(tab, index) in page.tabs" :id="`module-tab-${index}`" :key="tab" role="tab" :aria-selected="selectedTab === tab" aria-controls="module-panel" :tabindex="selectedTab === tab ? 0 : -1" :class="{ selected: selectedTab === tab }" @click="setTab(tab)" @keydown="moveTab($event, index)">{{ tab }}</button></div>
  <div v-if="page.deferred" class="panel deferred-panel"><span class="empty-icon"><AppIcon :name="page.icon" :size="32" /></span><h2>入口已预留</h2><p>{{ page.description }}</p><router-link :to="role.home" class="secondary-button">返回工作台<AppIcon name="arrow" :size="16" /></router-link></div>
  <div v-else id="module-panel" :role="page.tabs ? 'tabpanel' : undefined" :aria-labelledby="page.tabs ? `module-tab-${page.tabs.indexOf(selectedTab)}` : undefined" class="module-regions" :class="[page.layout || 'standard', { 'three-columns': page.tabAreas?.[selectedTab] }]"><EmptyRegion v-for="(area, index) in areas" :key="`${selectedTab}-${area}`" :title="area" :icon="index === 0 ? page.icon : 'empty'" :message="page.tabs ? `${selectedTab}视图 · 业务内容待接入` : '页面区域已预留，业务内容待接入'" /></div>
  <div class="module-bottom"><span><span class="caption-dot"></span>{{ page.deferred ? '本阶段仅保留导航入口' : '页面布局已预留，暂未接入业务数据' }}</span><router-link v-if="page.related" :to="page.related" class="text-link">查看片段播放框架<AppIcon name="arrow" :size="16" /></router-link><router-link v-else-if="page.contextual" to="/student/resources" class="text-link">返回资源中心<AppIcon name="arrow" :size="16" /></router-link></div>
 </div>
</template>
