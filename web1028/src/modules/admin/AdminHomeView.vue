<script setup>
import AppIcon from '../../components/AppIcon.vue'
import { findPage, homeLinks } from '../../config/platform.js'

const accounts = findPage(homeLinks.admin[0])
</script>

<template>
  <div class="page-container">
    <header class="page-heading"><h1>平台概览</h1></header>
    <router-link :to="accounts.path" class="entry-card accounts-entry">
      <span class="entry-icon"><AppIcon :name="accounts.icon" :size="22" /></span>
      <div><h2>{{ accounts.title }}</h2><p>{{ accounts.description }}</p></div>
      <AppIcon name="chevron" :size="16" />
    </router-link>
  </div>
</template>

<style scoped>
.accounts-entry { display: flex; align-items: center; gap: 12px; width: min(100%, 420px); }
.accounts-entry .entry-icon { margin-bottom: 0; flex-shrink: 0; }
.accounts-entry div { flex: 1; }
.accounts-entry h2 { margin: 0; font-size: 15px; }
.accounts-entry p { margin-top: 4px; font-size: 13px; }
</style>
