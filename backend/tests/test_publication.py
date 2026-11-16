import json
from pathlib import Path
import sqlite3
import tempfile
import unittest
from unittest.mock import patch

from fastapi.testclient import TestClient

from backend.app.core.config import Settings
from backend.app.core.database import Database
from backend.app.db import seed_demo
from backend.app.main import create_app
from backend.app.modules.resources.analysis import AnalysisService, seed_test_candidates
from backend.app.modules.resources.publication import PublicationService
from backend.app.modules.resources.router import teacher_user
from backend.app.modules.resources.uploads import UploadError, UploadService
from test_analysis import FakeModel, reply
from test_uploads import FakeStore


class PublicationTests(unittest.TestCase):
    def setUp(self):
        temporary = tempfile.TemporaryDirectory(); self.addCleanup(temporary.cleanup)
        root = Path(temporary.name)
        self.db = Database(Settings(root, root / 'platform.sqlite3'))
        self.db.initialize(); seed_demo(self.db); seed_test_candidates(self.db)
        self.model = FakeModel()
        self.analysis = AnalysisService(self.db, FakeStore(), self.model)
        task = self.analysis.create('demo-video-001', 'teacher-id', 'publish-test', 'inverse-matrix-test-v1')
        self.analysis.process_one()
        self.result_id = self.analysis.task(task['taskId'])['resultId']
        self.publisher = PublicationService(self.db)

    def status(self):
        return self.analysis.result(self.result_id)['reviewStatus']

    def test_publish_uses_existing_candidates_and_is_idempotent_and_frozen(self):
        first = self.publisher.publish(self.result_id, 'reviewer-1', 1)
        payload = self.publisher.read_published(self.result_id)
        self.assertEqual(payload['segments'][0]['knowledge_points'], ['逆矩阵的定义'])
        self.assertEqual(payload['segments'][0]['duration_ms'], 60000)
        self.assertNotIn('draft_segment_id', payload['segments'][0])
        self.assertNotIn('playUrl', json.dumps(payload))
        second = self.publisher.publish(self.result_id, 'reviewer-2', 1)
        self.assertEqual(first, second)
        self.assertEqual(first['publishedBy'], 'reviewer-1')
        self.assertEqual(payload, self.publisher.read_published(self.result_id))
        with self.db.connection() as c:
            row = c.execute('SELECT * FROM video_understandings WHERE result_id=?', (self.result_id,)).fetchone()
            self.assertEqual(row['published_revision'], row['revision'])
            snapshot = json.loads(c.execute('SELECT input_snapshot_json FROM video_analysis_tasks').fetchone()[0])
            self.assertEqual(len(snapshot['knowledge_points']), 18)
        with self.assertRaises(sqlite3.IntegrityError), self.db.transaction() as c:
            c.execute("UPDATE video_understandings SET content_json='{}' WHERE result_id=?", (self.result_id,))
        with self.assertRaises(UploadError):
            self.analysis.create('demo-video-001', 'teacher-id', 'again', confirm_reanalysis=True)
        self.assertEqual(self.model.calls, 1)
        self.assertEqual(UploadService(self.db, FakeStore()).journals(), [])

    def test_file_failure_stays_invisible_and_recovers_with_same_ids(self):
        original = self.publisher.atomic_write
        def fail_output(path, data):
            if path.parent.name == 'published': raise OSError('disk failure')
            original(path, data)
        with patch.object(self.publisher, 'atomic_write', side_effect=fail_output):
            with self.assertRaises(UploadError): self.publisher.publish(self.result_id, 'reviewer-1', 1)
        self.assertEqual(self.status(), 'publishing')
        with self.assertRaises(UploadError): self.publisher.read_published(self.result_id)
        journal, path = self.publisher.paths(self.result_id)
        expected = json.loads(journal.read_text(encoding='utf-8'))['payload']
        recovered = PublicationService(self.db)
        recovered.publish(self.result_id, 'reviewer-2', 1)
        actual = recovered.read_published(self.result_id)
        self.assertEqual([s['segment_id'] for s in actual['segments']], [s['segment_id'] for s in expected['segments']])
        self.assertEqual(actual['published_by'], expected['published_by'])
        self.assertEqual(self.model.calls, 1)

    def test_database_registration_failure_leaves_unindexed_file_and_recovers(self):
        with patch.object(self.publisher, 'register', side_effect=sqlite3.OperationalError('unavailable')):
            with self.assertRaises(UploadError): self.publisher.publish(self.result_id, 'reviewer-1', 1)
        _, path = self.publisher.paths(self.result_id)
        original = path.read_bytes()
        self.assertEqual(self.status(), 'publishing')
        with self.assertRaises(UploadError): self.publisher.read_published(self.result_id)
        self.publisher.publish(self.result_id, 'reviewer-1', 1)
        self.assertEqual(json.loads(path.read_bytes())['segments'][0]['segment_id'], json.loads(original)['segments'][0]['segment_id'])
        self.assertEqual(self.status(), 'published')

    def test_pre_upgrade_pending_publication_recovers_without_rewriting_its_contract(self):
        original=self.publisher.atomic_write
        def fail_output(path,data):
            if path.parent.name=='published':raise OSError('interrupted')
            original(path,data)
        with patch.object(self.publisher,'atomic_write',side_effect=fail_output):
            with self.assertRaises(UploadError):self.publisher.publish(self.result_id,'reviewer',1)
        journal,_=self.publisher.paths(self.result_id)
        data=json.loads(journal.read_text(encoding='utf-8'))
        for field in ('category_id','video_knowledge_points','video_knowledge_point_ids','knowledge_point_source','understanding_revision'):
            data['payload'].pop(field)
        for segment in data['payload']['segments']:segment.pop('knowledge_point_ids')
        journal.write_text(json.dumps(data),encoding='utf-8')
        self.publisher.publish(self.result_id,'reviewer',1)
        published=self.publisher.read_published(self.result_id)
        self.assertNotIn('video_knowledge_point_ids',published)
        self.assertEqual(published['segments'][0]['segment_id'],data['payload']['segments'][0]['segment_id'])

    def test_content_version_is_one_even_when_draft_revision_is_two(self):
        content = self.analysis.result(self.result_id)['content']
        content['segments'][0]['summary'] += ' 经教师核对。'
        with self.db.transaction() as c:
            c.execute('UPDATE video_understandings SET content_json=?,revision=2 WHERE result_id=?', (json.dumps(content), self.result_id))
        self.publisher.publish(self.result_id, 'reviewer-1', 2)
        content = self.publisher.read_published(self.result_id)
        self.assertEqual(content['content_version'], 1)
        self.assertEqual(content['segments'][0]['content_version'], 1)
        with self.db.connection() as c:
            self.assertEqual(c.execute('SELECT published_revision FROM video_understandings WHERE result_id=?', (self.result_id,)).fetchone()[0], 2)

    def test_registration_time_matches_file_and_database_after_timestamp_write_failure(self):
        original = self.publisher.atomic_write
        writes = 0
        def fail_final_file(path, data):
            nonlocal writes
            if path.parent.name == 'published':
                writes += 1
                if writes == 2: raise OSError('crash after journal updated')
            original(path, data)
        with patch.object(self.publisher, 'atomic_write', side_effect=fail_final_file):
            with self.assertRaises(UploadError): self.publisher.publish(self.result_id, 'reviewer-1', 1)
        self.assertEqual(self.status(), 'publishing')
        final_time = '2026-10-31T15:00:00.000Z'
        with patch('backend.app.modules.resources.publication.utc_now', return_value=final_time):
            receipt = self.publisher.publish(self.result_id, 'reviewer-2', 1)
        payload = self.publisher.read_published(self.result_id)
        self.assertEqual(receipt['publishedAt'], final_time)
        self.assertEqual(payload['published_at'], final_time)
        self.assertTrue(all(segment['published_at'] == final_time for segment in payload['segments']))
        self.assertEqual(receipt['publishedBy'], 'reviewer-1')

    def test_journal_write_failure_keeps_draft(self):
        with patch.object(self.publisher, 'atomic_write', side_effect=OSError('disk full')):
            with self.assertRaises(UploadError) as error: self.publisher.publish(self.result_id, 'reviewer-1', 1)
        self.assertEqual(error.exception.code, 'PUBLICATION_STORAGE_ERROR')
        self.assertEqual(self.status(), 'draft')

    def test_recovery_rejects_journal_that_differs_from_approved_draft(self):
        with patch.object(self.publisher, 'register', side_effect=sqlite3.OperationalError('unavailable')):
            with self.assertRaises(UploadError): self.publisher.publish(self.result_id, 'reviewer-1', 1)
        journal, _ = self.publisher.paths(self.result_id)
        data = json.loads(journal.read_text(encoding='utf-8'))
        data['payload']['segments'][0]['summary'] = '与审核草稿不一致的内容'
        journal.write_text(json.dumps(data), encoding='utf-8')
        with self.assertRaises(UploadError): self.publisher.publish(self.result_id, 'reviewer-1', 1)
        self.assertEqual(self.status(), 'publishing')
        with self.assertRaises(UploadError): self.publisher.read_published(self.result_id)

    def test_invalid_draft_and_stale_revision_never_publish(self):
        with self.assertRaises(UploadError) as error: self.publisher.publish(self.result_id, 'reviewer-1', 99)
        self.assertEqual(error.exception.code, 'REVISION_CONFLICT')
        content = self.analysis.result(self.result_id)['content']
        content['segments'][0]['knowledge_points'] = ['候选池外知识点']
        with self.db.transaction() as c:
            c.execute('UPDATE video_understandings SET content_json=?,revision=revision+1 WHERE result_id=?', (json.dumps(content), self.result_id))
        with self.assertRaises(UploadError) as error: self.publisher.publish(self.result_id, 'reviewer-1', 2)
        self.assertEqual(error.exception.code, 'INVALID_DRAFT')
        self.assertEqual(self.status(), 'draft')
        self.assertEqual(list((self.db.settings.resources_path / 'published').glob('*.json')), [])

    def test_legacy_queued_replacement_stops_before_calling_model(self):
        with self.db.transaction() as connection:
            connection.execute("""INSERT INTO video_analysis_tasks
                (task_id,video_id,request_key,requested_by,trigger_type,input_snapshot_json,created_at)
                SELECT 'legacy-queued',video_id,'legacy-queued',requested_by,'reanalyze',
                       input_snapshot_json,created_at FROM video_analysis_tasks LIMIT 1""")
        with self.assertRaises(UploadError) as error: self.publisher.publish(self.result_id, 'reviewer-1', 1)
        self.assertEqual(error.exception.code, 'TASK_ACTIVE')
        calls = self.model.calls
        self.assertTrue(self.analysis.process_one())
        self.assertEqual(self.model.calls, calls)
        task = self.analysis.task('legacy-queued')
        self.assertEqual(task['status'], 'interrupted')
        self.assertIsNone(task['resultId'])
        self.publisher.publish(self.result_id, 'reviewer-1', 1)

    def test_published_file_corruption_is_detected(self):
        self.publisher.publish(self.result_id, 'reviewer-1', 1)
        _, path = self.publisher.paths(self.result_id); path.write_text('{}', encoding='utf-8')
        with self.assertRaises(UploadError) as error: self.publisher.read_published(self.result_id)
        self.assertEqual(error.exception.code, 'PUBLICATION_UNAVAILABLE')

    def test_api_requires_confirmation_and_lists_only_published(self):
        app = create_app(self.db.settings, resource_store=FakeStore(), analysis_client=self.model, start_worker=False)
        with TestClient(app) as client:
            app.dependency_overrides[teacher_user] = lambda: {'id': 'demo-teacher', 'role': 'teacher'}
            url = f'/api/resources/analysis-results/{self.result_id}/publish'
            self.assertEqual(client.get('/api/resources/published-videos').json()['total'], 0)
            self.assertEqual(client.post(url, json={'revision': 1}).status_code, 409)
            self.assertEqual(client.post(url, json={'revision': True, 'confirmed': True}).status_code, 422)
            self.assertEqual(client.post(url, json={'revision': 1, 'confirmed': 'true'}).status_code, 422)
            self.assertEqual(client.post(url, json={'revision': 1, 'confirmed': True}).status_code, 200)
            listing = client.get('/api/resources/published-videos?page=1&pageSize=10').json()
            self.assertEqual(listing['total'], 1)
            self.assertEqual(listing['items'][0]['videoId'], 'demo-video-001')
            self.assertEqual(listing['items'][0]['reviewStatus'], 'published')
            self.assertEqual(listing['items'][0]['knowledgePoints'], ['逆矩阵的定义'])
            uploader = listing['items'][0]['uploadedBy']
            self.assertIn({'userId': uploader, 'name': listing['items'][0]['uploaderName']}, listing['uploaders'])
            self.assertEqual(listing['items'][0]['videoKnowledgePoints'], [])
            self.assertEqual(listing['knowledgePoints'], [])
            filters = {'videoId': 'video-001', 'keyword': listing['items'][0]['title'],
                       'uploadedBy': uploader}
            matching = client.get('/api/resources/published-videos', params=filters).json()
            self.assertEqual(matching['total'], 1)
            self.assertEqual(client.get('/api/resources/published-videos',
                                        params={**filters, 'knowledgePoint': '逆矩阵的定义'}).json()['total'], 0)
            for field in filters:
                with self.subTest(field=field):
                    no_match = client.get('/api/resources/published-videos',
                                          params={**filters, field: 'unmatched'}).json()
                    self.assertEqual(no_match['total'], 0)
                    self.assertEqual(no_match['uploaders'], listing['uploaders'])
                    self.assertEqual(no_match['knowledgePoints'], listing['knowledgePoints'])
            self.assertEqual(client.get('/api/resources/published-videos?keyword=unmatched').json()['total'], 0)
            content = client.get(f'/api/resources/publications/{self.result_id}').json()
            self.assertEqual(content['segments'][0]['knowledge_points'], ['逆矩阵的定义'])
            self.assertIn('segment_id', content['segments'][0])
            self.assertEqual(client.get('/api/resources/published-videos?page=0').status_code, 400)


if __name__ == '__main__': unittest.main()
