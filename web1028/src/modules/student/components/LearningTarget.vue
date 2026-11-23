<script setup>
import { onMounted,ref } from 'vue'
import { learningRequest } from '../learning/api.js'
const minutes=ref(30),items=ref([]),error=ref(''),busy=ref(false)
const emit=defineEmits(['changed'])
async function load(){try{items.value=(await learningRequest('/api/student/learning-target')).items;if(items.value.length)minutes.value=items.value[0].minutes}catch(e){error.value=e.message}}
async function save(){busy.value=true;error.value='';try{items.value=(await learningRequest('/api/student/learning-target',{minutes:minutes.value})).items;emit('changed')}catch(e){error.value=e.message}finally{busy.value=false}}
onMounted(load)
</script>
<template><section class="panel target"><h2>我的每日学习时长目标</h2><p>这是你希望每天视频学习与测验活动的去重时长，用于画像中的学习投入与规律性评价，从明天生效。修改不会改变每日排期预算，历史画像保留原口径。</p><form @submit.prevent="save"><label>每日目标（分钟） <input v-model.number="minutes" type="number" min="1" max="1440" step="1" required></label><button class="secondary-button" :disabled="busy">保存学习目标</button></form><p v-if="items.length">最新目标 {{ items[0].minutes }} 分钟／天，{{ items[0].effectiveDate }} 起生效。</p><p v-else>尚未设置目标，投入与规律性暂不可计算。</p><p>投入需至少一个完整观察日，规律性需至少五个完整计划日。平台采集服务未完整运行的日期会提示数据缺口；离线学习不计入。</p><p v-if="error" role="alert">{{ error }}</p></section></template>
<style scoped>.target{padding:24px;margin:20px 0}.target form{display:flex;gap:16px;align-items:center;flex-wrap:wrap}.target input{width:95px;padding:8px;border:1px solid var(--line);border-radius:6px}.target p{font-size:13px;color:var(--muted);line-height:1.8}</style>
