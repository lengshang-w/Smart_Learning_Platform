import unittest
import time
from types import SimpleNamespace as NS
from datetime import datetime,timedelta
from fastapi.testclient import TestClient
import test_playback as fixtures
from backend.app.main import create_app
from backend.app.modules.student.learning_plan import LearningPlanService
from backend.app.modules.student.portrait_rules import TZ, DAY_MS, behavior_scores
from backend.app.modules.teaching.service import TeachingService
from watch_fixture import seed_watch


class EnrollmentTests(unittest.TestCase):
    def setUp(self):
        fixtures.PlaybackTests.setUp(self)
        self.teaching=TeachingService(self.db)
        self.cid=self.teaching.create_course(NS(name='加入测试课程',teacher='教师'),'demo-teacher')['courseId']
        self.week=self.teaching.create_chapter(self.cid,NS(title='第一周',sort_order=1))['chapterId']
        self.sid=self.teaching.create_section(self.cid,NS(chapter_id=self.week,title='第一节',sort_order=1))['sectionId']
        self.teaching.bind_videos(self.sid,['demo-video-001'],['demo-video-001'])
        self.teaching.publish_course(self.cid,'demo-teacher')
        self.app=create_app(self.db.settings,resource_store=self.store,analysis_client=self.model,start_worker=False)

    def login(self,client,role):
        self.assertEqual(client.post('/api/auth/login',json={'username':role,'password':role.capitalize()+'123!','role':role}).status_code,200)

    def test_teacher_routes_require_course_ownership(self):
        with TestClient(self.app) as client:
            self.login(client, 'student')
            request = client.post(f'/api/student/courses/{self.cid}/join-requests')
            request_id = request.json()['requestId']
            with self.db.transaction() as connection:
                connection.execute("""INSERT INTO users (user_id,username,role,name,password_salt,password_hash,
                    created_at_source,created_at,updated_at)
                    SELECT 'other-teacher','other-teacher','teacher','其他教师',password_salt,password_hash,
                    created_at_source,created_at,updated_at FROM users WHERE user_id='demo-teacher'""")
            self.app.state.auth_service.sessions['other-session'] = ('other-teacher', time.monotonic() + 3600)
            client.cookies.set('zhixue_session', 'other-session')
            base = f'/api/teacher/courses/{self.cid}'
            self.assertEqual(client.get('/api/teacher/courses').json()['items'], [])
            for suffix in ('/tree', '/roster', '/members', '/join-requests'):
                self.assertEqual(client.get(base + suffix).status_code, 403, suffix)
            for suffix, data in (
                ('/members', {'studentId': 'demo-student'}),
                ('/members/demo-student/remove', {'revision': 1}),
                (f'/join-requests/{request_id}', {'decision': 'approved'}),
                (f'/join-requests/{request_id}', {'decision': 'rejected'}),
            ):
                self.assertEqual(client.post(base + suffix, json=data).status_code, 403, suffix)
            self.assertEqual(client.post(f'/api/teacher/sections/{self.sid}/unpublish').status_code, 403)
            client.cookies.delete('zhixue_session')
            self.login(client, 'teacher')
            requests = client.get(base + '/join-requests')
            self.assertEqual(requests.status_code, 200, requests.text)
            self.assertEqual(requests.json()['items'][0]['status'], 'pending')
            self.assertEqual(client.post(base + f'/join-requests/{request_id}',
                                         json={'decision': 'approved'}).status_code, 200)
    def test_join_approval_membership_progress_and_teacher_portrait(self):
        with TestClient(self.app) as c:
            self.login(c,'student')
            self.assertEqual(c.get('/api/student/courses').json()['items'],[])
            self.assertEqual(len(c.get('/api/student/course-catalog').json()['items']),1)
            self.assertEqual(c.get(f'/api/student/courses/{self.cid}/tree').status_code,403)
            payload={'requestKey':'course-session','videoId':'demo-video-001','source':'course','courseId':self.cid,'chapterId':self.week,'sectionId':self.sid}
            self.assertEqual(c.post('/api/student/learning-sessions',json=payload).status_code,403)

            route=f'/api/student/courses/{self.cid}/join-requests'
            request=c.post(route).json()
            self.assertEqual(request,c.post(route).json())
            review=f'/api/teacher/courses/{self.cid}/join-requests/{request["requestId"]}'
            self.assertEqual(c.post(review,json={'decision':'approved'}).status_code,403)
            self.login(c,'teacher')
            self.assertEqual(c.post(review,json={'decision':'approved'}).status_code,200)
            self.assertEqual(c.post(review,json={'decision':'approved'}).status_code,200)
            self.assertEqual(self.teaching.roster(self.cid),['demo-student'])
            self.login(c,'student')
            self.assertEqual(len(c.get('/api/student/courses').json()['items']),1)
            self.assertEqual(c.get(f'/api/student/courses/{self.cid}/tree').status_code,200)
            session=c.post('/api/student/learning-sessions',json=payload).json()
            sequence = seed_watch(self.db, session)
            done = c.post('/api/evidence',json={'eventId':'done','sessionId':session['sessionId'],'sequence':sequence,'kind':'complete','offsetMs':0,'positionMs':0,'activeRanges':[]})
            self.assertEqual(done.status_code,202)
            self.assertTrue(done.json()['completed'])
            progress=c.get(f'/api/student/courses/{self.cid}/progress').json()
            self.assertEqual(progress['completion']['value'],1)
            self.assertEqual(progress['completedItems'],[{'sectionId':self.sid,'videoId':'demo-video-001'}])
            own=c.get('/api/student/student-twin').json()
            self.login(c,'teacher')
            teacher_view=c.get('/api/teacher/students/demo-student/portrait').json()
            self.assertEqual(teacher_view['stats'],own['stats'])
            self.assertEqual(teacher_view['snapshotId'],own['snapshotId'])
            self.assertIn('quizSummary',teacher_view)
            self.assertEqual(len(teacher_view['radar']), 5)
            self.teaching.set_roster(self.cid,[],'demo-teacher')
            self.login(c,'student')
            self.assertEqual(c.get('/api/student/courses').json()['items'],[])
            self.assertEqual(c.post('/api/student/learning-sessions',json=payload).status_code,403)
            self.assertEqual(c.post('/api/evidence',json={'eventId':'after-removal','sessionId':session['sessionId'],'sequence':sequence+1,'kind':'checkpoint','offsetMs':0,'positionMs':0,'activeRanges':[]}).status_code,403)

    def test_rejection_reapply_and_closed_course(self):
        with TestClient(self.app) as c:
            self.login(c,'student')
            route=f'/api/student/courses/{self.cid}/join-requests'
            rid=c.post(route).json()['requestId']
            self.login(c,'teacher')
            review=f'/api/teacher/courses/{self.cid}/join-requests/{rid}'
            self.assertEqual(c.post(review,json={'decision':'rejected'}).status_code,200)
            self.assertEqual(c.post(review,json={'decision':'approved'}).status_code,409)
            self.login(c,'student')
            self.assertNotEqual(c.post(route).json()['requestId'],rid)
            self.teaching.unpublish_course(self.cid)
            self.assertEqual(c.post(route).status_code,404)

    def test_plan_versions_coverage_and_non_quiz_scores(self):
        with TestClient(self.app) as c:
            self.login(c,'student')
            self.assertEqual(c.post('/api/student/learning-target',json={'minutes':0}).status_code,422)
            first=c.post('/api/student/learning-target',json={'minutes':30}).json()['items'][0]
            second=c.post('/api/student/learning-target',json={'minutes':60}).json()['items']
            self.assertEqual(len(second),2)
            self.assertEqual(second[1],first)
            service=LearningPlanService(self.db)
            start=datetime.fromisoformat(first['effectiveDate']).replace(tzinfo=TZ)
            a=int(start.timestamp()*1000); now=a+7*DAY_MS
            partial=behavior_scores([],service.get_plan('demo-student',now),now)
            for axis in partial.values():
                self.assertTrue(axis['ready'])
                self.assertEqual(axis['value'],0)
                self.assertEqual(axis['incompleteCoverageDays'],7)
            with self.db.transaction() as db:
                db.execute('INSERT INTO learning_collection_intervals VALUES (?,?)',(a,now))
            ranges=[(a+i*DAY_MS,a+i*DAY_MS+30*60000) for i in range(7)]
            values=behavior_scores(ranges,service.get_plan('demo-student',now),now)
            self.assertEqual(values['engagement']['value'],50)
            self.assertEqual(values['stability']['value'],100)
            self.assertEqual(values['engagement']['incompleteCoverageDays'],0)
            self.login(c,'teacher')
            self.assertEqual(c.post('/api/student/learning-target',json={'minutes':10}).status_code,403)
