import unittest
from datetime import datetime, timedelta
from types import SimpleNamespace as NS

import test_pathway as fixtures
from backend.app.modules.student.models import SessionInput, EvidenceInput
from backend.app.modules.student.pathway import PathwayService
from backend.app.modules.student.portrait_rules import TZ
from backend.app.modules.teaching.gateway import CourseTeachingGateway
from watch_fixture import seed_watch


class PathExecutionTests(unittest.TestCase):
    def setUp(self):
        fixtures.PathwayTests.setUp(self)
        self.budget_override = fixtures.use_target_budget(self)
        self.learning.now = lambda: int(self.clock.timestamp() * 1000)
        self.learning.teaching = CourseTeachingGateway(self.teaching)
        with self.db.transaction() as c:
            c.execute("INSERT INTO student_learning_targets VALUES ('execution-target','demo-student','2026-11-01',1,'now')")

    def start(self, key='start', section=None, direct=False, video='demo-video-001'):
        return self.learning.start('demo-student', SessionInput(requestKey=key, videoId=video,
            source='direct' if direct else 'course', courseId=None if direct else self.cid,
            chapterId=None if direct else self.week, sectionId=None if direct else section or self.sid))

    def record(self, session, key='event', offset=1000, position=1000, sequence=1, seconds=1, kind='heartbeat'):
        ranges = [dict(startOffsetMs=offset-seconds*1000+n*1000, endOffsetMs=offset-seconds*1000+(n+1)*1000,
                       fromPositionMs=n*1000, toPositionMs=(n+1)*1000) for n in range(seconds)]
        event=EvidenceInput(eventId=key, sessionId=session['sessionId'], sequence=sequence, kind=kind,
                            offsetMs=offset, positionMs=position, activeRanges=ranges)
        return self.learning.record('demo-student', event)

    def test_seek_is_not_time_and_refresh_does_not_move_daily_target(self):
        before=self.path.current('demo-student')
        first=before['tasks'][0]
        session=self.start()
        self.clock+=timedelta(seconds=1)
        self.record(session, position=50000, seconds=0)
        after=self.path.current('demo-student')
        self.assertEqual(after['revision'],before['revision'])
        self.assertEqual(after['today']['effectiveMs'],0)
        self.assertEqual(after['tasks'][0]['execution']['positionMs'],50000)
        self.assertEqual(after['tasks'][0]['execution']['remainingMs'],60000)
        refreshed=self.path.current('demo-student',force=True)['tasks'][0]
        self.assertEqual(refreshed['plannedStartMs'],first['plannedStartMs'])
        self.assertEqual(refreshed['plannedEndMs'],first['plannedEndMs'])
        self.clock+=timedelta(days=1)
        tomorrow=self.path.current('demo-student')['tasks'][0]
        self.assertEqual(tomorrow['plannedStartMs'],50000)
        self.assertEqual(tomorrow['execution']['effectiveMs'],0)
        self.assertLessEqual(tomorrow['plannedEndMs'],tomorrow['durationMs'])

    def test_real_time_readback_dedup_and_manual_completion_are_separate(self):
        before=self.path.current('demo-student')
        session=self.start()
        self.clock+=timedelta(seconds=60)
        self.record(session, offset=60000, position=60000, seconds=60)
        self.assertTrue(self.record(session, offset=60000, position=60000, seconds=60)['duplicate'])
        reopened=PathwayService(self.db,self.learning,now=lambda:self.clock)
        plan=reopened.current('demo-student')
        task=plan['tasks'][0]
        self.assertEqual(plan['revision'],before['revision'])
        self.assertEqual(task['execution']['effectiveMs'],60000)
        self.assertEqual(task['execution']['state'],'awaiting-confirmation')
        self.assertFalse(task['checked'])
        checked=reopened.current('demo-student',toggle=NS(taskKey=task['taskKey'],checked=True,revision=plan['revision']))
        self.assertEqual(checked['today']['effectiveMs'],60000)
        self.assertEqual(checked['today']['checkedCount'],1)
        with self.db.connection() as c:
            self.assertEqual(c.execute('SELECT count(*) FROM learning_completions').fetchone()[0],0)

    def test_overlap_and_scope_and_student_isolation(self):
        self.path.current('demo-student')
        self.teaching.unpublish_course(self.cid)
        other=self.teaching.create_section(self.cid,NS(chapter_id=self.week,title='第二节',sort_order=2))['sectionId']
        self.teaching.bind_videos(other,['demo-video-001'],['demo-video-001'])
        self.teaching.publish_course(self.cid,'demo-teacher')
        a,b=self.start('a'),self.start('b',section=other)
        direct=self.start('direct',direct=True)
        self.clock+=timedelta(seconds=2)
        self.record(a,'a',offset=1000,seconds=1)
        self.record(b,'b',offset=2000,seconds=2)
        self.record(direct,'d',offset=2000,seconds=2)
        plan=self.path.current('demo-student')
        self.assertEqual(plan['today']['effectiveMs'],2000)
        self.assertEqual(plan['tasks'][0]['execution']['effectiveMs'],1000)
        self.assertEqual(self.path.current('demo-admin')['today']['effectiveMs'],0)

    def test_direct_learning_does_not_credit_course_task(self):
        self.path.current('demo-student')
        session=self.start(direct=True)
        self.clock+=timedelta(seconds=1)
        self.record(session)
        plan=self.path.current('demo-student')
        self.assertEqual(plan['today']['effectiveMs'],1000)
        self.assertEqual(plan['tasks'][0]['execution']['effectiveMs'],0)
        self.assertEqual(plan['tasks'][0]['execution']['positionMs'],1000)

    def test_midnight_clips_intervals_and_does_not_count_checked_yesterday(self):
        plan=self.path.current('demo-student')
        self.clock=datetime(2026,11,11,23,59,59,tzinfo=TZ)
        self.path.current('demo-student',toggle=NS(taskKey=plan['tasks'][0]['taskKey'],checked=True,revision=plan['revision']))
        session=self.start()
        self.clock+=timedelta(seconds=2)
        self.record(session,offset=2000,position=2000,seconds=2)
        plan=self.path.current('demo-student')
        self.assertEqual(plan['dayKey'],'2026-11-12')
        self.assertEqual(plan['today']['effectiveMs'],1000)
        self.assertEqual(plan['today']['checkedCount'],0)
        self.assertTrue(plan['tasks'][0]['checked'])
        self.assertEqual(plan['today']['pendingCount'],1)
        self.assertNotEqual(plan['tasks'][0]['taskKey'],plan['tasks'][1]['taskKey'])
        self.assertEqual(plan['tasks'][1]['plannedStartMs'],2000)

    def test_long_video_daily_slice_keeps_budget_and_resume(self):
        # Publish a separate long test resource; published metadata must remain immutable.
        from backend.app.modules.resources.analysis import AnalysisService
        from test_analysis import FakeModel
        with self.db.transaction() as c:
            row=dict(c.execute("SELECT * FROM videos WHERE video_id='demo-video-001'").fetchone())
            row.update(video_id='long-video',duration_ms=3600000,file_sha256='1'*64,oss_object_key='test/long.mp4')
            c.execute(f"INSERT INTO videos ({','.join(row)}) VALUES ({','.join('?' for _ in row)})",tuple(row.values()))
            c.execute("UPDATE student_learning_targets SET minutes=20 WHERE target_id='execution-target'")
        analysis=AnalysisService(self.db,self.store,FakeModel())
        job=analysis.create('long-video','demo-teacher','long','inverse-matrix-test-v1')
        analysis.process_one()
        self.publication.publish(analysis.task(job['taskId'])['resultId'],'demo-teacher',1)
        self.teaching.unpublish_course(self.cid)
        self.teaching.bind_videos(self.sid,['long-video'],['long-video'])
        self.teaching.publish_course(self.cid,'demo-teacher')
        first=self.path.current('demo-student')
        self.assertEqual(first['tasks'][0]['plannedEndMs'],1200000)
        session=self.start(video='long-video')
        self.clock+=timedelta(seconds=1)
        self.record(session,position=1200000,seconds=0)
        self.path.current('demo-student',toggle=NS(taskKey=first['tasks'][0]['taskKey'],checked=True,revision=first['revision']))
        self.clock+=timedelta(days=1)
        next_day=self.path.current('demo-student')
        task=next(t for t in next_day['tasks'] if not t['checked'])
        self.assertEqual(task['plannedStartMs'],1200000)
        self.assertEqual(task['plannedEndMs'],2400000)
        self.assertEqual(task['plannedMinutes'],20)
        self.assertEqual(task['execution']['effectiveMs'],0)

    def test_course_completion_keeps_today_task_for_manual_confirmation(self):
        plan=self.path.current('demo-student')
        session=self.start()
        seq=seed_watch(self.db,session,'watch-execution')
        self.record(session,offset=0,position=0,seconds=0,kind='complete',sequence=seq)
        after=self.path.current('demo-student')
        self.assertEqual(after['tasks'][0]['taskKey'],plan['tasks'][0]['taskKey'])
        self.assertTrue(after['tasks'][0]['courseCompleted'])
        self.assertFalse(after['tasks'][0]['checked'])
        self.assertEqual(after['today']['effectiveMs'],50000)

    def test_knowledge_only_tasks_have_no_fake_time(self):
        from backend.tools.seed_assessment_demo import seed
        seed(self.db)
        task=self.path.current('demo-student')['tasks'][0]
        self.assertNotIn('videoId',task)
        self.assertFalse(task['execution']['trackingAvailable'])
        self.assertIsNone(task['execution']['effectiveMs'])
        self.assertIsNone(task['plannedStartMs'])
