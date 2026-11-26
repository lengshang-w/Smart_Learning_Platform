import unittest
from unittest.mock import patch
from backend.app.modules.student.habit_budget import daily_budget
from types import SimpleNamespace as NS
from datetime import datetime,timedelta
from fastapi import HTTPException
from fastapi.testclient import TestClient
import test_student_enrollment as fixtures
from test_analysis import FakeModel
from backend.app.core.auth import AuthService
from backend.app.modules.resources.analysis import AnalysisService
from backend.app.modules.student.enrollment import EnrollmentService
from backend.app.modules.student.models import SessionInput, EvidenceInput
from backend.app.modules.student.pathway import PathwayService
from backend.app.modules.student.service import LearningService
from backend.app.modules.student.portrait_rules import TZ
from watch_fixture import seed_watch
from backend.app.modules.teaching.gateway import CourseTeachingGateway


def use_target_budget(test):
    """Exercise scheduler edge cases with small budgets independently of policy."""
    def budget(connection, student, day):
        result = daily_budget(connection, student, day)
        result['budgetMinutes'] = result['budgetEvidence']['manualTargetMinutes'] or 30
        return result
    override = patch('backend.app.modules.student.pathway.daily_budget', side_effect=budget)
    override.start()
    test.addCleanup(override.stop)
    return override


class PathwayTests(unittest.TestCase):
    def setUp(self):
        fixtures.EnrollmentTests.setUp(self)
        AuthService(self.db).initialize()
        self.enrollment=EnrollmentService(self.db,self.teaching)
        self.enrollment.add(self.cid,'demo-student','demo-teacher')
        self.clock=datetime(2026,11,11,12,tzinfo=TZ)
        self.learning=LearningService(self.db,self.publication)
        self.path=PathwayService(self.db,self.learning,now=lambda:self.clock)

    def bind_weekly_plan_video(self):
        use_target_budget(self)
        video = 'weekly-plan-video'
        with self.db.transaction() as c:
            row = dict(c.execute("SELECT * FROM videos WHERE video_id='demo-video-001'").fetchone())
            row.update(video_id=video, duration_ms=180000, file_sha256='2' * 64,
                       oss_object_key='test/weekly-plan.mp4')
            columns = ','.join(row)
            values = ','.join('?' for _ in row)
            c.execute(f'INSERT INTO videos ({columns}) VALUES ({values})', tuple(row.values()))
            c.execute("INSERT INTO student_learning_targets VALUES ('weekly-limit','demo-student','2026-11-01',1,'now')")
        analysis = AnalysisService(self.db, self.store, FakeModel())
        job = analysis.create(video, 'demo-teacher', 'weekly-plan', 'inverse-matrix-test-v1')
        analysis.process_one()
        self.publication.publish(analysis.task(job['taskId'])['resultId'], 'demo-teacher', 1)
        self.teaching.unpublish_course(self.cid)
        self.teaching.bind_videos(self.sid, [video], [video])
        self.teaching.publish_course(self.cid, 'demo-teacher')
        return video

    def test_persistence_daily_weekly_and_stale_toggle(self):
        p=self.path.current('demo-student')
        self.assertEqual(len(p['tasks']),1)
        self.assertEqual(len(p['missing']),1)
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

    def test_personal_target_does_not_reduce_path_budget(self):
        with self.db.transaction() as c:
            c.execute("INSERT INTO student_learning_targets VALUES ('a','demo-student','2026-11-11',1,'now')")
            c.execute("INSERT INTO student_learning_targets VALUES ('b','demo-student','2026-11-12',100,'now')")
        result=self.path.current('demo-student')
        self.assertEqual(result['budgetMinutes'],120)
        self.assertEqual(result['budgetEvidence']['manualTargetMinutes'],1)
        self.clock+=timedelta(days=1)
        updated = self.path.current('demo-student')
        self.assertEqual(updated['budgetMinutes'],120)
        self.assertEqual(updated['budgetEvidence']['manualTargetMinutes'],100)

    def test_directory_sequence_ignores_legacy_graph_but_keeps_weak_reviews(self):
        # Fake only upstream knowledge, keep actual course/binding membership checks.
        self.learning.formal_video=lambda video:{'video_knowledge_point_ids':['next'],
             'video_knowledge_points':['后继知识点'],'knowledge_point_source':'formal'}
        knowledge=dict(assessments={'parent':'passed','other':'failed'},successors={'parent':['next'],'other':['next']})
        self.path.gateway=NS(read=lambda student:knowledge)
        self.assertEqual(self.path.current('demo-student')['tasks'][0]['kind'],'course')
        self.assertNotIn('知识点后继关系',self.path.current('demo-student')['missing'])
        knowledge['assessments']['other']='passed'
        self.assertEqual(self.path.current('demo-student')['tasks'][0]['kind'],'course')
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

    def test_weekly_course_goal_splits_video_and_rolls_over(self):
        video = self.bind_weekly_plan_video()
        self.teaching.unpublish_course(self.cid)
        second = self.teaching.create_section(self.cid, NS(
            chapter_id=self.week, title='第二节', sort_order=2))['sectionId']
        self.teaching.bind_videos(second, [video], [])
        self.teaching.publish_course(self.cid, 'demo-teacher')
        self.learning.teaching = CourseTeachingGateway(self.teaching)
        self.learning.now = lambda: int(self.clock.timestamp() * 1000)
        before = self.path.current('demo-student')
        self.assertEqual([t['sectionId'] for t in before['tasks']], [self.sid])
        update = NS(weekKey=before['weekKey'], courseId=self.cid, selected=True)
        result = self.path.current('demo-student', goal_update=update)
        self.assertEqual([t['sectionId'] for t in result['tasks']], [self.sid])
        self.assertTrue(result['tasks'][0]['weeklyGoal'])
        self.assertEqual(result['weeklyGoals']['items'][0]['videoCount'], 2)
        days = result['weekSchedule']['days']
        self.assertEqual([day['dayKey'] for day in days], [
            '2026-11-11','2026-11-12','2026-11-13','2026-11-14','2026-11-15',
        ])
        first, following = days[0]['items'][0], days[1]['items'][0]
        self.assertEqual(following['plannedStartMs'], first['plannedEndMs'])
        for day in days:
            self.assertLessEqual(sum(item['plannedMinutes'] for item in day['items']), day['budgetMinutes'])
            self.assertTrue(all(item['deadlineAt'].startswith(day['dayKey']) for item in day['items']))
        self.assertEqual(result['budgetMinutes'], before['budgetMinutes'])
        self.assertEqual(result, self.path.current('demo-student', goal_update=update))
        with self.db.transaction() as c:
            c.execute('INSERT INTO course_tasks VALUES (?,?,?,?,?,?,?,?,?,?,?)', (
                'urgent-for-week', self.cid, '快到期教师任务', '处理练习', '2026-11-11T10:00:00Z',
                1, 'active', 1, 'demo-teacher', 'now', 'now',
            ))
        urgent = self.path.current('demo-student')
        self.assertEqual(urgent['tasks'][0]['teacherTaskId'], 'urgent-for-week')
        self.assertEqual(urgent['tasks'][0]['deadlineAt'], '2026-11-11T18:00:00+08:00')
        self.assertEqual(urgent['weeklyGoals']['items'][0]['courseId'], self.cid)
        with self.db.transaction() as c:
            c.execute("UPDATE course_tasks SET status='cancelled' WHERE task_id='urgent-for-week'")
        self.learning.formal_video = lambda _: {
            'video_knowledge_points': ['测试点'], 'video_knowledge_point_ids': ['k1'],
            'knowledge_point_source': 'formal',
        }
        self.path.gateway = NS(read=lambda _: dict(assessments={'k1': 'failed'}, successors=None))
        review = self.path.current('demo-student')
        self.assertEqual(review['tasks'][0]['kind'], 'review')
        self.assertEqual(review['tasks'][0]['sectionId'], self.sid)
        self.enrollment.leave('demo-student',self.cid,1)
        after_leave = self.path.current('demo-student')
        self.assertFalse(after_leave['weeklyGoals']['items'][0]['available'])
        self.assertEqual(after_leave['weeklyGoalOptions'], [])
        self.clock = datetime(2026, 11, 16, 0, 1, tzinfo=TZ)
        self.assertEqual(self.path.current('demo-student')['weeklyGoals']['items'], [])
        with self.assertRaises(HTTPException) as old_week:
            self.path.current('demo-student', goal_update=update)
        self.assertEqual(old_week.exception.status_code, 409)
        with self.db.connection() as c:
            self.assertEqual(c.execute('SELECT week_key FROM student_weekly_goals').fetchone()[0], before['weekKey'])

    def test_weekly_goal_http_edit_and_completion_readback(self):
        self.learning.teaching = CourseTeachingGateway(self.teaching)
        self.learning.now = lambda: int(self.clock.timestamp() * 1000)
        path = '/api/student/learning-path'
        with TestClient(self.app) as client:
            self.app.state.pathway_service = self.path
            payload = dict(weekKey='2026-11-09', courseId=self.cid, selected=True)
            self.assertEqual(client.put(path+'/weekly-goals', json=payload).status_code, 401)
            fixtures.EnrollmentTests.login(self,client,'teacher')
            self.assertEqual(client.put(path+'/weekly-goals', json=payload).status_code, 403)
            fixtures.EnrollmentTests.login(self,client,'student')
            self.assertEqual(client.put(path+'/weekly-goals', json={**payload, 'courseId': 'missing'}).status_code, 404)
            added = client.put(path+'/weekly-goals', json=payload)
            self.assertEqual(added.status_code, 200, added.text)
            self.assertEqual(client.get(path).json()['weeklyGoals'], added.json()['weeklyGoals'])
            task = added.json()['tasks'][0]
            self.assertEqual(client.post(path+'/tasks', json=dict(
                taskKey=task['taskKey'], checked=True, revision=added.json()['revision'])).status_code, 200)
            self.assertEqual(client.get(path).json()['weeklyGoals']['items'][0]['completedVideos'], 0)
            session = self.learning.start('demo-student', SessionInput(
                requestKey='weekly-goal', videoId='demo-video-001', source='course', courseId=self.cid,
                chapterId=self.week, sectionId=self.sid))
            seq = seed_watch(self.db, session, 'watch-weekly-goal')
            self.learning.record('demo-student', EvidenceInput(
                eventId='weekly-goal-complete', sessionId=session['sessionId'], sequence=seq,
                kind='complete', offsetMs=0, positionMs=0, activeRanges=[]))
            self.assertEqual(client.get(path).json()['weeklyGoals']['items'][0]['completedVideos'], 1)
            self.assertEqual(client.put(path+'/weekly-goals', json={**payload, 'selected': False}).status_code, 200)
            self.assertEqual(client.get(path).json()['weeklyGoals']['items'], [])
            with self.db.connection() as c:
                self.assertEqual(c.execute('SELECT COUNT(*) FROM learning_completions').fetchone()[0], 1)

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
