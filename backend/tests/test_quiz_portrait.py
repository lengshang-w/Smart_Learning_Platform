import unittest,json
from types import SimpleNamespace
from unittest.mock import patch
from fastapi.testclient import TestClient
from fastapi import HTTPException
from backend.app.core.auth import COOKIE
from backend.app.modules.student.quiz_analytics import course_report
from backend.app.modules.student.router import student_portrait
import test_quiz_pathway as fixture


class QuizPortraitTests(unittest.TestCase):
    start=fixture.QuizPathwayTests.start
    payload=fixture.QuizPathwayTests.payload
    submit=fixture.QuizPathwayTests.submit
    def setUp(self):
        fixture.QuizPathwayTests.setUp(self)
        self.app.state.learning_service=self.learning

    def test_real_quiz_axis_snapshot_and_retry(self):
        before=self.learning.portrait('demo-student')
        self.assertFalse(next(a for a in before['radar'] if a['key']=='quiz')['ready'])
        a=self.submit(single=['choice-beta'])
        p=self.learning.portrait('demo-student')
        axis=next(a for a in p['radar'] if a['key']=='quiz')
        self.assertEqual(axis['value'],40)
        self.assertEqual(axis['evidenceRefs'],[a['attemptId']])
        self.assertEqual(self.learning.portrait('demo-student')['snapshotId'],p['snapshotId'])
        self.start('draft')
        self.assertEqual(self.learning.portrait('demo-student')['snapshotId'],p['snapshotId'])
        self.submit('draft',single=['choice-beta'],multiple=['choice-alpha','choice-gamma'])
        newer=self.learning.portrait('demo-student')
        self.assertEqual(next(a for a in newer['radar'] if a['key']=='quiz')['value'],100)
        self.assertNotEqual(newer['snapshotId'],p['snapshotId'])
        with self.db.connection() as c:
            old=json.loads(c.execute('SELECT content_json FROM student_portrait_snapshots WHERE snapshot_id=?',(p['snapshotId'],)).fetchone()[0])
        self.assertEqual(next(a for a in old['radar'] if a['key']=='quiz')['value'],40)
        self.assertFalse(next(a for a in newer['radar'] if a['key']=='knowledge')['ready'])

    def test_teacher_scope_metrics_and_evidence(self):
        before=course_report(self.db,self.cid,teacher=self.teacher)['sections'][0]
        self.assertEqual(before['publishedQuiz']['quizId'],self.qid)
        self.assertTrue(before['publishedQuiz']['title'])
        self.assertEqual(before['submittedStudents'],0)
        self.submit(single=['choice-beta'])
        report=course_report(self.db,self.cid,teacher=self.teacher)
        self.assertEqual(report['quiz']['value'],.4)
        self.assertEqual(report['submission'],dict(gradedQuizzes=1,publishedQuizzes=1))
        self.assertEqual(report['sections'][0]['submittedStudents'],1)
        self.assertEqual(report['students'][0]['points'][0]['percentage'],100)
        with self.assertRaises(HTTPException):course_report(self.db,self.cid,teacher='demo-admin')
        with self.assertRaises(HTTPException):course_report(self.db,self.cid,teacher=self.teacher,section='other-section')
        self.enrollment.leave('demo-student',self.cid,1)
        self.assertFalse(course_report(self.db,self.cid,teacher=self.teacher)['quiz']['ready'])
        self.assertTrue(self.learning.portrait('demo-student')['quizSummary']['ready'])
        self.teaching.unpublish_course(self.cid)
        self.assertIsNone(course_report(self.db,self.cid,teacher=self.teacher)['sections'][0]['publishedQuiz'])

    def test_roster_missing_is_not_zero_and_submitted_mean(self):
        with self.db.transaction() as c:
            original=dict(c.execute("SELECT * FROM users WHERE user_id='demo-student'").fetchone())
            for sid in ['second','third']:
                row={**original,'user_id':sid,'username':sid}
                c.execute(f"INSERT INTO users ({','.join(row)}) VALUES ({','.join('?' for _ in row)})",tuple(row.values()))
        for sid in ['second','third']:self.enrollment.add(self.cid,sid,self.teacher)
        self.submit(single=['choice-beta'])
        a=self.student.start('second',self.qid,'second')
        self.student.write('second',a['attemptId'],self.payload(single=['choice-beta'],multiple=['choice-alpha','choice-gamma']),True)
        report=course_report(self.db,self.cid,teacher=self.teacher)
        self.assertEqual(report['quiz']['value'],.7)
        self.assertEqual(report['sections'][0]['expectedStudents'],3)
        self.assertEqual(report['sections'][0]['submittedStudents'],2)
        self.assertEqual(report['sections'][0]['missingStudentIds'],['third'])

    def test_teacher_portrait_exposes_name_only_for_an_accessible_student(self):
        request = SimpleNamespace(app=self.app)
        student_id = 'demo-student'
        with self.db.connection() as connection:
            name = connection.execute('SELECT name FROM users WHERE user_id=?', (student_id,)).fetchone()[0]
        result = student_portrait(student_id, request, user={'id': self.teacher})
        self.assertEqual(result['studentName'], name)
        self.assertEqual(student_portrait(student_id, request, result['snapshotId'], user={'id': self.teacher})['studentName'], name)
        self.enrollment.leave(student_id, self.cid, 1)
        with self.assertRaises(HTTPException) as denied:
            student_portrait(student_id, request, user={'id': self.teacher})
        self.assertEqual(denied.exception.status_code, 404)

    def test_window_and_zero_are_not_missing(self):
        with patch('backend.app.modules.student.quizzes.utc_now',return_value='2020-01-01T00:00:00.000Z'):self.submit()
        self.assertFalse(self.learning.portrait('demo-student')['quizSummary']['ready'])
        self.submit('current')
        summary=self.learning.portrait('demo-student')['quizSummary']
        self.assertTrue(summary['ready'])
        self.assertEqual(summary['value'],0)

    def test_teacher_http_and_personal_quiz_data_not_leaked(self):
        from backend.app.modules.teaching.gateway import CourseTeachingGateway
        self.learning.teaching = CourseTeachingGateway(self.teaching)
        self.submit()
        with TestClient(self.app) as client:
            url=f'/api/teacher/courses/{self.cid}/quiz-learning'
            self.assertEqual(client.get(url).status_code,401)
            token=self.app.state.auth_service.login(dict(username='teacher',password='Teacher123!',role='teacher'),'test')[1]
            client.cookies.set(COOKIE,token)
            response=client.get(url)
            self.assertEqual(response.status_code,200,response.text)
            self.assertEqual(response.json()['quiz']['value'],0)
            teacher = client.get(f'/api/teacher/course-progress?courseId={self.cid}').json()
            p=client.get('/api/teacher/students/demo-student/portrait')
            self.assertEqual(p.status_code,200,p.text)
            self.assertIn('quizSummary',p.json())
            self.assertTrue(next(a for a in p.json()['radar'] if a['key']=='quiz')['ready'])
            token = self.app.state.auth_service.login(
                dict(username='student',password='Student123!',role='student'),'student-test')[1]
            client.cookies.set(COOKIE,token)
            own = client.get(f'/api/student/courses/{self.cid}/progress')
            self.assertEqual(own.status_code,200,own.text)
            self.assertEqual(own.json()['quiz'],teacher['items'][0]['quiz'])
            self.assertTrue(own.json()['quiz']['ready'])
            self.assertEqual(own.json()['quiz']['value'],0)
