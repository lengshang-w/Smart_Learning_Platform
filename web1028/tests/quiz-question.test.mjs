import test from 'node:test'
import assert from 'node:assert/strict'
import { questionOptions, questionAnswer } from '../src/modules/teaching/questionFormat.js'

test('question bank option IDs map to visible answer letters, including UUIDs from the creation page', () => {
  const question = {
    options: [{ option_id: 'choice-alpha-uuid', text: '甲' }, { option_id: 'choice-beta-uuid', text: '乙' }],
    answer: { correct_option_ids: ['choice-beta-uuid'] },
    correctOptionIds: ['choice-beta-uuid'],
  }
  assert.deepEqual(questionOptions(question).map(option => [option.label, option.text]), [['A', '甲'], ['B', '乙']])
  assert.equal(questionAnswer(question), 'B')
  assert.equal(questionAnswer({ ...question, correctOptionIds: ['choice-alpha-uuid', 'choice-beta-uuid'] }), 'A、B')
  assert.equal(questionAnswer({ ...question, correctOptionIds: undefined }), 'B')
})

test('legacy answers remain readable and missing answers render empty', () => {
  assert.equal(questionAnswer({ options: ['甲', '乙'], answer: 'A' }), 'A')
  assert.equal(questionAnswer({ answer: ['A', 'D'] }), 'A、D')
  assert.equal(questionAnswer({ answer: null }), '')
  assert.equal(questionAnswer({}), '')
})
