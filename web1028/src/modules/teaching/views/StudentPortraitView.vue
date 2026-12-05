<script setup>
import { computed } from 'vue'
import { useRoute } from 'vue-router'
import PortraitView from '../../student/views/PortraitView.vue'

const route = useRoute()
const returnLocation = computed(() => {
  const page = typeof route.query.page === 'string' && /^\d{1,6}$/.test(route.query.page) ? route.query.page : undefined
  return { path: '/teacher/results', query: { page } }
})
</script>

<template>
  <PortraitView :key="route.params.studentId" :student-id="route.params.studentId" :return-to="returnLocation" />
</template>
