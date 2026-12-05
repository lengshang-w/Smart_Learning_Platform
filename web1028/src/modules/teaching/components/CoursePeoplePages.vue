<script setup>
import { computed, ref, watch } from 'vue'

const props = defineProps({ items: { type: Array, required: true }, label: { type: String, required: true } })
const pageSize = 12
const page = ref(1)
const pageCount = computed(() => Math.max(1, Math.ceil(props.items.length / pageSize)))
const visible = computed(() => props.items.slice((page.value - 1) * pageSize, page.value * pageSize))
watch(pageCount, count => { page.value = Math.min(page.value, count) })
</script>

<template>
  <template v-if="items.length">
    <slot :rows="visible" />
    <nav class="teacher-actions pagination" :aria-label="label">
      <span>第 {{ page }} 页 / 共 {{ pageCount }} 页</span>
      <button type="button" class="secondary-button" :disabled="page <= 1" @click="page--">上一页</button>
      <button type="button" class="secondary-button" :disabled="page >= pageCount" @click="page++">下一页</button>
    </nav>
  </template>
</template>

<style scoped>
.pagination { justify-content: flex-end; margin-top: 14px; font-size: 13px; }
</style>
