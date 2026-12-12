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
from watch_fixture import seed_watch


class BoundTeaching(TeachingGateway):
    enabled = True
    def get_binding(self, course, chapter, section, video):
        return {'course_id': course, 'chapter_id': chapter, 'section_id': section} if course == 'course-1' and section in ('s1', 's2') else None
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
        # Stub gateway IDs must still reference real B rows under the unified foreign keys.
        with self.db.transaction() as c:
            c.execute("INSERT INTO courses(course_id,name,created_at,updated_at) VALUES ('course-1','Fixture','now','now')")
            c.execute("INSERT INTO chapters VALUES ('w1','course-1','Week',1,'now','now')")
            for number in (1,2):
                c.execute("INSERT INTO sections(section_id,course_id,chapter_id,title,sort_order,created_at,updated_at) VALUES (?,'course-1','w1','Section',?,'now','now')", (f's{number}',number))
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
            with self.assertRaises(sqlite3.IntegrityError): c.execute("UPDATE learning_events SET position_ms=0")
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
        a = self.start('a', source='course', courseId='course-1', chapterId='w1', sectionId='s1')
        self.clock += 1000
        self.learning.record('demo-student', self.event(a))
        self.assertEqual(self.learning.course_progress('course-1')['completion']['value'], 0)
        watch_a = seed_watch(self.db, a, 'watch-a')
        for seq in (watch_a, watch_a + 1):
            self.learning.record('demo-student', self.event(a, f'complete-{seq}', sequence=seq, kind='complete', ranges=[]))
        self.assertEqual(self.learning.course_progress('course-1')['completion']['value'], .5)
        b = self.start('b', source='course', courseId='course-1', chapterId='w1', sectionId='s2')
        self.assertEqual(b['progress']['positionMs'], 1000)
        self.assertFalse(b['completed'])
        watch_b = seed_watch(self.db, b, 'watch-b')
        self.learning.record('demo-student', self.event(b, 'complete-b', offset=0, position=1000, sequence=watch_b, kind='complete', ranges=[]))
        self.assertEqual(self.learning.course_progress('course-1')['completion']['value'], 1)
        self.assertEqual(self.learning.portrait('demo-student')['stats']['completedVideoCount'], 1)

    def test_completion_requires_mostly_watched_video(self):
        session = self.start()
        self.clock += 31000
        self.learning.record('demo-student', self.event(session, 'watch-half', offset=30000, position=30000,
            ranges=[{'startOffsetMs': n * 2500, 'endOffsetMs': (n + 1) * 2500,
                     'fromPositionMs': n * 2500, 'toPositionMs': (n + 1) * 2500} for n in range(12)]))
        early = self.event(session, 'early-complete', sequence=2, offset=30000, position=30000, ranges=[], kind='complete')
        first = self.learning.record('demo-student', early)
        self.assertFalse(first['completed'])
        self.assertIn('80%', first['completionMessage'])
        self.assertFalse(self.learning.progress('demo-student', 'demo-video-001')['completed'])
        self.clock += 21000
        self.learning.record('demo-student', self.event(session, 'watch-rest', sequence=3, offset=50000, position=50000,
            ranges=[{'startOffsetMs': 30000 + n * 2500, 'endOffsetMs': 30000 + (n + 1) * 2500,
                     'fromPositionMs': 30000 + n * 2500, 'toPositionMs': 30000 + (n + 1) * 2500} for n in range(8)]))
        replay = self.learning.record('demo-student', early)
        self.assertEqual(replay, {**first, 'duplicate': True})
        finished = self.event(session, 'late-complete', sequence=4, offset=50000, position=50000,
                              ranges=[], kind='complete')
        self.assertTrue(self.learning.record('demo-student', finished)['completed'])
        self.assertTrue(self.learning.record('demo-student', finished)['completed'])
        self.assertTrue(self.learning.progress('demo-student', 'demo-video-001')['completed'])
        with self.db.connection() as c:
            self.assertEqual(c.execute("SELECT kind FROM learning_events WHERE event_id='early-complete'").fetchone()[0],
                             'checkpoint')
            self.assertEqual(c.execute('SELECT source_event_id FROM learning_completions').fetchone()[0], 'late-complete')

    def test_heartbeat_not_mastery_and_completion_needs_canonical_points(self):
        a = self.start(); self.clock += 1000
        self.learning.record('demo-student', self.event(a))
        watch_a = seed_watch(self.db, a, 'watch-heartbeat')
        self.learning.record('demo-student', self.event(a, 'complete-a', sequence=watch_a, kind='complete', ranges=[]))
        self.assertEqual(self.learning.portrait('demo-student')['points'], [])
        self.learning.teaching = BoundTeaching()
        b = self.start('mapped'); self.clock += 1000
        self.learning.record('demo-student', self.event(b, 'mapped-heartbeat'))
        self.assertEqual(self.learning.portrait('demo-student')['points'], [])
        # A different course section produces a distinct completion fact.
        original=self.publication.read_published
        self.publication.read_published=lambda rid: {**original(rid),'knowledge_point_source':'course',
            'video_knowledge_point_ids':['c-point'],'video_knowledge_points':['C正式知识点']}
        c = self.start('course', source='course', courseId='course-1', sectionId='s1')
        watch_c = seed_watch(self.db, c, 'watch-mapped')
        self.learning.record('demo-student', self.event(c, 'mapped-completion', offset=0, ranges=[], kind='complete', sequence=watch_c))
        p = self.learning.portrait('demo-student')
        self.assertIsNone(p['points'][0]['mastery'])
        self.assertIsNone(p['radar'][0]['value'])
        self.assertEqual(p['risk']['level'], 'unknown')
        self.assertIsNone(p['radar'][2]['value'])
        self.assertIn('mapped-heartbeat', p['trend'][-1]['evidenceRefs'])
        self.assertNotIn('mapped-completion', p['radar'][2]['evidenceRefs'])
        self.learning.teaching.get_points = lambda _, course_id=None: [{'id': f'point-{i}', 'name': f'知识点{i}'} for i in (1, 2, 3)]
        d = self.start('three-points', source='course', courseId='course-1', sectionId='s2')
        watch_d = seed_watch(self.db, d, 'watch-three')
        self.learning.record('demo-student', self.event(d, 'three-complete', offset=0, ranges=[], kind='complete', sequence=watch_d))
        knowledge = self.learning.portrait('demo-student')['radar'][0]
        self.assertIsNone(knowledge['value'])
        self.assertEqual(knowledge['evidenceRefs'], [])
        self.clock += 3 * DAY_MS
        current = self.learning.portrait('demo-student')
        self.assertIsNone(current['radar'][3]['value'])
        self.assertTrue(all(day['mastery'] is None for day in current['trend']))

    def test_portrait_missing_values_history_and_target_configuration(self):
        before = self.learning.portrait('demo-student')
        self.clock += 1000
        self.assertEqual(before['snapshotId'], self.learning.portrait('demo-student')['snapshotId'])
        self.assertTrue(all(row['mastery'] is None for row in before['trend']))
        self.assertEqual([r['value'] for r in before['radar']], [None] * 5)
        self.learning.target_minutes = None
        after = self.learning.portrait('demo-student')
        self.assertEqual(after['snapshotId'], before['snapshotId'])  # legacy env target is not a historical plan
        self.assertIsNone(after['radar'][2]['value'])
        with self.db.connection() as c:
            stored = json.loads(c.execute('SELECT content_json FROM student_portrait_snapshots WHERE snapshot_id=?', (before['snapshotId'],)).fetchone()[0])
        self.assertEqual(stored, before)

    def test_old_rule_snapshot_preserved_and_new_rule_is_not_reused(self):
        with self.db.transaction() as c:
            legacy = {'ruleVersion': 'video-evidence-v1.1', 'snapshotId': 'legacy', 'version': 1,
                      'radar': [{'key': 'knowledge', 'value': 100}]}
            c.execute('INSERT INTO student_portrait_snapshots VALUES (?,?,?,?,?,?,?)',
                      ('legacy', 'demo-student', 1, '2026-10-31T00:00:00.000Z', 'video-evidence-v1.1', 'a'*64, json.dumps(legacy)))
        current = self.learning.portrait('demo-student')
        self.assertEqual(current['version'], 2)
        self.assertEqual(current['ruleVersion'], 'learning-portrait-v2.6')
        self.assertIsNone(current['radar'][0]['value'])
        with self.db.connection() as c:
            self.assertEqual(json.loads(c.execute("SELECT content_json FROM student_portrait_snapshots WHERE snapshot_id='legacy'").fetchone()[0]), legacy)

    def test_active_day_uses_union_threshold_and_excludes_today(self):
        from datetime import datetime
        from backend.app.modules.student.service import LOCAL_TZ
        midnight = int(datetime.fromtimestamp(self.clock / 1000, LOCAL_TZ).replace(hour=0, minute=0, second=0, microsecond=0).timestamp() * 1000)
        rows = [dict(event_id='a', start_ms=midnight - DAY_MS, end_ms=midnight - DAY_MS + 600000),
                dict(event_id='b', start_ms=midnight - DAY_MS, end_ms=midnight - DAY_MS + 600000),
                dict(event_id='c', start_ms=midnight - 2 * DAY_MS, end_ms=midnight - 2 * DAY_MS + 599999),
                dict(event_id='d', start_ms=midnight, end_ms=midnight + 600000)]
        with patch.object(self.learning, 'rows', return_value=([], rows, set())):
            current = self.learning.portrait('demo-student')
        self.assertEqual(current['stats']['activeDays7'], 1)
        self.assertEqual(current['stats']['studyDurationMs'], 1799999)

    def test_latest_navigation_uses_video_list_order_and_quiz_end_time_even_today(self):
        session = self.start()
        for seq, event_id in enumerate(('z-old', 'a-new'), 1):
            self.clock += 1000
            self.learning.record('demo-student', self.event(session, event_id, seq, seq * 1000, seq * 1000))
        rows = [dict(event_id='quiz:' + key, start_ms=end - 500, end_ms=end,
                     attempt_id='test', quiz_id='test', course_id='course-1')
                for key, end in [('a:2', self.clock), ('z:2', self.clock - 1000)]]
        with patch('backend.app.modules.student.service.quiz_intervals', return_value=rows):
            portrait = self.learning.portrait('demo-student')
        latest = portrait['latestEvidence']
        self.assertEqual(latest, {'video': 'a-new', 'quiz': 'quiz:a:2'})
        self.assertEqual(latest['video'], self.learning.evidence('demo-student')['items'][0]['eventId'])
        for axis in portrait['radar'][2:4]:
            self.assertEqual(axis['evidenceRefs'], [])

    def test_plan_revision_generates_new_snapshot(self):
        from backend.app.modules.student.portrait_rules import PortraitGateway
        gateway = PortraitGateway()
        plan = {'scope': 'student', 'revision': 'p1', 'startsOn': '2026-10-31',
                'days': [{'date': '2026-10-31', 'targetMinutes': 30, 'revision': 'd1', 'coverageKnown': True}]}
        gateway.get_plan = lambda student, now: plan
        self.learning.portrait_gateway = gateway
        before = self.learning.portrait('demo-student')
        self.assertEqual(before['radar'][2]['value'], 0)
        self.assertEqual(before['radar'][2]['status'], 'ready')
        plan['revision'] = 'p2'
        after = self.learning.portrait('demo-student')
        self.assertEqual(after['version'], before['version'] + 1)
        with self.db.connection() as c:
            saved = json.loads(c.execute('SELECT content_json FROM student_portrait_snapshots WHERE snapshot_id=?', (before['snapshotId'],)).fetchone()[0])
        self.assertEqual(saved['radar'][2]['planRevision'], 'p1')

    def test_time_union_boundaries(self):
        self.assertEqual(union_duration([(0, 10), (5, 20), (25, 30)], 7, 27), 15)

    def test_http_auth_student_isolation_and_teacher_reuse(self):
        from backend.app.modules.student.enrollment import EnrollmentService
        from backend.app.modules.teaching.service import TeachingService
        with self.db.transaction() as c:
            c.execute("UPDATE courses SET teacher_id='demo-teacher' WHERE course_id='course-1'")
        EnrollmentService(self.db, TeachingService(self.db)).add('course-1', 'demo-student', 'demo-teacher')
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
                c.execute("INSERT INTO users SELECT 'second-student','student2',name,role,status,password_hash,password_salt,created_at_source,created_at,updated_at FROM users WHERE user_id='demo-student'")
            self.assertEqual(client.post('/api/auth/login', json={'username': 'student2', 'password': 'Student123!', 'role': 'student'}).status_code, 200)
            self.assertEqual(client.get('/api/student/evidence/e1').status_code, 404)
            self.assertEqual(client.get('/api/student/student-twin', params={'snapshotId': own['snapshotId']}).status_code, 404)
            self.assertIsNone(client.get('/api/student/progress/demo-video-001').json()['progress'])
            self.assertEqual(client.post('/api/evidence', json=event.model_dump(by_alias=True)).status_code, 409)
            login('teacher')
            self.assertEqual(client.post('/api/evidence', json={}).status_code, 403)
            target = client.get('/api/teacher/students/demo-student/portrait').json()
            self.assertEqual(own['stats'], target['stats'])
            self.assertEqual(own['snapshotId'], target['snapshotId'])
            self.assertEqual(target['quizSummary'], own['quizSummary'])
            self.assertEqual(target['radar'], own['radar'])
            self.assertFalse(next(a for a in target['radar'] if a['key']=='quiz')['ready'])
            self.assertEqual(client.get('/api/teacher/students/nonexistent/portrait').status_code, 404)
            self.assertEqual(client.get('/api/teacher/students/demo-student/portrait', params={'snapshotId': own['snapshotId']}).json(), target)
            self.assertEqual(client.get('/api/teacher/course-progress?courseId=unknown').status_code, 404)
            login('admin')
            self.assertEqual(client.get('/api/teacher/students').status_code, 403)
