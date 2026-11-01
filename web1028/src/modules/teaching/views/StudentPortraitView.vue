<script setup>
import { useRoute } from 'vue-router'
import LearningPortrait from '../../student/components/LearningPortrait.vue'
const route = useRoute()
</script>
<template><div class="page-container"><div class="page-heading"><div><p class="eyebrow">STUDENT LEARNING</p><h1>学生画像与证据</h1><p class="page-description">与学生端使用同一份计算结果和证据记录。</p></div><router-link to="/teacher/results" class="secondary-button">返回学生列表</router-link></div><LearningPortrait :key="route.params.studentId" :student-id="route.params.studentId" /></div></template>
