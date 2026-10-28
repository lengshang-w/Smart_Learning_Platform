<script setup>
import { sessionUser } from '../../auth/session'
</script>
<template><div class="page-container"><section class="panel not-found"><p class="eyebrow">404 / PAGE NOT FOUND</p><h1>这个页面还不存在</h1><p>请通过工作区导航选择页面。</p><router-link class="primary-button" :to="sessionUser ? `/${sessionUser.role}/home` : '/login'">返回我的工作区</router-link></section></div></template>
