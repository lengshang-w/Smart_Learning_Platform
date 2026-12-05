<script setup>
import { ref, useId } from 'vue'

defineProps({ title: { type: String, required: true } })
const dialog = ref(null)
const headingId = useId()
</script>

<template>
  <button type="button" class="icon-button is-round help-button" :aria-label="title" :title="title" aria-haspopup="dialog"
    @click="dialog?.showModal()">?</button>
  <dialog ref="dialog" class="help-dialog" :aria-labelledby="headingId">
    <header>
      <h2 :id="headingId">{{ title }}</h2>
      <button type="button" class="secondary-button" autofocus @click="dialog?.close()">关闭</button>
    </header>
    <slot />
  </dialog>
</template>

<style scoped>
.help-button { font-size: .85rem; }
.help-dialog { box-sizing: border-box; width: min(calc(100% - 32px), 560px); max-height: calc(100vh - 40px); margin: auto; padding: 18px 20px; border: 1px solid var(--control-border); border-radius: 12px; color: var(--ink); background: var(--surface); }
.help-dialog::backdrop { background: rgb(30 35 54 / .45); }
header { display: flex; justify-content: space-between; align-items: center; gap: 8px; }
h2 { margin: 0; font-size: 1.15rem; }
:slotted(ul) { padding-left: 1.25rem; }
</style>
