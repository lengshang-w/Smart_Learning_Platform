"""Regressions for resource isolation, frozen drafts, default progression and quiz time."""
import unittest
from datetime import datetime, timedelta
from unittest.mock import patch

from fastapi import HTTPException
from fastapi.testclient import TestClient

import test_pathway as path_fixture
import test_quiz_pathway as quiz_fixture
from backend.app.core.auth import COOKIE
from backend.app.modules.resources.uploads import UploadError
from backend.app.modules.student.habit_budget import daily_budget
from backend.app.modules.student.path_execution import PathExecution
from backend.app.modules.student.portrait_rules import TZ
from backend.app.modules.student.quiz_time import ActivityInput, record, intervals
from backend.app.modules.student.stage_goals import StageGoalInput
from backend.app.modules.teaching.gateway import CourseTeachingGateway
from backend.app.modules.student.models import SessionInput, EvidenceInput
from test_teaching import seed_video


class ResourceIsolationTests(unittest.TestCase):
    setUp = path_fixture.PathwayTests.setUp

    def test_missing_publication_degrades_but_unexpected_errors_surface(self):
        with patch.object(self.learning, 'formal_video', side_effect=UploadError('RESULT_NOT_FOUND', 'missing', 404)):
            result = self.path.current('demo-student')
        self.assertEqual(result['unavailableVideos'], 1)
        self.assertEqual(result['tasks'], [])
        self.assertEqual(len(result['weekSchedule']['unscheduled']), 1)
        # A programmer/server error must not be silently disguised as missing content.
        with patch.object(self.learning, 'formal_video', side_effect=UploadError('BROKEN', 'unexpected', 500)):
            with self.assertRaises(UploadError):
                self.path.current('demo-student')


class QuizRepairTests(unittest.TestCase):
    setUp = quiz_fixture.QuizPathwayTests.setUp
    start = quiz_fixture.QuizPathwayTests.start
    payload = quiz_fixture.QuizPathwayTests.payload

    def test_no_goal_still_schedules_quiz_and_requires_submission(self):
        result = self.path.current('demo-student')
        self.assertEqual(result['weeklyGoals']['items'], [])
        quiz = next(item for item in result['tasks'] if item.get('quizId') == self.qid)
        self.assertEqual(quiz['durationMinutes'], 4)
        self.assertFalse(quiz.get('weeklyGoal', False))
        self.assertNotIn('goalDueDate', quiz)
        attempt = self.start()
        self.student.write('demo-student', attempt['attemptId'], self.payload(single=['choice-beta']), True)
        refreshed = self.path.current('demo-student')
        self.assertFalse(any(i.get('quizId') == self.qid and not i['checked'] for i in refreshed['tasks']))
        retry = self.start('retry')
        reopened = self.path.current('demo-student')
        self.assertTrue(any(i.get('attemptId') == retry['attemptId'] and not i['checked'] for i in reopened['tasks']))

    def test_frozen_draft_precedes_added_video_and_ignores_cleared_items(self):
        self.path.now = lambda: datetime(2026, 11, 23, 12, tzinfo=TZ)
        attempt = self.start()
        seed_video(self.db, 'new-video', published=True)
        self.teaching.unpublish_course(self.cid)
        self.teaching.bind_videos(self.sid, ['new-video'], ['new-video'])
        self.teaching.publish_course(self.cid, self.teacher)
        with self.db.transaction() as c:
            c.execute('DELETE FROM quiz_items WHERE quiz_id=?', (self.qid,))
            chapter = c.execute('SELECT chapter_id FROM sections WHERE section_id=?', (self.sid,)).fetchone()[0]
        result = self.path.current('demo-student', stage_update=('frozen', StageGoalInput(
            courseId=self.cid, chapterIds=[chapter], dueDate='2026-11-30', revision=1)))
        quiz = result['tasks'][0]
        self.assertEqual(quiz['attemptId'], attempt['attemptId'])
        self.assertEqual(quiz['questionCount'], 2)
        self.assertEqual(quiz['durationMinutes'], 4)
        self.assertFalse(any('题目' in i['reason'] for i in result['weeklyGoals']['items'][0]['unavailableItems']))
        self.assertEqual(len(self.student.get('demo-student', attempt['attemptId'])['paper']['items']), 2)
        self.student.write('demo-student', attempt['attemptId'], self.payload(), True)

    def beat(self, attempt, sequence, stamp, active=True, session='tab-a'):
        return record(self.db, 'demo-student', attempt, ActivityInput(sessionId=session, sequence=sequence, active=active), now=stamp)

    def test_time_dedup_idle_gaps_membership_and_submission(self):
        attempt = self.start()['attemptId']
        t = int(datetime(2026, 11, 23, 12, tzinfo=TZ).timestamp()*1000)
        self.assertEqual(self.beat(attempt, 1, t)['recordedMs'], 0)
        self.assertEqual(self.beat(attempt, 2, t+15000)['recordedMs'], 15000)
        self.assertEqual(self.beat(attempt, 2, t+20000)['recordedMs'], 0)
        self.assertEqual(self.beat(attempt, 3, t+30000, False)['recordedMs'], 0)
        self.assertEqual(self.beat(attempt, 4, t+45000)['recordedMs'], 0)
        self.assertEqual(self.beat(attempt, 5, t+90000)['recordedMs'], 0)
        self.assertEqual(self.beat(attempt, 7, t+100000)['recordedMs'], 0)
        # Another tab reports the same interval; global totals must not double it.
        self.beat(attempt, 1, t, session='tab-b')
        self.beat(attempt, 2, t+15000, session='tab-b')
        self.learning.now = lambda: t+110000
        portrait = self.learning.portrait('demo-student')
        self.assertEqual(portrait['stats']['studyDurationMs'], 15000)
        self.assertEqual(portrait['stats']['quizDurationMs'], 15000)
        self.assertEqual(portrait['quizTimeEvidence'][0]['intervalCount'], 2)
        detail = self.learning.evidence('demo-student', event_id='quiz:tab-a:2')['items'][0]
        self.assertEqual(detail['kind'], 'quiz')
        self.assertEqual(detail['observedDurationMs'], 15000)
        self.assertEqual(len(detail['activeRanges']), 1)
        for student, ref in [('other', 'quiz:tab-a:2'), ('demo-student', 'quiz:tab-a:99')]:
            with self.assertRaises(HTTPException) as error:
                self.learning.evidence(student, event_id=ref)
            self.assertEqual(error.exception.status_code, 404)
        self.assertEqual(self.learning.portrait('demo-student')['snapshotId'], portrait['snapshotId'])
        with self.db.connection() as c:
            self.assertEqual(PathExecution(c, 'demo-student', '2026-11-23').total, 15000)
            self.assertEqual(daily_budget(c, 'demo-student', '2026-11-24')['budgetEvidence']['averageMinutes'], .08)
        self.student.write('demo-student', attempt, self.payload(), True)
        with self.assertRaises(HTTPException): self.beat(attempt, 8, t+115000)
        again = self.start('again')['attemptId']
        self.enrollment.leave('demo-student', self.cid, 1)
        with self.assertRaises(HTTPException): self.beat(again, 1, t+120000)

    def test_http_activity_authorization_and_no_client_duration(self):
        attempt = self.start()['attemptId']
        with TestClient(self.app) as client:
            url = f'/api/student/quiz-attempts/{attempt}/activity'
            body = dict(sessionId='http', sequence=1, active=True)
            self.assertEqual(client.post(url, json=body).status_code, 401)
            token = self.app.state.auth_service.login(dict(username='student', password='Student123!', role='student'), 'test')[1]
            client.cookies.set(COOKIE, token)
            self.assertEqual(client.post(url, json={**body, 'durationMs': 999999}).status_code, 422)
            self.assertEqual(client.post(url, json=body).status_code, 200)
            self.assertEqual(client.post(url, json=body).json()['recordedMs'], 0)
            self.assertEqual(client.post('/api/student/quiz-attempts/missing/activity', json=body).status_code, 404)

    def test_video_quiz_union_midnight_and_teacher_duration(self):
        attempt = self.start()['attemptId']
        seed_video(self.db, 'time-video', published=True)
        self.teaching.unpublish_course(self.cid)
        self.teaching.bind_videos(self.sid, ['time-video'], ['time-video'])
        self.teaching.publish_course(self.cid, self.teacher)
        self.learning.teaching = CourseTeachingGateway(self.teaching)
        self.learning.formal_video = lambda video, segment=None: dict(video_title=video, duration_ms=60000,
            understanding_revision=1, video_knowledge_point_ids=[], video_knowledge_points=[])
        clock = datetime(2026, 11, 23, 23, 59, 45, tzinfo=TZ)
        self.learning.now = lambda: int(clock.timestamp()*1000)
        with self.db.connection() as c:
            chapter = c.execute('SELECT chapter_id FROM sections WHERE section_id=?', (self.sid,)).fetchone()[0]
        session = self.learning.start('demo-student', SessionInput(requestKey='overlap', videoId='time-video',
            source='course', courseId=self.cid, chapterId=chapter, sectionId=self.sid))
        t = self.learning.now()
        self.beat(attempt, 1, t)
        clock += timedelta(seconds=30)
        self.beat(attempt, 2, t+30000)
        self.learning.record('demo-student', EvidenceInput(eventId='overlap', sessionId=session['sessionId'],
            sequence=1, kind='heartbeat', offsetMs=30000, positionMs=30000,
            activeRanges=[dict(startOffsetMs=i*1000, endOffsetMs=(i+1)*1000, fromPositionMs=i*1000, toPositionMs=(i+1)*1000) for i in range(30)]))
        portrait = self.learning.portrait('demo-student')
        self.assertEqual(portrait['stats']['studyDurationMs'], 30000)
        self.assertEqual(portrait['stats']['quizDurationMs'], 30000)
        self.assertEqual(portrait['stats']['videoDurationMs'], 30000)
        self.assertEqual(portrait['stats']['todayDurationMs'], 15000)
        with self.db.connection() as c:
            self.assertEqual(PathExecution(c, 'demo-student', '2026-11-23').total, 15000)
            self.assertEqual(PathExecution(c, 'demo-student', '2026-11-24').total, 15000)
        course = self.learning.course_progress(self.cid)
        self.assertEqual(course['items'][0]['studyDurationMs'], 30000)
