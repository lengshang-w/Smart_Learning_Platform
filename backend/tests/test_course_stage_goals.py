import unittest
from datetime import timedelta
from types import SimpleNamespace as NS
from fastapi import HTTPException
from fastapi.testclient import TestClient
import test_pathway as fixture
from backend.app.modules.teaching.stage_goals import CourseGoalService, CourseGoalInput
from backend.app.modules.student.stage_goals import StageGoalInput
from backend.app.modules.student.models import SessionInput, EvidenceInput
from backend.app.modules.teaching.gateway import CourseTeachingGateway
from watch_fixture import seed_watch


class CourseStageGoalTests(unittest.TestCase):
    def setUp(self):
        fixture.PathwayTests.setUp(self)
        self.goals = CourseGoalService(self.db, now=lambda:self.clock)

    def payload(self, due='2026-11-11', revision=1, status='active'):
        return CourseGoalInput(title='教师第一阶段',chapterIds=[self.week],dueDate=due,revision=revision,status=status)

    def test_overlap_earliest_deadline_budget_and_withdrawal(self):
        fixture.PathwayTests.bind_weekly_plan_video(self)
        self.path.current('demo-student', stage_update=('mine', StageGoalInput(courseId=self.cid,
            chapterIds=[self.week],dueDate='2026-11-20',revision=1)))
        self.goals.save(self.cid,'demo-teacher','teacher-goal',self.payload())
        plan = self.path.current('demo-student')
        self.assertEqual(len(plan['weeklyGoals']['items']),2)
        byid = {g['goalId']:g for g in plan['weeklyGoals']['items']}
        self.assertEqual(byid['teacher:teacher-goal']['shortfallMinutes'],2)
        self.assertEqual(byid['mine']['shortfallMinutes'],0)
        work = [i for day in plan['weekSchedule']['days'] for i in day['items']]
        self.assertEqual(sum(i['plannedMinutes'] for i in work),3)
        self.assertTrue(all(len(i['goalRefs'])==2 for i in work))
        self.assertTrue(all(i['goalDueDate']=='2026-11-11' for i in work))
        # A second teacher requirement shares the same work and preserves both deadlines.
        self.goals.save(self.cid,'demo-teacher','second',self.payload('2026-11-12'))
        shared = self.path.current('demo-student')
        self.assertEqual(sum(i['plannedMinutes'] for d in shared['weekSchedule']['days'] for i in d['items']),3)
        self.assertEqual(len(shared['tasks'][0]['goalRefs']),3)
        self.goals.save(self.cid,'demo-teacher','teacher-goal',self.payload('2026-11-19',2))
        self.goals.save(self.cid,'demo-teacher','second',self.payload('2026-11-12',2,'cancelled'))
        updated = self.path.current('demo-student')
        self.assertEqual(updated['tasks'][0]['goalDueDate'],'2026-11-19')
        self.goals.save(self.cid,'demo-teacher','teacher-goal',self.payload('2026-11-19',3,'cancelled'))
        cancelled = self.path.current('demo-student')
        self.assertEqual([g['goalId'] for g in cancelled['weeklyGoals']['items']],['mine'])
        self.assertEqual(cancelled['tasks'][0]['goalDueDate'],'2026-11-20')

    def test_unscheduled_shared_work_counts_for_each_goal(self):
        fixture.PathwayTests.bind_weekly_plan_video(self)
        self.clock += timedelta(days=4)  # Sunday: only one minute of budget before both deadlines.
        self.path.current('demo-student',stage_update=('mine',StageGoalInput(courseId=self.cid,
            chapterIds=[self.week],dueDate='2026-11-15',revision=1)))
        self.goals.save(self.cid,'demo-teacher','tight',self.payload('2026-11-15'))
        plan=self.path.current('demo-student')
        self.assertEqual(len(plan['weekSchedule']['unscheduled']),1)
        self.assertTrue(all(g['remainingMinutes']==3 and g['shortfallMinutes']==2 for g in plan['weeklyGoals']['items']))

    def test_membership_completion_and_revisions(self):
        saved=self.goals.save(self.cid,'demo-teacher','shared',self.payload('2026-11-20'))
        self.assertEqual(self.goals.save(self.cid,'demo-teacher','shared',self.payload('2026-11-20')),saved)
        with self.assertRaises(HTTPException):
            self.goals.save(self.cid,'demo-teacher','shared',self.payload('2026-11-21'))
        with self.assertRaises(HTTPException):
            self.goals.save(self.cid,'demo-student','bad',self.payload())
        with self.assertRaises(HTTPException):
            self.path.current('demo-student',stage_update=('teacher:shared',StageGoalInput(courseId=self.cid,
                chapterIds=[self.week],dueDate='2026-11-20',revision=1)))
        self.enrollment.leave('demo-student',self.cid,1)
        self.assertEqual(self.path.current('demo-student')['weeklyGoals']['items'],[])
        self.clock += timedelta(days=11)
        self.enrollment.add(self.cid,'demo-student','demo-teacher',2)
        self.assertEqual(self.path.current('demo-student')['weeklyGoals']['items'][0]['status'],'overdue')
        self.learning.teaching=CourseTeachingGateway(self.teaching)
        self.learning.now=lambda:int(self.clock.timestamp()*1000)
        session=self.learning.start('demo-student',SessionInput(requestKey='finish-goal',videoId='demo-video-001',
            source='course',courseId=self.cid,chapterId=self.week,sectionId=self.sid))
        seq=seed_watch(self.db,session,'watch-course-stage')
        self.learning.record('demo-student',EvidenceInput(eventId='finish-goal',sessionId=session['sessionId'],
            sequence=seq,kind='complete',offsetMs=0,positionMs=0,activeRanges=[]))
        self.assertEqual(self.path.current('demo-student')['weeklyGoals']['items'][0]['status'],'completed')

    def test_http_owner_and_member_progress(self):
        from datetime import datetime
        from backend.app.modules.student.portrait_rules import TZ
        payload=self.payload((datetime.now(TZ).date()+timedelta(days=2)).isoformat()).model_dump(mode='json')
        with TestClient(self.app) as client:
            url=f'/api/teacher/courses/{self.cid}/stage-goals/http-goal'
            self.assertEqual(client.put(url,json=payload).status_code,401)
            client.post('/api/auth/login',json=dict(username='student',password='Student123!',role='student'))
            self.assertEqual(client.put(url,json=payload).status_code,403)
            client.post('/api/auth/login',json=dict(username='teacher',password='Teacher123!',role='teacher'))
            self.assertEqual(client.put(url,json={**payload,'chapterIds':['foreign']}).status_code,422)
            self.assertEqual(client.put(url,json=payload).status_code,200)
            report=client.get(url+'/students').json()
            self.assertEqual(report['total'],1)
            self.assertEqual(report['items'][0]['progress']['source'],'teacher')
            self.assertEqual(report['items'][0]['progress']['videoCount'],1)
            self.enrollment.leave('demo-student',self.cid,1)
            self.assertEqual(client.get(url+'/students').json()['total'],0)

    def test_course_content_change_recounts_and_warns(self):
        self.goals.save(self.cid,'demo-teacher','contents',self.payload('2026-11-20'))
        first=self.path.current('demo-student')['weeklyGoals']['items'][0]
        self.assertFalse(first['contentChanged'])
        self.teaching.unpublish_course(self.cid)
        section=self.teaching.create_section(self.cid,NS(chapter_id=self.week,title='新增小节',sort_order=2))['sectionId']
        self.teaching.bind_videos(section,['demo-video-001'],['demo-video-001'])
        self.teaching.publish_course(self.cid,'demo-teacher')
        current=self.path.current('demo-student')['weeklyGoals']['items'][0]
        self.assertEqual(current['videoCount'],2)
        self.assertTrue(current['contentChanged'])
        self.assertNotEqual(current['scopeRevision'],first['scopeRevision'])
        self.assertTrue(self.path.current('demo-student')['weeklyGoals']['items'][0]['contentChanged'])
