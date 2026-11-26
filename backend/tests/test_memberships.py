import json
import shutil
import tempfile
import sqlite3
import unittest
from pathlib import Path
from concurrent.futures import ThreadPoolExecutor
from fastapi import HTTPException
from fastapi.testclient import TestClient
from backend.app.core.auth import AuthService
from backend.app.core.config import Settings
from backend.app.core.database import Database, MIGRATIONS_PATH
from backend.app.modules.student.enrollment import EnrollmentService
from backend.app.modules.student.models import EvidenceInput
from watch_fixture import seed_watch
from backend.tools.migrate_a import audit,verify
import test_student_enrollment as fixtures


class MemberLifecycleTests(unittest.TestCase):
    def setUp(self):
        fixtures.EnrollmentTests.setUp(self)
        AuthService(self.db).initialize()
        self.enrollment=EnrollmentService(self.db,self.teaching)
    login=fixtures.EnrollmentTests.login

    def test_cancel_permissions_reapply_and_approval_race(self):
        rid=self.enrollment.apply('demo-student',self.cid)['requestId']
        with self.assertRaises(HTTPException):self.enrollment.cancel('not-owner',self.cid,rid)
        self.assertEqual(self.enrollment.cancel('demo-student',self.cid,rid)['status'],'cancelled')
        self.assertEqual(self.enrollment.cancel('demo-student',self.cid,rid)['status'],'cancelled')
        with self.assertRaises(HTTPException):self.enrollment.review(self.cid,rid,'approved','demo-teacher')
        new=self.enrollment.apply('demo-student',self.cid)['requestId'];self.assertNotEqual(new,rid)
        def action(cancel):
            try:
                return self.enrollment.cancel('demo-student',self.cid,new)['status'] if cancel else self.enrollment.review(self.cid,new,'approved','demo-teacher')['status']
            except HTTPException as error:return error.status_code
        with ThreadPoolExecutor(max_workers=2) as pool:outcomes=list(pool.map(action,[True,False]))
        self.assertIn(409,outcomes)
        winner=next(v for v in outcomes if v!=409)
        self.assertEqual('demo-student' in (self.teaching.roster(self.cid) or []),winner=='approved')

    def test_direct_add_validation_pending_resolution_and_idempotency(self):
        for sid in ('missing','demo-teacher'):
            with self.assertRaises(HTTPException):self.enrollment.add(self.cid,sid,'demo-teacher')
        first=self.enrollment.add(self.cid,'demo-student','demo-teacher')
        self.assertEqual(first,self.enrollment.add(self.cid,'demo-student','demo-teacher'))
        self.assertEqual(self.enrollment.requests(self.cid,'demo-teacher')['items'],[])
        self.enrollment.remove(self.cid,'demo-student','demo-teacher',first['revision'])
        rid=self.enrollment.apply('demo-student',self.cid)['requestId']
        with self.assertRaises(HTTPException):self.enrollment.add(self.cid,'demo-student','demo-teacher')
        self.enrollment.add(self.cid,'demo-student','demo-teacher',2)
        self.assertEqual(self.enrollment.requests(self.cid,'demo-teacher')['items'][0]['status'],'approved')
        self.assertEqual(self.enrollment.requests(self.cid,'demo-teacher')['items'][0]['requestId'],rid)
        with self.db.transaction() as c:c.execute("UPDATE users SET status='disabled' WHERE user_id='demo-student'")
        with self.assertRaises(HTTPException):self.enrollment.add(self.cid,'demo-student','demo-teacher')

    def test_leave_remove_rejoin_statistics_history_and_old_session_rejection(self):
        with TestClient(self.app) as c:
            self.login(c,'student')
            self.assertEqual(c.post(f'/api/teacher/courses/{self.cid}/members',json={'studentId':'demo-student'}).status_code,403)
            self.login(c,'teacher')
            member=c.post(f'/api/teacher/courses/{self.cid}/members',json={'studentId':'demo-student'}).json()
            self.login(c,'student')
            body=dict(requestKey='before-exit',videoId='demo-video-001',source='course',courseId=self.cid,chapterId=self.week,sectionId=self.sid)
            session=c.post('/api/student/learning-sessions',json=body).json()
            seq=seed_watch(self.db,session,'watch-member')
            event=dict(eventId='member-complete',sessionId=session['sessionId'],sequence=seq,kind='complete',offsetMs=0,positionMs=0,activeRanges=[])
            self.assertEqual(c.post('/api/evidence',json=event).status_code,202)
            own=c.get('/api/student/student-twin').json()
            self.assertEqual(c.post(f'/api/student/courses/{self.cid}/leave',json={'revision':member['revision']}).status_code,200)
            self.assertEqual(c.post(f'/api/student/courses/{self.cid}/leave',json={'revision':member['revision']}).status_code,200)
            self.assertEqual(c.get(f'/api/student/courses/{self.cid}/tree').status_code,403)
            self.assertIsNone(c.get('/api/student/home').json()['learningPosition'])
            self.assertEqual(c.get('/api/student/student-twin').json()['stats'],own['stats'])
            self.assertTrue(c.post('/api/evidence',json=event).json()['duplicate'])
            late={**event,'eventId':'late','sequence':2}
            self.assertEqual(c.post('/api/evidence',json=late).status_code,403)
            self.login(c,'teacher')
            summary=c.get('/api/teacher/course-progress',params={'courseId':self.cid}).json()
            self.assertEqual(summary['studentCount'],0)
            restored=c.post(f'/api/teacher/courses/{self.cid}/members',json={'studentId':'demo-student','revision':2}).json()
            self.assertGreater(restored['revision'],member['revision'])
            # An old removal/exit cannot remove a restored membership.
            self.assertEqual(c.post(f'/api/teacher/courses/{self.cid}/members/demo-student/remove',json={'revision':member['revision']}).status_code,409)
            self.login(c,'student')
            stale=c.post('/api/evidence',json=late)
            self.assertEqual(stale.status_code,409);self.assertEqual(stale.headers['X-Learning-Error'],'MEMBERSHIP_CHANGED')
            self.assertEqual(c.post('/api/student/learning-sessions',json=body).status_code,409)
            self.assertEqual(c.get(f'/api/student/courses/{self.cid}/progress').json()['completion']['value'],1)
            self.assertEqual(c.post('/api/student/learning-sessions',json={**body,'requestKey':'after-rejoin'}).status_code,200)
            self.login(c,'teacher')
            removed=c.post(f'/api/teacher/courses/{self.cid}/members/demo-student/remove',json={'revision':restored['revision']})
            self.assertEqual(removed.status_code,200);self.assertEqual(removed.json()['status'],'removed')
            self.assertEqual(c.post(f'/api/teacher/courses/{self.cid}/members/demo-student/remove',json={'revision':restored['revision']}).status_code,200)
            with self.db.connection() as db:self.assertEqual(db.execute('SELECT count(*) FROM learning_events').fetchone()[0],2)

    def test_old_approval_retry_does_not_reactivate_and_unpublished_leave_allowed(self):
        rid=self.enrollment.apply('demo-student',self.cid)['requestId']
        self.enrollment.review(self.cid,rid,'approved','demo-teacher')
        self.teaching.unpublish_course(self.cid)
        self.enrollment.leave('demo-student',self.cid,1)
        self.enrollment.review(self.cid,rid,'approved','demo-teacher')
        self.assertEqual(self.teaching.roster(self.cid),[])
        with self.assertRaises(HTTPException):self.enrollment.apply('demo-student',self.cid)
        self.teaching.publish_course(self.cid,'demo-teacher')
        new=self.enrollment.apply('demo-student',self.cid)['requestId']
        self.assertNotEqual(new,rid)
        self.enrollment.review(self.cid,new,'approved','demo-teacher')
        self.assertEqual(self.teaching.roster(self.cid),['demo-student'])


class MembershipMigrationTests(unittest.TestCase):
    def setUp(self):
        temp=tempfile.TemporaryDirectory();self.addCleanup(temp.cleanup)
        root=Path(temp.name);legacy=root/'migrations';legacy.mkdir()
        for p in MIGRATIONS_PATH.glob('*.sql'):
            if p.name<'0010':shutil.copyfile(p,legacy/p.name)
        self.db=Database(Settings(root,root/'db.sqlite3'));self.db.initialize(legacy);AuthService(self.db).initialize()
        with self.db.transaction() as c:
            c.execute("INSERT INTO courses(course_id,name,created_at,updated_at) VALUES ('c','Course','now','now')")
            c.execute("INSERT INTO course_rosters VALUES ('c','[\"demo-student\"]','now','demo-teacher')")
            c.execute("INSERT INTO course_join_requests VALUES ('request','c','demo-student','approved','now','now','demo-teacher')")

    def test_roster_and_requests_survive_migration_without_double_storage(self):
        before=audit(self.db.settings.database_path);self.db.initialize();verify(before,audit(self.db.settings.database_path))
        with self.db.connection() as c:
            self.assertEqual(c.execute('SELECT status,join_source,revision FROM course_memberships').fetchone()[:],('active','legacy',1))
            self.assertEqual(c.execute("SELECT type FROM sqlite_master WHERE name='course_rosters'").fetchone()[0],'view')
            self.assertEqual(c.execute('SELECT status FROM course_join_requests').fetchone()[0],'approved')
            self.assertEqual(c.execute('PRAGMA foreign_key_check').fetchall(),[])

    def test_invalid_legacy_member_aborts_without_silent_data_loss(self):
        with self.db.transaction() as c:c.execute("UPDATE course_rosters SET student_ids_json='[\"missing\"]'")
        with self.assertRaises(sqlite3.IntegrityError):self.db.initialize()
        with self.db.connection() as c:
            self.assertEqual(c.execute('SELECT student_ids_json FROM course_rosters').fetchone()[0],'["missing"]')
            self.assertEqual(c.execute('SELECT count(*) FROM schema_migrations').fetchone()[0],9)
