import json
from pathlib import Path
import tempfile
import unittest
from unittest.mock import patch

from fastapi.testclient import TestClient

from backend.app.core.config import Settings
from backend.app.core.database import Database
from backend.app.db import seed_demo
from backend.app.main import create_app
from backend.app.modules.resources.analysis import AnalysisService, seed_test_candidates
from backend.app.modules.resources.playback import PlaybackService
from backend.app.modules.resources.publication import PublicationService
from backend.app.modules.resources.uploads import UploadError
from test_analysis import FakeModel, reply
from test_uploads import FakeStore


class CountingStore(FakeStore):
    def __init__(self):
        super().__init__(); self.signs = 0

    def sign(self, bucket, key):
        self.signs += 1
        return super().sign(bucket, key)


class PlaybackTests(unittest.TestCase):
    def setUp(self):
        temporary = tempfile.TemporaryDirectory(); self.addCleanup(temporary.cleanup)
        root = Path(temporary.name)
        self.db = Database(Settings(root, root / 'platform.sqlite3'))
        self.db.initialize(); seed_demo(self.db); seed_test_candidates(self.db)
        self.store, self.model = CountingStore(), FakeModel()
        analysis = AnalysisService(self.db, self.store, self.model)
        task = analysis.create('demo-video-001', 'teacher-id', 'playback-test', 'inverse-matrix-test-v1')
        analysis.process_one()
        self.result_id = analysis.task(task['taskId'])['resultId']
        self.publication = PublicationService(self.db)
        self.publication.publish(self.result_id, 'teacher-id', 1)
        self.segment_id = self.publication.read_published(self.result_id)['segments'][0]['segment_id']
        self.service = PlaybackService(self.db, self.publication, self.store)
        self.store.signs = 0

    def test_video_and_segment_return_formal_metadata_and_millisecond_times(self):
        video = self.service.get(video_id='demo-video-001')
        segment = self.service.get(segment_id=self.segment_id)
        self.assertEqual(video['videoId'], segment['videoId'])
        self.assertIsNone(video['segmentId'])
        self.assertEqual(video['startMs'], 0)
        self.assertEqual(video['durationMs'], video['videoDurationMs'])
        published = self.publication.read_published(self.result_id)['segments']
        self.assertEqual(len(video['segments']), len(published))
        self.assertEqual([s['segmentId'] for s in video['segments']], [s['segment_id'] for s in published])
        self.assertEqual(segment['segments'], video['segments'])
        first = video['segments'][0]
        self.assertEqual(first['videoId'], video['videoId'])
        for key in ('segmentId', 'title', 'startMs', 'endMs', 'durationMs', 'summary',
                    'knowledgePoints', 'teachingRoles', 'presentationModes'):
            self.assertEqual(first[key], segment[key])
        self.assertEqual(segment['segmentId'], self.segment_id)
        self.assertEqual(segment['startMs'], 0); self.assertEqual(segment['endMs'], 60000)
        self.assertEqual(segment['durationMs'], 60000)
        self.assertEqual(segment['knowledgePoints'], ['逆矩阵的定义'])
        self.assertIn('expiresAt', segment)
        self.assertEqual(self.store.signs, 2)
        self.assertEqual(self.model.calls, 1)

    def test_unpublished_and_unknown_ids_never_get_signed(self):
        for arguments in ({'video_id': 'missing'}, {'segment_id': 'missing'}):
            with self.subTest(arguments=arguments), self.assertRaises(UploadError) as error:
                self.service.get(**arguments)
            self.assertEqual(error.exception.status, 404)
        with self.db.transaction() as c:
            c.execute('''INSERT INTO videos (video_id,title,course_id,oss_bucket,oss_object_key,
                file_sha256,size_bytes,duration_ms,media_info_json,uploaded_by,created_at,updated_at)
                SELECT 'draft-video',title,course_id,oss_bucket,'videos/draft.mp4',
                file_sha256,size_bytes,duration_ms,media_info_json,uploaded_by,created_at,updated_at FROM videos LIMIT 1''')
        with self.assertRaises(UploadError): self.service.get(video_id='draft-video')
        self.assertEqual(self.store.signs, 0)

    def test_publishing_is_not_visible(self):
        with self.db.transaction() as c:
            c.execute('''INSERT INTO videos (video_id,title,course_id,oss_bucket,oss_object_key,
                file_sha256,size_bytes,duration_ms,media_info_json,uploaded_by,created_at,updated_at)
                SELECT 'publishing-video',title,course_id,oss_bucket,'videos/publishing.mp4',
                file_sha256,size_bytes,duration_ms,media_info_json,uploaded_by,created_at,updated_at FROM videos LIMIT 1''')
        self.model.replies = [reply()]
        analysis = AnalysisService(self.db, self.store, self.model)
        task = analysis.create('publishing-video', 'teacher-id', 'interrupted-publish', 'inverse-matrix-test-v1')
        analysis.process_one(); result_id = analysis.task(task['taskId'])['resultId']
        with patch.object(self.publication, 'register', side_effect=RuntimeError('registration unavailable')):
            with self.assertRaises(UploadError): self.publication.publish(result_id, 'teacher-id', 1)
        journal, _ = self.publication.paths(result_id)
        pending_id = json.loads(journal.read_text(encoding='utf-8'))['payload']['segments'][0]['segment_id']
        self.store.signs = 0
        for arguments in ({'video_id': 'publishing-video'}, {'segment_id': pending_id}):
            with self.assertRaises(UploadError): self.service.get(**arguments)
        self.assertEqual(self.store.signs, 0)

    def test_corrupt_formal_file_never_gets_signed(self):
        _, path = self.publication.paths(self.result_id); path.write_text('{}', encoding='utf-8')
        with self.assertRaises(UploadError) as error: self.service.get(segment_id=self.segment_id)
        self.assertEqual(error.exception.code, 'PUBLICATION_UNAVAILABLE')
        self.assertEqual(self.store.signs, 0)

    def test_sign_failure_has_safe_error(self):
        self.store.sign_failure = True
        with self.assertRaises(UploadError) as error: self.service.get(video_id='demo-video-001')
        self.assertEqual(error.exception.status, 503)
        self.assertEqual(error.exception.code, 'URL_UNAVAILABLE')

    def app(self):
        return create_app(self.db.settings, resource_store=self.store, analysis_client=self.model, start_worker=False)

    def login(self, client, role):
        result = client.post('/api/auth/login', json={
            'username': role, 'password': role.capitalize() + '123!', 'role': role})
        self.assertEqual(result.status_code, 200, result.text)

    def test_api_student_can_play_but_cannot_access_teacher_operations(self):
        with TestClient(self.app()) as client:
            self.login(client, 'student')
            for path in (f'/api/segments/{self.segment_id}/playback', '/api/videos/demo-video-001/playback'):
                result = client.get(path)
                self.assertEqual(result.status_code, 200, result.text)
                self.assertEqual(result.headers['cache-control'], 'no-store')
                self.assertTrue(result.json()['ok'])
            for path in ('/api/resources/videos', '/api/resources/analysis-config', '/api/resources/videos/demo-video-001/playback'):
                self.assertEqual(client.get(path).status_code, 403)
            self.assertEqual(client.post(f'/api/resources/analysis-results/{self.result_id}/publish', json={'revision': 1, 'confirmed': True}).status_code, 403)

    def test_api_requires_valid_session_and_accepted_role(self):
        with TestClient(self.app()) as client:
            self.assertEqual(client.get('/api/videos/demo-video-001/playback').status_code, 401)
            self.login(client, 'admin')
            self.assertEqual(client.get('/api/videos/demo-video-001/playback').status_code, 403)
            self.login(client, 'teacher')
            self.assertEqual(client.get('/api/videos/demo-video-001/playback').status_code, 200)
            client.post('/api/auth/logout')
            self.assertEqual(client.get('/api/videos/demo-video-001/playback').status_code, 401)
        self.assertEqual(self.store.signs, 1)

    def test_student_resource_catalog_filters_verified_segments_without_signing(self):
        with TestClient(self.app()) as client:
            catalog = '/api/student/resources'
            self.assertEqual(client.get(catalog).status_code, 401)
            self.login(client, 'student')
            published = self.publication.read_published(self.result_id)['segments']
            found = client.get(catalog, params={'pageSize': 1}).json()
            self.assertEqual(found['total'], len(published))
            self.assertEqual(found['items'][0]['segmentId'], self.segment_id)
            self.assertNotIn('playUrl', found['items'][0])
            self.assertEqual(client.get(catalog, params={'keyword': 'no such resource'}).json()['items'], [])
            point = published[0]['knowledge_points'][0]
            filtered = client.get(catalog, params={'point': point, 'maxMinutes': 1}).json()['items']
            self.assertTrue(filtered)
            self.assertTrue(all(point in item['knowledgePoints'] and item['durationMs'] <= 60000 for item in filtered))
            self.assertEqual(client.get(catalog, params={'mode': 'recommended'}).json()['items'], [])
            _, path = self.publication.paths(self.result_id)
            path.write_text('{}', encoding='utf-8')
            corrupt = client.get(catalog).json()
            self.assertEqual((corrupt['total'], corrupt['unavailableCount']), (0, 1))
            self.login(client, 'teacher')
            self.assertEqual(client.get(catalog).status_code, 403)
        self.assertEqual(self.store.signs, 0)

    def test_video_note_idempotency_bounds_and_ownership(self):
        path = '/api/student/videos/demo-video-001/notes'
        note = {'noteId': 'note-retry', 'positionMs': 1250, 'content': '复查这一步的推导'}
        with TestClient(self.app()) as client:
            self.login(client, 'student')
            first = client.post(path, json=note)
            self.assertEqual(first.status_code, 201, first.text)
            self.assertEqual(client.post(path, json=note).json(), first.json())
            self.assertEqual(client.get(path).json()['items'], [first.json()])
            self.assertEqual(client.post(path, json={**note, 'content': 'changed'}).status_code, 409)
            self.assertEqual(client.post(path, json={**note, 'noteId': 'outside',
                                                     'positionMs': 999999999}).status_code, 422)
            self.assertEqual(client.post(path, json={**note, 'noteId': 'blank', 'content': ' '}).status_code, 422)
            self.assertEqual(client.post('/api/student/videos/unavailable/notes', json=note).status_code, 409)
            self.assertEqual(client.post('/api/student/videos/unavailable/notes',
                                         json={**note, 'noteId': 'new'}).status_code, 404)
            from backend.app.modules.student.video_notes import list_notes
            self.assertEqual(list_notes(self.db, 'other-student', 'demo-video-001')['items'], [])
            self.login(client, 'teacher')
            self.assertEqual(client.get(path).status_code, 403)
        self.assertEqual(self.store.signs, 0)

    def test_only_one_identifier_is_accepted_by_service(self):
        for arguments in ({}, {'video_id': 'demo-video-001', 'segment_id': self.segment_id}):
            with self.assertRaises(UploadError): self.service.get(**arguments)


if __name__ == '__main__': unittest.main()
