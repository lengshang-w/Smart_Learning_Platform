import test from 'node:test'
import assert from 'node:assert/strict'
import { readFileSync } from 'node:fs'
import vm from 'node:vm'
import { computed, ref } from 'vue'

const component = readFileSync(new URL('../src/modules/resources/components/ReanalysisDialog.vue', import.meta.url), 'utf8')
const setup = component.match(/<script setup>([\s\S]*?)<\/script>/)[1].replace(/^import .*$/gm, '')
function harness(reanalysis = true) {
  const requests = [], emitted = [], failures = []
  const context = vm.createContext({ ref, computed, defineProps: () => ({ videoId: 'video', categoryId: 'category', reanalysis }),
    defineEmits: () => (...args) => emitted.push(args), onMounted: () => {},
    crypto: { randomUUID: (() => { let id = 0; return () => `key-${++id}` })() },
    teachingRequest: async (path, options) => {
      requests.push({ path, ...options })
      if (!options) return { knowledgeSet: { revision: requests.length, points: [{ pointId: 'p1', name: '逆矩阵' }, { pointId: 'p2', name: '矩阵秩' }] } }
      if (failures.length) throw failures.shift()
      return { taskId: 'task' }
    } })
  vm.runInContext(setup + '\nglobalThis.form = { load, submit, mode, selected, search, visiblePoints, revision, requirements, error }', context)
  return { form: context.form, requests, emitted, failures }
}

test('initial analysis defaults to all candidates with optional requirements empty', async () => {
  const { form, requests, emitted } = harness(false)
  await form.load()
  assert.equal(form.mode.value, 'all')
  assert.equal(form.requirements.value, '')
  assert.equal(requests.length, 1, 'opening settings does not create a task')
  await form.submit()
  assert.equal(requests[1].path, '/api/resources/videos/video/analysis-tasks')
  assert.equal(requests[1].body.additionalRequirements, '')
  assert.equal('selectedPointIds' in requests[1].body, false)
  assert.deepEqual(emitted, [['created']])
})

test('initial analysis also submits selected subset and additional requirements', async () => {
  const { form, requests } = harness(false)
  await form.load()
  form.mode.value = 'subset'; form.selected.value = ['p1']; form.requirements.value = '说明成立条件'
  await form.submit()
  assert.deepEqual([...requests[1].body.selectedPointIds], ['p1'])
  assert.equal(requests[1].body.additionalRequirements, '说明成立条件')
})

test('opening reads latest candidates; subset submission sends stable IDs and revision', async () => {
  const { form, requests, emitted } = harness()
  await form.load()
  assert.equal(requests.length, 1)
  form.mode.value = 'subset'; form.selected.value = ['p2']; form.requirements.value = '  重点说明条件  '
  form.search.value = '逆矩阵'
  assert.equal(form.visiblePoints.value.length, 1)
  await form.submit()
  assert.deepEqual(JSON.parse(JSON.stringify(requests[1].body)), {
    categoryId: 'category', knowledgeRevision: 1, selectedPointIds: ['p2'], additionalRequirements: '重点说明条件', requestKey: 'key-1' })
  assert.deepEqual(emitted, [['created']])
})

test('empty custom subset is blocked while all mode omits selectedPointIds', async () => {
  const { form, requests } = harness()
  await form.load(); form.mode.value = 'subset'; await form.submit()
  assert.equal(requests.length, 1)
  assert.match(form.error.value, /至少选择/)
  form.mode.value = 'all'; await form.submit()
  assert.equal('selectedPointIds' in requests[1].body, false)
})

test('network retry reuses key; editing input generates a new key', async () => {
  const { form, requests, failures } = harness()
  await form.load(); failures.push(new Error('network')); await form.submit()
  failures.push(new Error('network')); await form.submit()
  assert.equal(requests[1].body.requestKey, requests[2].body.requestKey)
  form.requirements.value = '新的要求'; await form.submit()
  assert.notEqual(requests[2].body.requestKey, requests[3].body.requestKey)
})

test('revision conflict refreshes candidates and waits for explicit reconfirmation', async () => {
  const { form, requests, emitted, failures } = harness()
  await form.load(); failures.push(Object.assign(new Error('stale'), { code: 'KNOWLEDGE_REVISION_CHANGED' }))
  await form.submit()
  assert.equal(requests.length, 3)
  assert.equal(form.revision.value, 3)
  assert.equal(emitted.length, 0)
  assert.match(form.error.value, /再次确认/)
  await form.submit()
  assert.equal(requests[3].body.knowledgeRevision, 3)
  assert.notEqual(requests[1].body.requestKey, requests[3].body.requestKey)
})
