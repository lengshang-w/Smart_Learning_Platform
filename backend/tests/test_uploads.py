import io
import json
from pathlib import Path
import sqlite3
import tempfile
import unittest
from unittest.mock import patch

from fastapi.testclient import TestClient

from backend.app.core.config import Settings
from backend.app.core.database import Database
from backend.app.main import create_app
from backend.app.modules.resources.media import inspect_video
from backend.app.modules.resources.router import teacher_user
from backend.app.modules.resources.uploads import UploadService, UploadError
from backend.app.modules.resources.oss import OssStore


class FakeStore:
    bucket, prefix = 'test-bucket', 'videos/'

    def __init__(self):
        self.objects, self.puts, self.deletes = {}, 0, 0
        self.fail_after_put, self.sign_failure = False, False

    def put(self, path, key, upload_id, sha256):
        self.puts += 1
        self.objects[key] = (Path(path).stat().st_size, upload_id, sha256)
        if self.fail_after_put:
            raise TimeoutError('unknown upload result')

    def matches(self, data):
        return self.objects.get(data['oss_object_key']) == (data['size_bytes'], data['upload_id'], data['file_sha256'])

    def sign(self, bucket, key):
        if self.sign_failure:
            raise RuntimeError('cannot sign')
        return {'playUrl': f'https://example.invalid/{key}', 'expiresAt': '2030-01-01T00:00:00Z'}

    def delete(self, data):
        self.deletes += 1
        del self.objects[data['oss_object_key']]


def valid_media(path):
    return {'duration_ms': 310010, 'media_info': {'width': 916, 'height': 480, 'audio_tracks': 1}}


class UploadTests(unittest.TestCase):
    def setUp(self):
        self.temp = tempfile.TemporaryDirectory()
        self.addCleanup(self.temp.cleanup)
        root = Path(self.temp.name)
        self.db = Database(Settings(root, root / 'platform.sqlite3'))
        self.db.initialize()
        self.store = FakeStore()
        self.service = UploadService(self.db, self.store, valid_media)

    def upload(self):
        return self.service.upload(io.BytesIO(b'test video bytes'), 'video.mp4', '原始标题', 'teacher-id')

    def test_upload_records_metadata_and_duplicate_only_prompts(self):
        result = self.upload()
        self.assertEqual(result['durationMs'], 310010)
        with self.db.connection() as connection:
            row = connection.execute('SELECT * FROM videos').fetchone()
            self.assertEqual(row['uploaded_by'], 'teacher-id')
            self.assertIsNone(row['course_id'])
            self.assertEqual(connection.execute('SELECT count(*) FROM video_analysis_tasks').fetchone()[0], 0)
        with self.assertRaises(UploadError) as caught:
            self.upload()
        self.assertEqual(caught.exception.code, 'DUPLICATE_FILE')
        self.assertEqual(self.store.puts, 1)

    def test_registration_retries_without_reupload(self):
        original = self.service.register_once
        attempts = []
        def unstable(data):
            attempts.append(1)
            if len(attempts) < 3:
                raise sqlite3.OperationalError('locked')
            original(data)
        with patch.object(self.service, 'register_once', side_effect=unstable):
            result = self.upload()
        self.assertEqual(len(attempts), 3)
        self.assertEqual(self.store.puts, 1)
        self.assertEqual(result['state'], 'registered')

    def pending_upload(self):
        with patch.object(self.service, 'register_once', side_effect=sqlite3.OperationalError('unavailable')):
            with self.assertRaises(UploadError) as caught:
                self.upload()
        self.assertEqual(caught.exception.code, 'PENDING_REGISTRATION')
        return caught.exception.extra['uploadId']

    def test_pending_registration_survives_restart_and_is_idempotent(self):
        upload_id = self.pending_upload()
        restarted = UploadService(self.db, self.store, valid_media)
        result = restarted.recover(upload_id)
        self.assertEqual(result['uploadId'], upload_id)
        self.assertEqual(restarted.recover(upload_id)['videoId'], result['videoId'])
        self.assertEqual(self.store.puts, 1)
        with self.db.connection() as connection:
            self.assertEqual(connection.execute('SELECT count(*) FROM videos').fetchone()[0], 1)
        with self.assertRaises(UploadError):
            restarted.abandon(upload_id)
        self.assertEqual(self.store.deletes, 0)

    def test_second_upload_prompts_when_pending_exists(self):
        upload_id = self.pending_upload()
        with self.assertRaises(UploadError) as caught:
            self.upload()
        self.assertEqual(caught.exception.code, 'PENDING_UPLOAD_EXISTS')
        self.assertEqual(caught.exception.extra['uploadId'], upload_id)
        self.assertEqual(self.store.puts, 1)

    def test_upload_timeout_can_recover_by_head_without_reput(self):
        self.store.fail_after_put = True
        with self.assertRaises(UploadError) as caught:
            self.upload()
        self.assertEqual(caught.exception.code, 'OSS_UPLOAD_UNCONFIRMED')
        result = self.service.recover(caught.exception.extra['uploadId'])
        self.assertEqual(result['state'], 'registered')
        self.assertEqual(self.store.puts, 1)

    def test_abandon_never_deletes_when_db_cannot_confirm(self):
        upload_id = self.pending_upload()
        with patch.object(self.db, 'connection', side_effect=sqlite3.OperationalError('unavailable')):
            with self.assertRaises(sqlite3.Error):
                self.service.abandon(upload_id)
        self.assertEqual(self.store.deletes, 0)
        self.assertEqual(self.service.abandon(upload_id)['state'], 'abandoned')
        self.assertEqual(self.store.deletes, 1)
        self.service.abandon(upload_id)
        self.assertEqual(self.store.deletes, 1)

    def test_abandon_does_not_delete_object_with_different_ownership(self):
        upload_id = self.pending_upload()
        item = self.service.read(upload_id)
        self.store.objects[item['oss_object_key']] = (1, 'someone-else', 'different')
        self.service.abandon(upload_id)
        self.assertEqual(self.store.deletes, 0)

    def test_invalid_media_empty_and_size_limit_do_not_reach_oss(self):
        with self.assertRaises(UploadError):
            self.service.upload(io.BytesIO(), 'video.mp4', '', 'teacher')
        self.service.max_bytes = 2
        with self.assertRaises(UploadError) as caught:
            self.upload()
        self.assertEqual(caught.exception.status, 413)
        self.service.max_bytes = 1000
        self.service.inspector = lambda path: (_ for _ in ()).throw(ValueError('invalid media'))
        with self.assertRaises(UploadError):
            self.upload()
        self.assertEqual(self.store.puts, 0)
        self.assertEqual(self.service.journals(), [])

    def test_sign_failure_keeps_registered_video(self):
        self.store.sign_failure = True
        result = self.upload()
        self.assertIn('urlError', result)
        self.assertEqual(self.service.read(result['uploadId'])['state'], 'registered')

    def test_media_probe_rejects_non_video(self):
        file = self.db.settings.repository_root / 'not-video.mp4'
        file.write_bytes(b'not a real mp4')
        with self.assertRaises(ValueError):
            inspect_video(file)

    def test_oss_presigning_is_offline_and_does_not_expose_credentials_as_fields(self):
        with patch.dict('os.environ', {'OSS_ACCESS_KEY_ID': 'test-id', 'OSS_ACCESS_KEY_SECRET': 'test-secret'}):
            signed = OssStore().sign('2026zygc', 'videos/example.mp4')
        self.assertTrue(signed['playUrl'].startswith('https://2026zygc.oss-cn-beijing.aliyuncs.com/'))
        self.assertNotIn('test-secret', signed['playUrl'])
        self.assertIn('expiresAt', signed)

    def test_api_uses_session_identity_and_excludes_business_payload_from_anonymous_users(self):
        app = create_app(self.db.settings, resource_store=self.store)
        with TestClient(app) as client:
            self.assertEqual(client.get('/api/resources/videos').status_code, 401)
            app.dependency_overrides[teacher_user] = lambda: {'id': 'verified-teacher', 'role': 'teacher'}
            app.state.upload_service.inspector = valid_media
            files = {'file': ('video.mp4', b'test bytes', 'video/mp4')}
            data = {'title': '测试视频', 'categoryId': 'linear-algebra-test'}
            self.assertEqual(client.post('/api/resources/uploads', files=files).status_code, 422)
            response = client.post('/api/resources/uploads', files=files, data=data)
            self.assertEqual(response.status_code, 201, response.text)
            self.assertEqual(client.get('/api/resources/videos?page=1&pageSize=10').json()['total'], 1)
            self.assertEqual(client.get('/api/resources/videos?page=0').status_code, 400)
            self.assertEqual(client.post('/api/resources/uploads', files=files, data=data).status_code, 409)
            with self.db.connection() as connection:
                self.assertEqual(connection.execute('SELECT uploaded_by FROM videos').fetchone()[0], 'verified-teacher')

    def test_category_journal_recovery_and_cross_category_duplicate(self):
        app = create_app(self.db.settings, resource_store=self.store, start_worker=False)
        with TestClient(app) as client:
            actor = {'id': 'uploader', 'role': 'teacher'}
            app.dependency_overrides[teacher_user] = lambda: actor
            app.state.upload_service.inspector = valid_media
            with self.db.transaction() as c:
                c.execute("""INSERT INTO course_categories
                    (category_id,name,knowledge_set_name,owner_teacher_id,created_at)
                    VALUES ('other','概率论','概率论','demo-teacher','now')""")
            files = {'file': ('video.mp4', b'category sample', 'video/mp4')}
            with patch.object(app.state.upload_service, 'register_once', side_effect=sqlite3.OperationalError('unavailable')):
                pending = client.post('/api/resources/uploads', files=files, data={'categoryId': 'other'})
            self.assertEqual(pending.status_code, 503)
            upload_id = pending.json()['uploadId']
            recover = f'/api/resources/uploads/{upload_id}/recover'
            self.assertEqual(client.get('/api/resources/uploads/pending?categoryId=linear-algebra-test').json()['items'], [])
            self.assertEqual(client.post(recover + '?categoryId=linear-algebra-test').status_code, 404)
            actor['id'] = 'unrelated-teacher'
            self.assertEqual(client.post(recover + '?categoryId=other').status_code, 403)
            actor['id'] = 'demo-teacher'
            registered = client.post(recover + '?categoryId=other')
            self.assertEqual(registered.status_code, 200, registered.text)
            self.assertEqual(registered.json()['categoryId'], 'other')
            self.assertEqual(client.get('/api/resources/videos?categoryId=other').json()['total'], 1)
            self.assertEqual(client.get('/api/resources/videos?categoryId=linear-algebra-test').json()['total'], 0)
            duplicate = client.post('/api/resources/uploads', files=files, data={'categoryId': 'linear-algebra-test'})
            self.assertEqual(duplicate.status_code, 409)
            self.assertEqual(duplicate.json()['categoryName'], '概率论')
            self.assertEqual(self.store.puts, 1)


if __name__ == '__main__':
    unittest.main()
