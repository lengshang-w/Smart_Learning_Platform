export function supportsPortraitDetails(ruleVersion) {
  return /^learning-portrait-v2\.[0-6]$/.test(ruleVersion)
}

export const AXES = [
  { key: 'knowledge', label: '知识掌握', group: '学习结果' },
  { key: 'quiz', label: '测验表现', group: '学习结果' },
  { key: 'engagement', label: '学习投入', group: '学习行为' },
  { key: 'stability', label: '学习规律性', group: '学习行为' },
  { key: 'inquiry', label: '探究深度', group: '任务表现' },
]
const escape = value => String(value ?? '').replace(/[&<>"']/g, c => ({ '&': '&amp;', '<': '&lt;', '>': '&gt;', '"': '&quot;', "'": '&#39;' })[c])
const point = (i, radius) => [360 + Math.sin(i * Math.PI * 2 / 5) * radius, 286 - Math.cos(i * Math.PI * 2 / 5) * radius]
const pair = p => p.map(n => n.toFixed(2)).join(',')
export function radarData(metrics = []) {
  return AXES.map(axis => {
    const item = metrics.find(item => item.key === axis.key)
    const ready = item?.ready === true && Number.isFinite(item.value) && item.value >= 0 && item.value <= 100
    const isDefault = !ready && item?.isDefault === true && Number.isFinite(item.displayValue) && item.displayValue >= 0 && item.displayValue <= 100
    return { ...axis, ready, isDefault, value: ready ? item.value : isDefault ? item.displayValue : null, reason: item?.reason || '尚无可用评分' }
  })
}
export function buildRadarSvg(metrics, { title = '五维学习画像', subtitle = '个人画像 · 各维度独立解释' } = {}) {
  const axes = radarData(metrics), count = axes.filter(d => d.ready).length
  const hasDefaults = axes.some(axis => axis.isDefault)
  const hasArea = axes.every(axis => axis.value !== null)
  const rings = [20, 40, 60, 80, 100].map(score => `<polygon points="${axes.map((_, i) => pair(point(i, 166 * score / 100))).join(' ')}" fill="none" stroke="#dee5ef"/><text x="366" y="${286 - 166 * score / 100 - 4}" fill="#7b8799" font-size="10">${score}</text>`).join('')
  const spokes = axes.map((_, i) => `<line x1="360" y1="286" x2="${point(i, 166)[0]}" y2="${point(i, 166)[1]}" stroke="#dee5ef"/>`).join('')
  const area = hasArea ? `<polygon data-radar-area="true" points="${axes.map((axis, i) => pair(point(i, 166 * axis.value / 100))).join(' ')}" fill="#5276d6" fill-opacity="${hasDefaults ? '.23' : '.30'}" stroke="#4267cc" stroke-width="2.5" stroke-linejoin="round"${hasDefaults ? ' stroke-dasharray="7 5"' : ''}/>` : ''
  const dots = axes.map((axis, i) => {
    if (axis.value === null) return ''
    const [x, y] = point(i, 166 * axis.value / 100)
    return `<circle data-score="${escape(axis.key)}" cx="${x}" cy="${y}" r="5.5" fill="${axis.isDefault ? '#c17c25' : '#4267cc'}" stroke="white" stroke-width="2"><title>${escape(axis.label)}：${axis.value.toFixed(1)} / 100${axis.isDefault ? ' 默认值·证据不足' : ''}</title></circle>`
  }).join('')
  const labels = axes.map((axis, i) => {
    const [x, y] = point(i, 218)
    const color = axis.ready ? '#4267cc' : axis.isDefault ? '#8d5919' : '#67748a'
    return `<text x="${x}" y="${y}" text-anchor="middle" fill="#25334d" font-size="16" font-weight="600">${escape(axis.label)}</text><text data-label="${axis.key}" x="${x}" y="${y + 23}" text-anchor="middle" font-size="14" fill="${color}">${axis.ready ? axis.value.toFixed(1) + ' / 100' : axis.isDefault ? axis.value.toFixed(1) + ' 默认值' : '— 待验证'}</text>`
  }).join('')
  const note = hasArea
    ? hasDefaults ? `${count}/5 项可计算 · 虚线围合区域包含橙色默认值。` : '各轴均为 0–100 分；不计算综合总分，不用面积排名。'
    : hasDefaults ? '缺失维度留空 · 蓝色为实测值，橙色为默认展示值。' : '待验证维度留空 · 蓝色为实测值。'
  const descriptions = axes.map(axis => {
    const value = axis.value === null ? '待验证' : axis.value.toFixed(1)
    return `${axis.label}：${value}${axis.isDefault ? '，默认值·证据不足' : ''}`
  })
  return `<svg xmlns="http://www.w3.org/2000/svg" viewBox="0 0 720 540" role="img" aria-label="${escape(title + '。' + descriptions.join('；'))}"><rect width="720" height="540" rx="18" fill="#fbfcff"/><g font-family="Microsoft YaHei, PingFang SC, sans-serif"><text x="28" y="30" font-size="18" font-weight="600" fill="#25334d">${escape(title)}</text><text x="28" y="51" font-size="12" fill="#67748a">${escape(subtitle)}</text>${rings}${spokes}${area}${dots}${labels}<text x="360" y="520" text-anchor="middle" fill="#67748a" font-size="12">${note}</text></g></svg>`
}
