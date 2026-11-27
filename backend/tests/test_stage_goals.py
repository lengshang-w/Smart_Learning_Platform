import unittest
from collections import deque
from datetime import timedelta
from types import SimpleNamespace as NS
from fastapi import HTTPException
from fastapi.testclient import TestClient
import test_pathway as fixture
import test_student_enrollment as enrollment_fixture
from backend.app.modules.student.stage_goals import StageGoalInput, progress
from backend.app.modules.student.models import SessionInput, EvidenceInput
from watch_fixture import seed_watch
from backend.app.modules.teaching.gateway import CourseTeachingGateway
from backend.app.modules.student.week_schedule import plan_day


class StageGoalTests(unittest.TestCase):
    def setUp(self):
        fixture.PathwayTests.setUp(self)

    def goal(self, chapters=None, due='2026-11-20', revision=1, selected=True):
        return StageGoalInput(courseId=self.cid, chapterIds=chapters or [self.week],
                              dueDate=due, revision=revision, selected=selected)

    def test_scope_cross_week_revision_and_cancel(self):
        self.teaching.unpublish_course(self.cid)
        chapter = self.teaching.create_chapter(self.cid, NS(title='第二章', sort_order=2))['chapterId']
        section = self.teaching.create_section(self.cid, NS(chapter_id=chapter, title='第二节', sort_order=1))['sectionId']
        self.teaching.bind_videos(section, ['demo-video-001'], ['demo-video-001'])
        self.teaching.publish_course(self.cid, 'demo-teacher')
        first = self.path.current('demo-student', stage_update=('stage-a', self.goal()))
        goal = first['weeklyGoals']['items'][0]
        self.assertEqual(goal['videoCount'], 1)
        self.assertEqual(goal['dueDate'], '2026-11-20')
        self.assertEqual(first['weekSchedule']['days'][-1]['dayKey'], '2026-11-20')
        self.assertEqual({task['chapterId'] for task in first['tasks']}, {self.week})
        self.assertEqual(self.path.current('demo-student', stage_update=('stage-a', self.goal())), first)
        self.clock += timedelta(days=7)
        self.assertEqual(self.path.current('demo-student')['weeklyGoals']['items'][0]['goalId'], 'stage-a')
        with self.assertRaises(HTTPException) as conflict:
            self.path.current('demo-student', stage_update=('stage-b', self.goal()))
        self.assertEqual(conflict.exception.status_code, 409)
        updated = self.path.current('demo-student', stage_update=('stage-a', self.goal([chapter], revision=2)))
        self.assertEqual(updated['weeklyGoals']['items'][0]['chapterIds'], [chapter])
        removed = self.path.current('demo-student', stage_update=('stage-a', self.goal([chapter], revision=3, selected=False)))
        self.assertEqual(removed['weeklyGoals']['items'], [])

    def test_deadline_risk_and_overdue_persist(self):
        fixture.PathwayTests.bind_weekly_plan_video(self)
        result = self.path.current('demo-student', stage_update=('tight', self.goal(due='2026-11-11')))
        goal = result['weeklyGoals']['items'][0]
        self.assertEqual(goal['status'], 'at_risk')
        self.assertEqual(goal['remainingMinutes'], 3)
        self.assertEqual(goal['shortfallMinutes'], 2)
        self.assertEqual(goal['requiredDailyMinutes'], 3)
        self.clock += timedelta(days=1)
        self.assertEqual(self.path.current('demo-student')['weeklyGoals']['items'][0]['status'], 'overdue')

    def test_completion_requires_actual_learning_not_checkbox(self):
        self.learning.teaching = CourseTeachingGateway(self.teaching)
        self.learning.now = lambda: int(self.clock.timestamp() * 1000)
        result = self.path.current('demo-student', stage_update=('finish', self.goal()))
        task = result['tasks'][0]
        checked = self.path.current('demo-student', toggle=NS(
            taskKey=task['taskKey'], checked=True, revision=result['revision']))
        self.assertNotEqual(checked['weeklyGoals']['items'][0]['status'], 'completed')
        session = self.learning.start('demo-student', SessionInput(
            requestKey='stage-finish', videoId='demo-video-001', source='course', courseId=self.cid,
            chapterId=self.week, sectionId=self.sid))
        seq = seed_watch(self.db, session, 'watch-stage')
        self.learning.record('demo-student', EvidenceInput(
            eventId='stage-finish', sessionId=session['sessionId'], sequence=seq,
            kind='complete', offsetMs=0, positionMs=0, activeRanges=[]))
        result = self.path.current('demo-student')
        self.assertEqual(result['weeklyGoals']['items'][0]['status'], 'completed')
        self.assertEqual(result['weeklyGoals']['items'][0]['completedVideos'], 1)
        self.assertEqual(result['weeklyGoals']['items'][0]['remainingMinutes'], 0)

    def test_earlier_deadline_precedes_course_fairness(self):
        def entry(course, due, number):
            return dict(item=dict(courseId=course, taskKey=course+str(number), videoId=course+str(number),
                durationMs=60000, priority=1, weeklyGoal=True, goalId=course, goalDueDate=due),
                left=1, position=0, available=True)
        queues = {'a': deque([entry('a', '2026-11-20', 1)]),
                  'b': deque([entry('b', '2026-11-11', 1)])}
        urgent = plan_day(self.clock, 1, [], [], queues, {'b': 100}, None, ())
        self.assertEqual([t['courseId'] for t in urgent['items']], ['b'])
        queues = {course: deque([entry(course, '2026-11-20', n) for n in (1, 2)]) for course in ('a', 'b')}
        fair = plan_day(self.clock, 4, [], [], queues, {}, None, ())
        self.assertEqual([t['courseId'] for t in fair['items']], ['a', 'b', 'a', 'b'])

    def test_missing_chapter_cannot_be_reported_as_completed(self):
        goal = dict(courseId=self.cid, chapterIds=[self.week], goalId='missing', dueDate='2026-11-20',
            available=True, videoCount=1, completedVideos=1, quizCount=0, completedQuizzes=0,
            unavailableItems=[{'reason': '章节已删除'}])
        progress({'items': [goal]}, {'days': [], 'unscheduled': []}, self.clock)
        self.assertEqual(goal['status'], 'blocked')

    def test_waiting_head_gains_one_level_every_five_allocations(self):
        def queue(course, due, priority, count):
            return deque(dict(item=dict(courseId=course, taskKey=f'{course}{n}', videoId=f'{course}{n}',
                durationMs=60000, priority=priority, weeklyGoal=True, goalId=course, goalDueDate=due),
                left=1, position=0, available=True) for n in range(count))

        for priority, expected_losses in ((1, 5), (0, 10)):
            with self.subTest(priority=priority):
                queues = {'a': queue('a', '2026-11-12', priority, 17), 'b': queue('b', '2026-11-20', 1, 2)}
                schedule = plan_day(self.clock, expected_losses + 1, [], [], queues, {}, None, ())
                items = schedule['items']
                self.assertEqual([t['courseId'] for t in items], ['a'] * expected_losses + ['b'])
                self.assertEqual(items[-1]['competitionBonus'], expected_losses // 5)
                self.assertEqual(items[-1]['competitionLosses'], expected_losses)
                self.assertEqual(queues['b'][0].get('losses', 0), 0)

    def test_protected_quiz_keeps_precedence_and_unschedulable_quiz_costs_no_round(self):
        for quiz_minutes, expected in ((1, ['quiz', 'video']), (3, ['video'])):
            quiz = dict(item=dict(courseId='q', taskKey='quiz', quizId='q', priority=2), left=quiz_minutes,
                        position=None, available=True)
            video = dict(item=dict(courseId='v', taskKey='video', videoId='v', priority=2, durationMs=180000),
                         left=3, position=0, available=True, losses=100)
            items = plan_day(self.clock, 2, [], [quiz, video], {}, {}, None, ())['items']
            self.assertEqual([item['taskKey'] for item in items], expected)
            self.assertEqual(items[-1]['competitionLosses'], 100 + (quiz_minutes == 1))
            self.assertGreater(video['left'], 0)
            self.assertEqual(video['losses'], 0)

    def test_http_auth_scope_and_teacher_origin_guard(self):
        with TestClient(self.app) as client:
            self.app.state.pathway_service.now = lambda: self.clock
            url = '/api/student/learning-path/stage-goals/mine'
            payload = self.goal().model_dump(mode='json')
            self.assertEqual(client.put(url, json=payload).status_code, 401)
            enrollment_fixture.EnrollmentTests.login(self, client, 'student')
            bad = {**payload, 'chapterIds': ['other-course-chapter']}
            self.assertEqual(client.put(url, json=bad).status_code, 422)
            self.assertEqual(client.put(url, json={**payload, 'dueDate': '2026-11-10'}).status_code, 422)
            self.assertEqual(client.put(url, json={**payload, 'dueDate': '9999-12-31'}).status_code, 422)
            saved = client.put(url, json=payload)
            self.assertEqual(saved.status_code, 200, saved.text)
            self.assertEqual(client.get('/api/student/learning-path').json()['weeklyGoals']['items'][0]['goalId'], 'mine')
            with self.db.transaction() as c:
                c.execute("UPDATE student_stage_goals SET source='teacher' WHERE goal_id='mine'")
            self.assertEqual(client.put(url, json={**payload, 'revision': 2}).status_code, 403)
            enrollment_fixture.EnrollmentTests.login(self, client, 'teacher')
            self.assertEqual(client.put(url, json=payload).status_code, 403)
