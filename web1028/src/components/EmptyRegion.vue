<script setup>
import AppIcon from './AppIcon.vue'
defineProps({ title: String, message: { type: String, default: '内容将在模块接入后显示' }, icon: { type: String, default: 'empty' } })
</script>
<template><section class="panel empty-region"><header class="panel-header"><h2>{{ title }}</h2><span class="pending-label">待接入</span></header><div class="empty-body"><span class="empty-icon"><AppIcon :name="icon" :size="28" /></span><strong>{{ title }}区域已预留</strong><p>{{ message }}</p><div class="placeholder-lines" aria-hidden="true"><i></i><i></i></div></div></section></template>
