<script setup>
defineProps({ token: { type: Object, required: true } })
</script>
<template>
  <pre v-if="token.type === 'pre'"><code>{{ token.text }}</code></pre>
  <code v-else-if="token.type === 'code'">{{ token.text }}</code>
  <strong v-else-if="token.type === 'strong'"><AnswerToken v-for="(child, index) in token.children" :key="index" :token="child" /></strong>
  <span v-else-if="token.type === 'math'" :class="token.display ? 'math-display' : 'math-inline'" v-html="token.html" />
  <span v-else>{{ token.text }}</span>
</template>
