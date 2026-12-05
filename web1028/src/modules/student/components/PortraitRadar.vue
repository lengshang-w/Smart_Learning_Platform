<script setup>
import { computed } from 'vue'
import { buildRadarSvg, radarData } from '../learning/radar.js'
const props = defineProps({ metrics: { type: Array, default: () => [] }, version: { type: String, default: '' }, showDefaults: { type: Boolean, default: true } })
const svg = computed(() => buildRadarSvg(props.metrics, { subtitle: `${props.version} · 统计窗口见各项明细` }))
const readyCount = computed(() => radarData(props.metrics).filter(item => item.ready).length)
function download() {
  const url = URL.createObjectURL(new Blob([svg.value], { type: 'image/svg+xml;charset=utf-8' }))
  const anchor = document.createElement('a'); anchor.href = url; anchor.download = '五维学习画像.svg'; anchor.click()
  setTimeout(() => URL.revokeObjectURL(url), 1000)
}
</script>
<template>
  <section class="panel radar-section" aria-label="五维学习画像雷达图">
    <div class="radar-image" v-html="svg"></div>
    <div class="radar-guide"><span class="eyebrow">LEARNING PORTRAIT</span><h2>看清状态，也看清依据</h2><p class="radar-count"><strong>{{ readyCount }}</strong> / 5 项可计算</p><p>知识掌握和测验表现反映评估结果；投入与规律性描述学习行为；探究深度根据学生提交的结构化过程记录计算。</p><p v-if="showDefaults">蓝色点为实测值，橙色点为默认展示值。虚线围合区域包含证据不足的维度。各维度独立解释，参数为课设拟定参数。</p><p v-else>蓝色点为实测值，待验证维度留空。</p><button class="secondary-button" @click="download">导出 SVG</button></div>
  </section>
</template>
<style scoped>
.radar-section{display:grid;grid-template-columns:minmax(0,2fr) minmax(220px,1fr);gap:24px;padding:24px;margin-bottom:20px;align-items:center}.radar-image{min-width:0}.radar-image :deep(svg){display:block;width:100%;height:auto}.radar-guide h2{font-size:20px;line-height:1.5}.radar-guide p{font-size:13px;color:var(--muted);line-height:1.9}.radar-count strong{font-size:36px;color:var(--brand);font-weight:600}.radar-guide button{margin-top:12px}@media(max-width:1050px){.radar-section{grid-template-columns:1fr}.radar-guide{padding:0 10px 10px}.radar-section{padding:14px}}@media print{button{display:none}}
</style>
