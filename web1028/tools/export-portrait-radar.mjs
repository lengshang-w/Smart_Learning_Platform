import { mkdir, writeFile } from 'node:fs/promises'
import { fileURLToPath } from 'node:url'
import { AXES, buildRadarSvg } from '../src/modules/student/learning/radar.js'
const directory = new URL('../../docs/zrj/画像雷达图1109/', import.meta.url)
await mkdir(directory, { recursive: true })
const definitions = [
  ['完整示例', [80, 80, 75, 71.4, 63.8], '示例数据 · 仅演示图形，不是实际学生评分'],
  ['部分数据示例', [null, null, 75, 71.4, null], '示例数据 · 假设已接入有效计划，仅两项可计算'],
  ['当前缺失态', [null, null, null, null, null], '状态示意 · 计划、测验和探究评分尚未接入'],
]
const charts = definitions.map(([name, scores, subtitle]) => {
  const metrics = AXES.map((axis, i) => ({ ...axis, value: scores[i], ready: scores[i] !== null }))
  return { name, svg: buildRadarSvg(metrics, { title: '五维学习画像 · ' + name, subtitle }) }
})
for (const { name, svg } of charts) await writeFile(new URL(name + '.svg', directory), svg)
const html = `<!doctype html><html lang="zh-CN"><meta charset="utf-8"><meta name="viewport" content="width=device-width,initial-scale=1"><title>五维学习画像 · 雷达图设计</title>
<style>*{box-sizing:border-box}body{margin:0;padding:40px 24px;background:#f2f5fa;color:#25334d;font:15px/1.8 "Microsoft YaHei",sans-serif}main{max-width:1120px;margin:auto}header{margin-bottom:28px}h1{font-size:30px;line-height:1.4}p{color:#62718a}.tag{font-size:12px;letter-spacing:2px;color:#4267cc}nav{display:flex;gap:10px;flex-wrap:wrap;margin-bottom:20px}button{padding:10px 18px;border:1px solid #d4dceb;border-radius:9px;background:white;color:#25334d;cursor:pointer;font:inherit}button[aria-pressed=true]{background:#4267cc;color:white;border-color:#4267cc}.layout{display:grid;grid-template-columns:minmax(0,2fr) minmax(240px,1fr);gap:24px;background:white;padding:24px;border-radius:18px}#chart svg{width:100%;height:auto;display:block}aside{padding:12px}aside h2{font-size:20px}.fact{background:#f2f5fa;padding:14px 18px;border-radius:9px;margin:12px 0}.actions{display:flex;gap:12px;flex-wrap:wrap;margin-top:18px}footer{font-size:12px;margin-top:24px;color:#62718a}@media(max-width:850px){.layout{grid-template-columns:1fr;padding:12px}body{padding:24px 12px}}</style>
<main><header><span class="tag">A · LEARNING PORTRAIT / V2.0</span><h1>五维看状态，证据解释每个分数</h1><p>雷达展示标准化维度；累计时长、近 7 天有效学习日与单知识点掌握另列明细。</p></header>
<nav>${charts.map((chart, i) => `<button data-index="${i}" aria-pressed="${i === 0}">${chart.name}</button>`).join('')}</nav>
<section class="layout"><div><div id="chart">${charts[0].svg}</div><div class="actions"><button id="svg">导出 SVG</button><button id="png">导出 PNG（2 倍）</button></div></div><aside><h2>阅读这张图</h2><p>知识掌握与测验表现来自评估；学习投入与规律性来自计划和行为；探究深度来自已确认的任务评分。</p><div class="fact">完整示例：五项都有可信输入时才闭合。</div><div class="fact">部分数据：只标出可计算的轴，缺失不补零。</div><div class="fact">暂无评分：保留五维位置，真实学习明细仍可查看。</div><p>五项不能相加成总分，不使用面积评价或排名。不同规则、课程范围和观察窗口不能直接横向比较。</p></aside></section>
<footer>设计样图，所有示例分数为人工指定，并非真实学生数据。规则参数是课设首版约定，尚未经过教学数据验证。可直接双击本 HTML 使用，无网络依赖。</footer></main>
<script>const charts=${JSON.stringify(charts).replace(/</g, '\u003c')};let current=0;const node=document.getElementById('chart');document.querySelectorAll('[data-index]').forEach(button=>button.onclick=()=>{current=Number(button.dataset.index);node.innerHTML=charts[current].svg;document.querySelectorAll('[data-index]').forEach(b=>b.setAttribute('aria-pressed',String(b===button)))});function save(blob,extension){const url=URL.createObjectURL(blob),a=document.createElement('a');a.href=url;a.download=charts[current].name+'.'+extension;a.click();setTimeout(()=>URL.revokeObjectURL(url),1000)}document.getElementById('svg').onclick=()=>save(new Blob([charts[current].svg],{type:'image/svg+xml;charset=utf-8'}),'svg');document.getElementById('png').onclick=()=>{const blob=new Blob([charts[current].svg],{type:'image/svg+xml;charset=utf-8'}),url=URL.createObjectURL(blob),img=new Image();img.onload=()=>{const canvas=document.createElement('canvas');canvas.width=1440;canvas.height=1080;canvas.getContext('2d').drawImage(img,0,0,1440,1080);URL.revokeObjectURL(url);canvas.toBlob(b=>save(b,'png'),'image/png')};img.onerror=()=>{URL.revokeObjectURL(url);alert('PNG 导出失败，请先导出 SVG。')};img.src=url};</script></html>`
await writeFile(new URL('index.html', directory), html)
console.log('Generated SVG and standalone gallery: ' + fileURLToPath(directory))
