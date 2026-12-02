<script setup>
import { computed } from 'vue'
import 'katex/dist/katex.min.css'
import { answerTokens } from '../answerTokens.js'
import AnswerToken from './AnswerToken.vue'
const props = defineProps({ text: { type: String, default: '' } })
const tokens = computed(() => answerTokens(props.text))
</script>
<template><div class="answer-text"><AnswerToken v-for="(token, index) in tokens" :key="index" :token="token" /></div></template>
<style scoped>
.answer-text{white-space:pre-wrap;overflow-wrap:anywhere;font-size:14px;line-height:1.9;color:var(--ink);min-width:0}.answer-text :deep(pre){overflow:auto;background:#f4f5fa;padding:14px;border-radius:8px;white-space:pre}.answer-text :deep(code){font-family:Consolas,monospace;font-size:.92em;background:#f1f0fa;padding:2px 4px;border-radius:4px}.answer-text :deep(pre code){padding:0;background:none}.answer-text :deep(.math-display){display:block;max-width:100%;overflow-x:auto;overflow-y:hidden;white-space:normal;margin:12px 0;padding:4px 0}.answer-text :deep(.katex-display){margin:0}.answer-text :deep(.katex){white-space:normal;overflow-wrap:normal}.answer-text :deep(.math-display .katex-display>.katex){display:block;width:max-content;min-width:100%;text-align:center}
</style>
