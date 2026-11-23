import json
import sqlite3
import unittest
from datetime import timedelta
from fastapi import HTTPException
import test_pathway as fixture
from types import SimpleNamespace as NS
from fastapi.testclient import TestClient
from backend.app.core.auth import COOKIE
from backend.app.modules.student.stage_goals import StageGoalInput
from backend.app.modules.teaching.stage_goals import CourseGoalService, CourseGoalInput


class GoalAdjustmentTests(unittest.TestCase):
    def setUp(self):
        fixture.PathwayTests.setUp(self)
        fixture.PathwayTests.bind_weekly_plan_video(self)

    def data(self, revision=1, due='2026-11-11', selected=True):
        return StageGoalInput(courseId=self.cid,chapterIds=[self.week],dueDate=due,revision=revision,selected=selected)

    def snapshot(self):
        with self.db.connection() as c:
            return {t:[tuple(r) for r in c.execute('SELECT * FROM '+t)] for t in (
                'student_stage_goals','student_stage_goal_history','student_learning_paths',
                'student_path_tasks','student_path_history','learning_events','learning_completions','quiz_attempts')}

    def test_preview_rolls_back_everything_then_confirm_records_history(self):
        initial=self.path.current('demo-student',stage_update=('mine',self.data()))
        original=initial['weeklyGoals']['items'][0]
        self.assertEqual(original['shortfallMinutes'],2)
        self.assertEqual(original['estimatedFinishDate'],'2026-11-13')
        before=self.snapshot()
        update=self.data(2,'2026-11-14')
        preview=self.path.current('demo-student',stage_update=('mine',update),preview=True)['adjustmentPreview']
        self.assertEqual(preview['before']['dueDate'],'2026-11-11')
        self.assertEqual(preview['after']['status'],'on_track')
        self.assertEqual(preview['after']['remainingVideos'],1)
        self.assertEqual(self.snapshot(),before)
        committed=self.path.current('demo-student',stage_update=('mine',update))
        goal=committed['weeklyGoals']['items'][0]
        self.assertEqual(goal['dueDate'],'2026-11-14')
        self.assertEqual([h['revision'] for h in goal['history']],[2,1])
        self.assertEqual(self.path.current('demo-student',stage_update=('mine',update)),committed)
        after=self.snapshot()
        for name in ('learning_events','learning_completions','quiz_attempts'):
            self.assertEqual(before[name],after[name])
        with self.db.transaction() as c:
            with self.assertRaises(sqlite3.IntegrityError):
                c.execute("UPDATE student_stage_goal_history SET changed_at='changed'")

    def test_teacher_deadline_survives_personal_extension_and_cancellation(self):
        self.path.current('demo-student',stage_update=('mine',self.data()))
        teacher=CourseGoalService(self.db,now=lambda:self.clock)
        teacher.save(self.cid,'demo-teacher','required',CourseGoalInput(
            title='教师要求',chapterIds=[self.week],dueDate='2026-11-11',revision=1))
        preview=self.path.current('demo-student',stage_update=('mine',self.data(2,'2026-11-20')),preview=True)
        report=preview['adjustmentPreview']
        self.assertEqual(report['after']['teacherConstraints'][0]['dueDate'],'2026-11-11')
        self.assertEqual(report['teacherGoals'][0]['shortfallMinutes'],2)
        self.assertTrue(all(i['goalDueDate']=='2026-11-11' for d in preview['weekSchedule']['days'] for i in d['items']))
        before=self.snapshot()
        cancelled=self.path.current('demo-student',stage_update=('mine',self.data(2,selected=False)),preview=True)
        self.assertTrue(cancelled['adjustmentPreview']['cancelled'])
        self.assertEqual(self.snapshot(),before)
        saved=self.path.current('demo-student',stage_update=('mine',self.data(2,selected=False)))
        self.assertEqual([g['goalId'] for g in saved['weeklyGoals']['items']],['teacher:required'])
        self.assertEqual(saved['tasks'][0]['goalDueDate'],'2026-11-11')
        with self.assertRaises(HTTPException) as denied:
            self.path.current('demo-student',stage_update=('teacher:required',self.data(2)),preview=True)
        self.assertEqual(denied.exception.status_code,403)

    def test_stale_preview_cannot_overwrite_and_overdue_never_moves_itself(self):
        self.path.current('demo-student',stage_update=('mine',self.data()))
        self.path.current('demo-student',stage_update=('mine',self.data(2,'2026-11-14')),preview=True)
        self.path.current('demo-student',stage_update=('mine',self.data(2,'2026-11-12')))
        before=self.snapshot()
        with self.assertRaises(HTTPException) as conflict:
            self.path.current('demo-student',stage_update=('mine',self.data(2,'2026-11-14')))
        self.assertEqual(conflict.exception.status_code,409)
        self.assertEqual(self.snapshot(),before)
        self.clock+=timedelta(days=3)
        goal=self.path.current('demo-student')['weeklyGoals']['items'][0]
        self.assertEqual(goal['dueDate'],'2026-11-12')
        self.assertEqual(goal['status'],'overdue')
        self.assertEqual(goal['revision'],2)

    def test_shrink_preview_and_cancel_retry_preserve_original_definition(self):
        self.teaching.unpublish_course(self.cid)
        chapter=self.teaching.create_chapter(self.cid,NS(title='第二章',sort_order=2))['chapterId']
        section=self.teaching.create_section(self.cid,NS(chapter_id=chapter,title='第二节',sort_order=1))['sectionId']
        self.teaching.bind_videos(section,['weekly-plan-video'],['weekly-plan-video'])
        self.teaching.publish_course(self.cid,'demo-teacher')
        both=self.data();both.chapterIds=[self.week,chapter]
        first=self.path.current('demo-student',stage_update=('mine',both))
        self.assertEqual(first['weeklyGoals']['items'][0]['remainingVideos'],2)
        before=self.snapshot()
        shrink=self.path.current('demo-student',stage_update=('mine',self.data(2)),preview=True)
        self.assertEqual(shrink['adjustmentPreview']['after']['remainingVideos'],1)
        self.assertEqual(self.snapshot(),before)
        cancel=self.data(2,'2026-11-20',False)  # Edited form fields do not rewrite the cancelled definition.
        saved=self.path.current('demo-student',stage_update=('mine',cancel))
        self.assertEqual(self.path.current('demo-student',stage_update=('mine',cancel)),saved)
        with self.db.connection() as c:
            last=json.loads(c.execute('SELECT snapshot_json FROM student_stage_goal_history ORDER BY revision DESC LIMIT 1').fetchone()[0])
        self.assertEqual(set(last['chapterIds']),{self.week,chapter})
        self.assertEqual(last['dueDate'],'2026-11-11')

    def test_http_preview_authorization_and_durable_readback(self):
        self.app.state.pathway_service=self.path
        self.path.current('demo-student',stage_update=('mine',self.data()))
        url='/api/student/learning-path/stage-goals/mine/preview'
        payload=self.data(2,'2026-11-20').model_dump(mode='json')
        with TestClient(self.app) as client:
            self.app.state.pathway_service=self.path  # Lifespan recreates services; keep the fixture clock.
            self.assertEqual(client.post(url,json=payload).status_code,401)
            token=self.app.state.auth_service.login(dict(username='student',password='Student123!',role='student'),'test')[1]
            client.cookies.set(COOKIE,token)
            before=self.snapshot()
            response=client.post(url,json=payload)
            self.assertEqual(response.status_code,200,response.text)
            self.assertEqual(response.json()['adjustmentPreview']['after']['dueDate'],'2026-11-20')
            self.assertEqual(self.snapshot(),before)
            teacher=self.app.state.auth_service.login(dict(username='teacher',password='Teacher123!',role='teacher'),'test')[1]
            client.cookies.set(COOKIE,teacher)
            self.assertEqual(client.post(url,json=payload).status_code,403)
