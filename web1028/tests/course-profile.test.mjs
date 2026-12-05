import test from 'node:test'
import assert from 'node:assert/strict'
import { metricValue, profileLocation, profileScope, quizTitle, sectionStudentRows, sectionSubmission } from '../src/modules/teaching/courseProfile.js'

test('profile links retain their scope and locate the originating row on return', () => {
  assert.equal(profileLocation('course-1', 'chapter-1', 'section-1').path,
    '/teacher/portraits/course-1/chapters/chapter-1/sections/section-1')
  assert.deepEqual(profileLocation('course-1', '', '', 'chapter-1'), {
    path: '/teacher/portraits', query: { courseId: 'course-1' }, hash: '#profile-row-chapter-1',
  })
  assert.equal(profileLocation('course-1', 'chapter-1', '', 'section-1').hash, '#profile-row-section-1')
})

test('a chapter only exposes its own sections and rejects a sibling section URL', () => {
  const profile = {
    chapters: [{ chapterId: 'first' }, { chapterId: 'second' }],
    sections: [{ chapterId: 'first', sectionId: 'one' }, { chapterId: 'second', sectionId: 'two' }],
  }
  assert.deepEqual(profileScope(profile, 'first', '').sections, [profile.sections[0]])
  assert.equal(profileScope(profile, 'second', 'two').current, profile.sections[1])
  assert.equal(profileScope(profile, 'first', 'two').current, undefined)
  assert.equal(profileScope(profile, 'deleted', '').current, undefined)
})

test('student rows retain zero scores, missing submissions, and an unpublished quiz as distinct states', () => {
  const section = { students: [{ studentId: 'first' }, { studentId: 'second' }] }
  const quiz = { publishedQuiz: { title: '小节测验' }, submittedStudents: 1, expectedStudents: 2,
    students: [{ studentId: 'second', score: 0, maxScore: 10, rate: 0 }] }
  assert.equal(quizTitle(quiz), '小节测验')
  assert.equal(sectionSubmission({ ...quiz, submittedStudents: 0, students: [] }), '0 / 2')
  assert.equal(sectionSubmission({ expectedStudents: 2, submittedStudents: 0, students: [] }), '暂无测验')
  const [first, second] = sectionStudentRows(section, quiz)
  assert.equal(first.attempt, undefined)
  assert.equal(second.attempt.score, 0)
  assert.equal(metricValue({ ready: true, value: 0 }), '0.0%')
  assert.equal(metricValue({ ready: false, value: null }), '暂不可计算')
})
