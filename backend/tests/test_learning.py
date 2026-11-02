import json
import sqlite3
import unittest
from unittest.mock import patch
from fastapi import HTTPException
from fastapi.testclient import TestClient
import test_playback as fixtures
from backend.app.core.auth import AuthService
from backend.app.main import create_app
from backend.app.modules.student.models import SessionInput, EvidenceInput
from backend.app.modules.student.service import LearningService, DAY_MS, union_duration
from backend.app.modules.student.contracts import TeachingGateway


class BoundTeaching(TeachingGateway):
    enabled = True
    def get_binding(self, course, week, section, video):
        return {'course_id': course, 'week_id': week, 'section_id': section} if course == 'course-1' and section in ('s1', 's2') else None
    def get_roster(self, course):
        return ['demo-student'] if course == 'course-1' else None
    def get_required_items(self, course):
        return [{'kind': 'video', 'video_id': 'demo-video-001', 'section_id': section} for section in ('s1', 's2')]
    def get_points(self, video, course_id=None):
        return [{'id': 'point-1', 'name': '正式知识点'}]


class LearningTests(unittest.TestCase):
    def setUp(self):
        fixtures.PlaybackTests.setUp(self)
        AuthService(self.db).initialize()
        self.clock = 1793491200000
        self.learning = LearningService(self.db, self.publication, now=lambda: self.clock)

    def start(self, key='open-1', **extra):
        return self.learning.start('demo-student', SessionInput(requestKey=key, videoId='demo-video-001', **extra))

    def event(self, session, event_id='e1', sequence=1, offset=1000, position=1000, ranges=None, kind='heartbeat'):
        return EvidenceInput(eventId=event_id, sessionId=session['sessionId'], sequence=sequence, offsetMs=offset,
                             positionMs=position, kind=kind, activeRanges=ranges if ranges is not None else [
                                 {'startOffsetMs': offset - 1000, 'endOffsetMs': offset, 'fromPositionMs': position - 1000, 'toPositionMs': position}])

    def test_saved_progress_and_append_only_idempotent_events(self):
        session = self.start(); event = self.event(session)
        self.clock += 1000
        self.assertFalse(self.learning.record('demo-student', event)['duplicate'])
        self.assertTrue(self.learning.record('demo-student', event)['duplicate'])
        self.assertEqual(self.learning.progress('demo-student', 'demo-video-001')['positionMs'], 1000)
        self.assertEqual(self.learning.portrait('demo-student')['stats']['studyDurationMs'], 1000)
        self.db.initialize()
        reopened = LearningService(self.db, self.publication, now=lambda: self.clock)
        self.assertEqual(reopened.progress('demo-student', 'demo-video-001')['positionMs'], 1000)
        self.assertEqual(reopened.portrait('demo-student')['stats']['studyDurationMs'], 1000)
        with self.db.transaction() as c:
            with self.assertRaises(sqlite3.IntegrityError): c.execute("UPDATE learning_evidence SET position_ms=0")
        changed = event.model_copy(update={'position_ms': 2000})
        with self.assertRaises(HTTPException): self.learning.record('demo-student', changed)

    def test_session_request_key_and_assistant_exclusion(self):
        session = self.start()
        self.assertEqual(session['sessionId'], self.start()['sessionId'])
        with self.assertRaises(HTTPException): self.start(source='resource')
        self.assertFalse(self.start('assistant', source='assistant')['tracking'])
        with self.db.connection() as c:
            self.assertEqual(c.execute('SELECT count(*) FROM learning_sessions').fetchone()[0], 1)

    def test_parallel_tabs_union_duration_and_old_packet_does_not_rewind(self):
        a, b = self.start('a'), self.start('b')
        self.clock += 3000
        self.learning.record('demo-student', self.event(a, 'a1', offset=2000, position=2000))
        self.learning.record('demo-student', self.event(b, 'b1', offset=2000, position=9000))
        self.learning.record('demo-student', self.event(a, 'a2', sequence=2, offset=3000, position=3000))
        self.learning.record('demo-student', self.event(b, 'b2', sequence=2, offset=2500, position=1000, ranges=[]))
        result = self.learning.portrait('demo-student')
        self.assertEqual(result['stats']['studyDurationMs'], 2000)
        self.assertEqual(self.learning.progress('demo-student', 'demo-video-001')['positionMs'], 3000)

    def test_pause_seek_and_background_cannot_add_unobserved_time(self):
        session = self.start(); self.clock += 60000
        for kwargs in ({'offset': 30000, 'position': 30000, 'ranges': [{'startOffsetMs': 0, 'endOffsetMs': 30000, 'fromPositionMs': 0, 'toPositionMs': 30000}]},
                       {'offset': 1000, 'position': 30000, 'ranges': [{'startOffsetMs': 0, 'endOffsetMs': 1000, 'fromPositionMs': 0, 'toPositionMs': 30000}]}):
            with self.assertRaises(HTTPException): self.learning.record('demo-student', self.event(session, **kwargs))
        self.learning.record('demo-student', self.event(session, offset=60000, position=30000, ranges=[], kind='checkpoint'))
        self.assertEqual(self.learning.portrait('demo-student')['stats']['studyDurationMs'], 0)

    def test_order_future_time_and_session_ownership_rejected(self):
        session = self.start()
        for event in (self.event(session, sequence=2), self.event(session, offset=9000)):
            with self.assertRaises(HTTPException): self.learning.record('demo-student', event)
        with self.assertRaises(HTTPException): self.learning.record('other-user', self.event(session))
        self.clock += DAY_MS + 1
        self.assertTrue(self.learning.record('demo-student', self.event(session))['accepted'])
        self.assertEqual(self.learning.progress('demo-student', 'demo-video-001')['positionMs'], 1000)

    def test_missing_binding_is_explicit_and_course_percent_unknown(self):
        session = self.start(source='course', courseId='invented', sectionId='invented')
        self.assertEqual(session['source'], 'direct')
        self.assertIn('reason', session['context'])
        self.assertIsNone(self.learning.course_progress('invented')['completion']['value'])

    def test_completion_is_manual_deduplicated_by_video_section_and_shared_resume(self):
        self.learning.teaching = BoundTeaching()
        a = self.start('a', source='course', courseId='course-1', weekId='w1', sectionId='s1')
        self.clock += 1000
        self.learning.record('demo-student', self.event(a))
        self.assertEqual(self.learning.course_progress('course-1')['completion']['value'], 0)
        for seq in (2, 3):
            self.learning.record('demo-student', self.event(a, f'complete-{seq}', sequence=seq, kind='complete', ranges=[]))
        self.assertEqual(self.learning.course_progress('course-1')['completion']['value'], .5)
        b = self.start('b', source='course', courseId='course-1', weekId='w1', sectionId='s2')
        self.assertEqual(b['progress']['positionMs'], 1000)
        self.assertFalse(b['completed'])
        self.learning.record('demo-student', self.event(b, 'complete-b', offset=0, position=1000, kind='complete', ranges=[]))
        self.assertEqual(self.learning.course_progress('course-1')['completion']['value'], 1)
        self.assertEqual(self.learning.portrait('demo-student')['stats']['completedVideoCount'], 1)

    def test_heartbeat_not_mastery_and_completion_needs_canonical_points(self):
        a = self.start(); self.clock += 1000
        self.learning.record('demo-student', self.event(a))
        self.learning.record('demo-student', self.event(a, 'complete-a', sequence=2, kind='complete', ranges=[]))
        self.assertEqual(self.learning.portrait('demo-student')['points'], [])
        self.learning.teaching = BoundTeaching()
        b = self.start('mapped'); self.clock += 1000
        self.learning.record('demo-student', self.event(b, 'mapped-heartbeat'))
        self.assertEqual(self.learning.portrait('demo-student')['points'], [])
        # A different course section produces a distinct completion fact.
        c = self.start('course', source='course', courseId='course-1', sectionId='s1')
        self.learning.record('demo-student', self.event(c, 'mapped-completion', offset=0, ranges=[], kind='complete'))
        p = self.learning.portrait('demo-student')
        self.assertEqual(p['points'][0]['mastery'], 1)
        self.assertIsNone(p['radar'][0]['value'])
        self.assertEqual(p['risk']['level'], 'unknown')
        self.assertIn('mapped-heartbeat', p['radar'][2]['evidenceRefs'])
        self.assertNotIn('mapped-completion', p['radar'][2]['evidenceRefs'])
        self.learning.teaching.get_points = lambda _, course_id=None: [{'id': f'point-{i}', 'name': f'知识点{i}'} for i in (1, 2, 3)]
        d = self.start('three-points', source='course', courseId='course-1', sectionId='s2')
        self.learning.record('demo-student', self.event(d, 'three-complete', offset=0, ranges=[], kind='complete'))
        knowledge = self.learning.portrait('demo-student')['radar'][0]
        self.assertEqual(knowledge['value'], 100)
        self.assertEqual(knowledge['evidenceRefs'], ['three-complete'])

    def test_portrait_missing_values_history_and_target_configuration(self):
        before = self.learning.portrait('demo-student')
        self.clock += 1000
        self.assertEqual(before['snapshotId'], self.learning.portrait('demo-student')['snapshotId'])
        self.assertTrue(all(row['mastery'] is None for row in before['trend']))
        self.assertEqual([r['value'] for r in before['radar']], [None, None, 0, None, None])
        self.learning.target_minutes = None
        after = self.learning.portrait('demo-student')
        self.assertEqual(after['version'], before['version'] + 1)
        self.assertIsNone(after['radar'][2]['value'])
        with self.db.connection() as c:
            stored = json.loads(c.execute('SELECT content_json FROM student_portrait_snapshots WHERE snapshot_id=?', (before['snapshotId'],)).fetchone()[0])
        self.assertEqual(stored, before)

    def test_time_union_boundaries(self):
        self.assertEqual(union_duration([(0, 10), (5, 20), (25, 30)], 7, 27), 15)

    def test_http_auth_student_isolation_and_teacher_reuse(self):
        app = create_app(self.db.settings, resource_store=self.store, analysis_client=self.model, start_worker=False)
        with TestClient(app) as client:
            self.assertEqual(client.get('/api/student/home').status_code, 401)
            login = lambda role: client.post('/api/auth/login', json={'username': role, 'password': f'{role.capitalize()}123!', 'role': role})
            self.assertEqual(login('student').status_code, 200)
            own = client.get('/api/student/student-twin').json()
            self.assertEqual(client.get('/api/teacher/students').status_code, 403)
            self.assertEqual(client.post('/api/student/learning-sessions', json={'requestKey': 'web', 'videoId': 'demo-video-001', 'studentId': 'other'}).status_code, 422)
            self.assertEqual(client.get('/api/student/evidence/unknown').status_code, 404)
            session = client.post('/api/student/learning-sessions', json={'requestKey': 'privacy', 'videoId': 'demo-video-001'}).json()
            event = self.event(session, offset=0, ranges=[], kind='checkpoint')
            self.assertEqual(client.post('/api/evidence', json=event.model_dump(by_alias=True)).status_code, 202)
            own = client.get('/api/student/student-twin').json()
            with self.db.transaction() as c:
                c.execute("INSERT INTO auth_users SELECT 'second-student','student2',role,name,salt,hash FROM auth_users WHERE id='demo-student'")
            self.assertEqual(client.post('/api/auth/login', json={'username': 'student2', 'password': 'Student123!', 'role': 'student'}).status_code, 200)
            self.assertEqual(client.get('/api/student/evidence/e1').status_code, 404)
            self.assertEqual(client.get('/api/student/student-twin', params={'snapshotId': own['snapshotId']}).status_code, 404)
            self.assertIsNone(client.get('/api/student/progress/demo-video-001').json()['progress'])
            self.assertEqual(client.post('/api/evidence', json=event.model_dump(by_alias=True)).status_code, 409)
            login('teacher')
            self.assertEqual(client.post('/api/evidence', json={}).status_code, 403)
            target = client.get('/api/teacher/students/demo-student/portrait').json()
            self.assertEqual(own, target)
            self.assertEqual(client.get('/api/teacher/students/nonexistent/portrait').status_code, 404)
            self.assertEqual(client.get('/api/teacher/students/demo-student/portrait', params={'snapshotId': own['snapshotId']}).json(), own)
            self.assertIsNone(client.get('/api/teacher/course-progress?courseId=unknown').json()['completion']['value'])
            login('admin')
            self.assertEqual(client.get('/api/teacher/students').status_code, 403)
