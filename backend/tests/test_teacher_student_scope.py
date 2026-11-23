import unittest
from types import SimpleNamespace as NS
from fastapi.testclient import TestClient
import test_student_enrollment as fixture
from backend.app.modules.student.enrollment import EnrollmentService
from backend.app.core.auth import AuthService


class TeacherStudentScopeTests(unittest.TestCase):
    def setUp(self):
        fixture.EnrollmentTests.setUp(self)
        AuthService(self.db).initialize()
        self.enrollment = EnrollmentService(self.db, self.teaching)
        with self.db.transaction() as c:
            for uid, source in [('outside-student', 'demo-student'), ('visible-student', 'demo-student'),
                                ('other-teacher', 'demo-teacher')]:
                row = dict(c.execute('SELECT * FROM users WHERE user_id=?', (source,)).fetchone())
                row.update(user_id=uid, username=uid, name=uid)
                c.execute(f"INSERT INTO users ({','.join(row)}) VALUES ({','.join('?' for _ in row)})", tuple(row.values()))
        self.other = self.teaching.create_course(NS(name='另一教师的课', teacher='教师'), 'other-teacher')['courseId']
        self.enrollment.add(self.other, 'outside-student', 'other-teacher')

    def login(self, client, username='teacher', role='teacher'):
        response = client.post('/api/auth/login', json=dict(username=username, role=role,
            password='Teacher123!' if role=='teacher' else 'Student123!'))
        self.assertEqual(response.status_code, 200, response.text)

    def test_list_filters_before_pagination_and_deduplicates(self):
        with TestClient(self.app) as client:
            self.assertEqual(client.get('/api/teacher/students').status_code, 401)
            self.login(client)
            self.assertEqual(client.get('/api/teacher/students').json()['total'], 0)
            self.enrollment.apply('demo-student', self.cid)
            self.assertEqual(client.get('/api/teacher/students').json()['items'], [])
            self.enrollment.add(self.cid, 'demo-student', 'demo-teacher')
            self.enrollment.add(self.cid, 'visible-student', 'demo-teacher')
            second = self.teaching.create_course(NS(name='同教师第二门课', teacher='教师'), 'demo-teacher')['courseId']
            self.enrollment.add(second, 'demo-student', 'demo-teacher')
            first = client.get('/api/teacher/students?pageSize=1').json()
            last = client.get('/api/teacher/students?pageSize=1&page=2').json()
            self.assertEqual(first['total'], 2)
            self.assertEqual(last['total'], 2)
            self.assertEqual({first['items'][0]['studentId'], last['items'][0]['studentId']},
                             {'demo-student', 'visible-student'})
            self.assertEqual(client.get('/api/teacher/students?pageSize=1&page=3').json()['items'], [])
            self.login(client, 'other-teacher')
            self.assertEqual([s['studentId'] for s in client.get('/api/teacher/students').json()['items']], ['outside-student'])
            self.assertEqual(client.get('/api/teacher/students/demo-student/portrait').status_code, 404)

    def test_full_portrait_history_evidence_and_revocation(self):
        self.enrollment.add(self.cid, 'demo-student', 'demo-teacher')
        second = self.teaching.create_course(NS(name='第二门课', teacher='教师'), 'demo-teacher')['courseId']
        self.enrollment.add(second, 'demo-student', 'demo-teacher')
        with TestClient(self.app) as client:
            self.login(client, 'student', 'student')
            own = client.get('/api/student/student-twin').json()
            session = client.post('/api/student/learning-sessions', json=dict(
                requestKey='scope', videoId='demo-video-001')).json()
            response = client.post('/api/evidence', json=dict(eventId='scope-event',sessionId=session['sessionId'],
                sequence=1,kind='checkpoint',offsetMs=0,positionMs=0,activeRanges=[]))
            self.assertEqual(response.status_code, 202, response.text)
            own = client.get('/api/student/student-twin').json()
            self.assertEqual(client.get('/api/teacher/students').status_code, 403)
            self.login(client)
            base = '/api/teacher/students/demo-student'
            urls = [base+'/portrait', base+'/portrait?snapshotId='+own['snapshotId'],
                    base+'/portrait-history', base+'/evidence', base+'/evidence/scope-event']
            for url in urls:
                self.assertEqual(client.get(url).status_code, 200, url)
            self.assertEqual(client.get(base+'/portrait').json()['radar'], own['radar'])
            self.assertEqual(len(own['radar']), 5)
            for url in urls:
                self.assertEqual(client.get(url.replace('demo-student', 'outside-student')).status_code, 404, url)
            self.enrollment.remove(self.cid, 'demo-student', 'demo-teacher', 1)
            self.assertEqual(client.get(base+'/portrait').status_code, 200)
            self.enrollment.leave('demo-student', second, 1)
            for url in urls:
                self.assertEqual(client.get(url).status_code, 404, url)
            self.assertEqual(client.get('/api/teacher/students').json()['items'], [])
            self.enrollment.add(self.cid, 'demo-student', 'demo-teacher', 2)
            self.assertEqual(client.get(base+'/portrait').status_code, 200)
            with self.db.transaction() as c:
                c.execute("UPDATE courses SET teacher_id='other-teacher' WHERE course_id=?", (self.cid,))
            self.assertEqual(client.get(base+'/portrait').status_code, 404)
            self.login(client, 'other-teacher')
            self.assertEqual(client.get(base+'/portrait').status_code, 200)
