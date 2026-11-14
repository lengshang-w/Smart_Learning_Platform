<script setup>
import { computed } from 'vue'
const props = defineProps({ text: { type: String, default: '' } })
const chunks = computed(() => props.text.split(/(```[\s\S]*?```)/g).map(part => part.startsWith('```') && part.endsWith('```')
  ? { code: true, text: part.slice(3, -3).replace(/^[\w+-]*\n/, '') }
  : { tokens: part.split(/(\*\*[^*]+\*\*|`[^`\n]+`)/g).map(text => text.startsWith('**') && text.endsWith('**')
    ? { type: 'strong', text: text.slice(2, -2) } : text.startsWith('`') && text.endsWith('`') && text.length > 1
      ? { type: 'code', text: text.slice(1, -1) } : { type: 'span', text }) }))
</script>
<template><div class="answer-text"><template v-for="(chunk, index) in chunks" :key="index"><pre v-if="chunk.code"><code>{{ chunk.text }}</code></pre><template v-else><component :is="token.type" v-for="(token, i) in chunk.tokens" :key="i">{{ token.text }}</component></template></template></div></template>
<style scoped>
.answer-text{white-space:pre-wrap;overflow-wrap:anywhere;font-size:14px;line-height:1.9;color:var(--ink)}pre{overflow:auto;background:#f4f5fa;padding:14px;border-radius:8px;white-space:pre}code{font-family:Consolas,monospace;font-size:.92em;background:#f1f0fa;padding:2px 4px;border-radius:4px}pre code{padding:0;background:none}
</style>
