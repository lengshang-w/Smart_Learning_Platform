import unittest
from types import SimpleNamespace as NS
from datetime import datetime,timedelta
from fastapi import HTTPException
from fastapi.testclient import TestClient
import test_student_enrollment as fixtures
from backend.app.core.auth import AuthService
from backend.app.modules.student.enrollment import EnrollmentService
from backend.app.modules.student.pathway import PathwayService
from backend.app.modules.student.service import LearningService
from backend.app.modules.student.portrait_rules import TZ


class PathwayTests(unittest.TestCase):
    def setUp(self):
        fixtures.EnrollmentTests.setUp(self)
        AuthService(self.db).initialize()
        self.enrollment=EnrollmentService(self.db,self.teaching)
        self.enrollment.add(self.cid,'demo-student','demo-teacher')
        self.clock=datetime(2026,11,11,12,tzinfo=TZ)
        self.learning=LearningService(self.db,self.publication)
        self.path=PathwayService(self.db,self.learning,now=lambda:self.clock)

    def test_persistence_daily_weekly_and_stale_toggle(self):
        p=self.path.current('demo-student')
        self.assertEqual(len(p['tasks']),1)
        self.assertEqual(len(p['missing']),2)
        key=p['tasks'][0]['taskKey']
        checked=self.path.current('demo-student',toggle=NS(taskKey=key,checked=True,revision=p['revision']))
        self.assertTrue(checked['tasks'][0]['checked'])
        self.assertEqual(self.path.current('demo-student'),checked)
        with self.assertRaises(HTTPException) as error:
            self.path.current('demo-student',toggle=NS(taskKey=key,checked=False,revision=p['revision']))
        self.assertEqual(error.exception.status_code,409)
        self.assertTrue(self.path.current('demo-student',force=True)['tasks'][0]['checked'])
        self.clock+=timedelta(days=1)
        self.path.refresh_due()
        self.assertTrue(self.path.current('demo-student')['tasks'][0]['checked'])
        self.clock=datetime(2026,11,16,0,1,tzinfo=TZ)
        new=self.path.current('demo-student')
        self.assertFalse(any(t['checked'] for t in new['tasks']))
        with self.db.connection() as c:
            self.assertGreater(c.execute('SELECT COUNT(*) FROM student_path_history').fetchone()[0],2)
            self.assertEqual(c.execute('SELECT COUNT(*) FROM learning_completions').fetchone()[0],0)

    def test_unenrollment_removes_pending_but_keeps_checked(self):
        plan=self.path.current('demo-student')
        self.enrollment.leave('demo-student',self.cid,1)
        self.assertEqual(self.path.current('demo-student')['tasks'],[])
        self.enrollment.add(self.cid,'demo-student','demo-teacher',2)
        plan=self.path.current('demo-student')
        self.path.current('demo-student',toggle=NS(taskKey=plan['tasks'][0]['taskKey'],checked=True,revision=plan['revision']))
        self.enrollment.leave('demo-student',self.cid,3)
        result=self.path.current('demo-student')
        self.assertTrue(result['tasks'][0]['checked'])
        self.assertEqual(result['videos'],[])

    def test_target_budget_is_effective_date_based(self):
        with self.db.transaction() as c:
            c.execute("INSERT INTO student_learning_targets VALUES ('a','demo-student','2026-11-11',1,'now')")
            c.execute("INSERT INTO student_learning_targets VALUES ('b','demo-student','2026-11-12',100,'now')")
        result=self.path.current('demo-student')
        self.assertEqual(result['budgetMinutes'],1)
        self.assertLessEqual(sum(t['plannedMinutes'] for t in result['tasks']),1)
        self.clock+=timedelta(days=1)
        self.assertEqual(self.path.current('demo-student')['budgetMinutes'],100)

    def test_failed_points_and_all_prerequisites(self):
        # Fake only upstream knowledge, keep actual course/binding membership checks.
        self.learning.formal_video=lambda video:{'video_knowledge_point_ids':['next'],
             'video_knowledge_points':['后继知识点'],'knowledge_point_source':'formal'}
        knowledge=dict(assessments={'parent':'passed','other':'failed'},successors={'parent':['next'],'other':['next']})
        self.path.gateway=NS(read=lambda student:knowledge)
        self.assertEqual(self.path.current('demo-student')['tasks'],[])
        knowledge['assessments']['other']='passed'
        self.assertEqual(self.path.current('demo-student')['tasks'][0]['kind'],'successor')
        knowledge['assessments']['next']='failed'
        self.assertEqual(self.path.current('demo-student')['tasks'][0]['kind'],'review')

    def test_http_auth_and_write_readback(self):
        with TestClient(self.app) as client:
            self.assertEqual(client.get('/api/student/learning-path').status_code,401)
            fixtures.EnrollmentTests.login(self,client,'student')
            response=client.get('/api/student/learning-path')
            self.assertEqual(response.status_code,200,response.text)
            plan=response.json()
            r=client.post('/api/student/learning-path/tasks',json=dict(taskKey=plan['tasks'][0]['taskKey'],checked=True,revision=plan['revision']))
            self.assertEqual(r.status_code,200,r.text)
            self.assertTrue(client.get('/api/student/learning-path').json()['tasks'][0]['checked'])
            fixtures.EnrollmentTests.login(self,client,'teacher')
            self.assertEqual(client.get('/api/student/learning-path').status_code,403)

    def test_local_migration_relocation_preserves_plan_and_rejects_wrong_hash(self):
        from backend.tools.reconcile_path_migration import reconcile, OLD, NEW
        before=self.path.current('demo-student')
        with self.db.transaction() as c:
            c.execute('UPDATE schema_migrations SET version=? WHERE version=?',(OLD,NEW))
        self.assertTrue(reconcile(self.db))
        self.assertTrue(reconcile(self.db,True))
        self.db.initialize()
        self.assertEqual(self.path.current('demo-student'),before)
        self.assertFalse(reconcile(self.db,True))
        with self.db.transaction() as c:
            c.execute("UPDATE schema_migrations SET version=?,sha256='invalid' WHERE version=?",(OLD,NEW))
        with self.assertRaises(RuntimeError):
            reconcile(self.db,True)
