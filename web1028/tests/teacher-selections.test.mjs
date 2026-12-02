import test from 'node:test'
import assert from 'node:assert/strict'
import { createTeacherSelection, clearTeacherSelections } from '../src/auth/teacherSelections.js'

function storage() {
  const value = {}
  Object.defineProperties(value, {
    getItem: { value: key => value[key] ?? null },
    setItem: { value: (key, text) => { value[key] = text } },
    removeItem: { value: key => { delete value[key] } },
  })
  return value
}
const categories = [{ categoryId: 'a' }, { categoryId: 'b' }]

test('selections survive recreation and remain separate by user and page', () => {
  const data = storage(), provider = () => data
  createTeacherSelection('teacher1', 'courses', provider).save({ categoryId: 'a', courseId: 'course', sectionId: 'section' })
  assert.deepEqual(createTeacherSelection('teacher1', 'courses', provider).read(), { categoryId: 'a', courseId: 'course', sectionId: 'section' })
  assert.equal(createTeacherSelection('teacher2', 'courses', provider).read().categoryId, '')
  assert.equal(createTeacherSelection('teacher1', 'documents', provider).read().categoryId, '')
})

test('validates cached categories and prioritizes explicit navigation even if invalid', () => {
  const data = storage(), memory = createTeacherSelection('teacher', 'courses', () => data)
  memory.save({ categoryId: 'a', courseId: 'old-course', sectionId: 'old-section' })
  assert.equal(memory.category({}, categories), 'a')
  assert.equal(memory.category({ categoryId: 'b' }, categories), 'b')
  assert.equal(memory.read().courseId, '')
  assert.equal(memory.category({ categoryId: 'removed' }, categories), '')
  memory.save({ categoryId: 'removed', courseId: 'old-course' })
  assert.equal(memory.category({}, categories), '')
  assert.equal(memory.read().courseId, '')
})

test('unavailable storage and malformed cache do not break page operations', () => {
  const data = storage(), memory = createTeacherSelection('teacher', 'documents', () => data)
  memory.save({ categoryId: 'a' })
  data[Object.keys(data)[0]] = '{bad'
  assert.equal(memory.read().categoryId, '')
  const blocked = createTeacherSelection('teacher', 'documents', () => { throw Error('blocked') })
  blocked.save({ categoryId: 'a' })
  assert.equal(blocked.category({ categoryId: 'b' }, categories), 'b')
  assert.doesNotThrow(() => clearTeacherSelections(() => { throw Error('blocked') }))
})

test('clearing selection memory preserves other session data and anonymous writes are ignored', () => {
  const data = storage()
  data['learning-outbox'] = 'keep'
  createTeacherSelection('teacher', 'video', () => data).save({ categoryId: 'a' })
  createTeacherSelection('teacher', 'courses', () => data).save({ courseId: 'course' })
  clearTeacherSelections(() => data)
  assert.deepEqual(Object.keys(data), ['learning-outbox'])
  createTeacherSelection('', 'video', () => data).save({ categoryId: 'b' })
  assert.deepEqual(Object.keys(data), ['learning-outbox'])
})
