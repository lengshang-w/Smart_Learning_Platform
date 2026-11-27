import unittest
from datetime import timedelta
from types import SimpleNamespace as NS
from fastapi import HTTPException
import test_pathway as fixture
from backend.app.modules.student.deadlines import student_tasks


class StudentDeadlineTests(unittest.TestCase):
    def setUp(self):fixture.PathwayTests.setUp(self)

    def task(self,id,hours,title=None):
        due=(self.clock+timedelta(hours=hours)).isoformat()
        with self.db.transaction() as c:
            c.execute('INSERT INTO course_tasks VALUES (?,?,?,?,?,?,?,?,?,?,?)',
                (id,self.cid,title or id,'完成课程任务',due,20,'active',1,'demo-teacher','now','now'))

    def test_priority_and_reminders_survive_small_budget(self):
        fixture.use_target_budget(self)
        for id,hours in [('later',100),('soon',48),('overdue',-1),('earlier',2)]:self.task(id,hours)
        with self.db.transaction() as c:
            c.execute("INSERT INTO student_learning_targets VALUES ('tiny','demo-student','2026-01-01',1,'now')")
        plan=self.path.current('demo-student')
        self.assertEqual([d['taskId'] for d in plan['deadlines']],['overdue','earlier','soon','later'])
        self.assertEqual(plan['tasks'][0]['teacherTaskId'],'overdue')
        self.assertEqual(plan['tasks'][0]['plannedMinutes'],1)
        self.assertEqual(len(plan['tasks']),1)
        self.assertEqual(len(plan['deadlines']),4)
        with self.db.connection() as c:
            import json
            stored=json.loads(c.execute('SELECT content_json FROM student_learning_paths').fetchone()[0])
        self.assertEqual(stored['deadlines'],plan['deadlines'])

    def test_time_transition_and_teacher_changes_refresh(self):
        self.task('task',49)
        first=self.path.current('demo-student')
        self.assertEqual(first['deadlines'][0]['urgency'],'upcoming')
        self.clock+=timedelta(hours=1)
        soon=self.path.current('demo-student')
        self.assertEqual(soon['deadlines'][0]['urgency'],'soon')
        self.assertGreater(soon['revision'],first['revision'])
        self.clock+=timedelta(hours=48)
        self.assertEqual(self.path.current('demo-student')['deadlines'][0]['urgency'],'overdue')
        with self.db.transaction() as c:
            c.execute("UPDATE course_tasks SET due_at=?,revision=2 WHERE task_id='task'",((self.clock+timedelta(days=3)).isoformat(),))
        self.assertEqual(self.path.current('demo-student')['deadlines'][0]['urgency'],'upcoming')

    def test_video_credit_survives_refresh_checked_allocations_and_midnight(self):
        fixture.use_target_budget(self)
        with self.db.transaction() as c:
            c.execute("INSERT INTO student_learning_targets VALUES ('target','demo-student','2026-01-01',100,'now')")
        for index in range(5):
            self.task(f'urgent-{index}', 12)
        plan = self.path.current('demo-student')
        video_key = plan['videos'][0]['taskKey']
        self.assertEqual(len(plan['tasks']), 5)
        self.assertEqual(list(plan['weekSchedule']['competitionEnd'].values()), [5])
        plan = self.path.current('demo-student', force=True)
        self.assertEqual(list(plan['weekSchedule']['competitionEnd'].values()), [5])
        for task in list(plan['tasks']):
            plan = self.path.current('demo-student', toggle=NS(
                taskKey=task['taskKey'], checked=True, revision=plan['revision']))
            self.assertEqual(list(plan['weekSchedule']['competitionEnd'].values()), [5])
        self.clock += timedelta(days=1)
        tomorrow = self.path.current('demo-student')
        video = next(t for t in tomorrow['tasks'] if t.get('videoId'))
        self.assertNotEqual(video['taskKey'], video_key)
        self.assertEqual((video['competitionLosses'], video['competitionBonus']), (5, 1))
        self.assertEqual(tomorrow['weekSchedule']['competitionEnd'], {})
        self.assertEqual(self.path.current('demo-student')['weekSchedule'], tomorrow['weekSchedule'])

    def test_completed_cancelled_and_membership(self):
        self.task('task',1)
        plan=self.path.current('demo-student')
        task=plan['tasks'][0]
        done=self.path.current('demo-student',toggle=NS(taskKey=task['taskKey'],checked=True,revision=plan['revision']))
        self.assertTrue(done['deadlines'][0]['completed'])
        self.assertEqual(done['today']['effectiveMs'],0)
        with self.db.transaction() as c:
            c.execute("UPDATE course_tasks SET status='cancelled',revision=2 WHERE task_id='task'")
        self.assertEqual(self.path.current('demo-student')['deadlines'],[])
        self.task('other',2)
        self.assertEqual(self.path.current('demo-admin')['deadlines'],[])
        self.enrollment.leave('demo-student',self.cid,1)
        self.assertEqual(self.path.current('demo-student')['deadlines'],[])

    def test_invalid_time_not_invented_timezone_sorting_and_stale_toggle(self):
        self.task('bad',1)
        with self.db.transaction() as c:c.execute("UPDATE course_tasks SET due_at='not-a-date' WHERE task_id='bad'")
        self.task('valid',2)
        plan=self.path.current('demo-student')
        self.assertEqual(plan['deadlines'][-1]['urgency'],'unknown')
        self.assertIsNone(plan['deadlines'][-1]['dueAt'])
        task=next(t for t in plan['tasks'] if t.get('teacherTaskId')=='valid')
        with self.db.transaction() as c:c.execute("UPDATE course_tasks SET revision=2,title='changed' WHERE task_id='valid'")
        with self.assertRaises(HTTPException):
            self.path.current('demo-student',toggle=NS(taskKey=task['taskKey'],checked=True,revision=plan['revision']))
