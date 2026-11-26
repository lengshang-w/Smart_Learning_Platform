import json
import unittest

import test_analysis as fixtures
from fastapi.testclient import TestClient
from backend.app.main import create_app
from backend.app.modules.resources.router import teacher_user
from backend.app.modules.resources.analysis_schema import ADDITIONAL_REQUIREMENTS_BOUNDARY, AnalysisFailure, validate_answer
from backend.app.modules.resources.uploads import UploadError


class ReanalysisConfigurationTests(unittest.TestCase):
    setUp = fixtures.AnalysisTests.setUp
    create = fixtures.AnalysisTests.create
    def snapshot(self, task_id):
        with self.db.connection() as c:
            return json.loads(c.execute('SELECT input_snapshot_json FROM video_analysis_tasks WHERE task_id=?', (task_id,)).fetchone()[0])

    def category(self):
        with self.db.connection() as c:
            category = c.execute('SELECT category_id FROM videos WHERE video_id=?', ('demo-video-001',)).fetchone()[0]
            revision = c.execute('SELECT knowledge_revision FROM course_categories WHERE category_id=?', (category,)).fetchone()[0]
            points = [dict(row) for row in c.execute('SELECT point_id,name FROM knowledge_points WHERE category_id=? ORDER BY sort_order,point_id', (category,))]
        return category, revision, points

    def test_subset_freezes_names_ids_prompt_and_retry(self):
        category, revision, points = self.category()
        task_id = self.create(pool='category:' + category, selected_point_ids=[points[0]['point_id']],
                              knowledge_revision=revision, additional_requirements='重点说明成立条件。')
        snapshot = self.snapshot(task_id)
        self.assertEqual(snapshot['knowledge_points'], [points[0]['name']])
        self.assertEqual(snapshot['knowledge_candidates'], [{'candidate_id': points[0]['point_id'], 'name': points[0]['name']}])
        self.assertEqual(snapshot['candidate_knowledge_revision'], revision)
        self.assertIn(ADDITIONAL_REQUIREMENTS_BOUNDARY, snapshot['prompt'])
        self.assertTrue(snapshot['prompt'].endswith('"重点说明成立条件。"'))
        with self.db.transaction() as c:
            c.execute('UPDATE course_categories SET knowledge_revision=knowledge_revision+1 WHERE category_id=?', (category,))
            c.execute("UPDATE video_analysis_tasks SET status='failed' WHERE task_id=?", (task_id,))
        self.service.retry(task_id)
        self.assertEqual(self.snapshot(task_id), snapshot)
        self.assertTrue(self.service.create('demo-video-001', 'teacher-id', 'request-1', 'category:' + category,
            selected_point_ids=[points[0]['point_id']], knowledge_revision=revision, additional_requirements='重点说明成立条件。')['reused'])

    def test_rejects_stale_revision_empty_duplicate_and_outside_subset(self):
        category, revision, points = self.category()
        for config, code in [
            ({'knowledge_revision': revision + 1}, 'KNOWLEDGE_REVISION_CHANGED'),
            ({'selected_point_ids': []}, 'INVALID_POINT_SELECTION'),
            ({'selected_point_ids': [points[0]['point_id']] * 2}, 'INVALID_POINT_SELECTION'),
            ({'selected_point_ids': ['outside'], 'knowledge_revision': revision}, 'INVALID_POINT_SELECTION'),
            ({'selected_point_ids': [points[0]['point_id']]}, 'KNOWLEDGE_REVISION_REQUIRED'),
            ({'additional_requirements': 'x' * 2001}, 'INVALID_REQUIREMENTS'),
        ]:
            with self.subTest(config=config), self.assertRaises(UploadError) as caught:
                self.create(pool='category:' + category, **config)
            self.assertEqual(caught.exception.code, code)

    def test_changed_config_needs_new_key_and_new_task_reads_latest_revision(self):
        category, revision, points = self.category()
        first = self.create(pool='category:' + category, knowledge_revision=revision)
        with self.assertRaises(UploadError) as caught:
            self.create(pool='category:' + category, knowledge_revision=revision, additional_requirements='另一个要求')
        self.assertEqual(caught.exception.code, 'REQUEST_KEY_CONFLICT')
        with self.db.transaction() as c:
            c.execute("UPDATE video_analysis_tasks SET status='failed' WHERE task_id=?", (first,))
            c.execute('UPDATE course_categories SET knowledge_revision=knowledge_revision+1 WHERE category_id=?', (category,))
        second = self.create(key='new', pool='category:' + category, knowledge_revision=revision + 1,
                             selected_point_ids=[points[0]['point_id']], additional_requirements='概括成立条件')
        self.assertEqual(self.snapshot(second)['candidate_knowledge_revision'], revision + 1)
        with self.db.connection() as c:
            task = c.execute('SELECT trigger_type,previous_task_id FROM video_analysis_tasks WHERE task_id=?', (second,)).fetchone()
        self.assertEqual(tuple(task), ('reanalyze', first))

    def test_legacy_request_key_cannot_be_reused_with_new_requirements(self):
        task = self.create()
        snapshot = self.snapshot(task)
        del snapshot['request_fingerprint']
        with self.db.transaction() as c:
            c.execute('UPDATE video_analysis_tasks SET input_snapshot_json=? WHERE task_id=?', (json.dumps(snapshot), task))
        self.assertEqual(self.create(), task)
        with self.assertRaises(UploadError) as caught:
            self.create(additional_requirements='更换要求')
        self.assertEqual(caught.exception.code, 'REQUEST_KEY_CONFLICT')

    def test_unselected_points_rejected_but_empty_tags_keep_segment(self):
        task = self.create(selected_point_ids=['inverse-matrix-test-v1:8'], knowledge_revision=1)
        snapshot = self.snapshot(task)
        answer = json.loads(fixtures.reply()['answer_text'])
        with self.assertRaises(AnalysisFailure):
            validate_answer(json.dumps(answer), 'demo-video-001', 60000, snapshot)
        answer['segments'][0]['knowledge_points'] = []
        self.client.replies = [{**fixtures.reply(), 'answer_text': json.dumps(answer)}]
        self.service.process_one()
        self.assertEqual(self.service.task(task)['status'], 'succeeded')
        result = self.service.result(self.service.task(task)['resultId'])
        self.assertEqual(result['content']['segments'][0]['knowledge_points'], [])

    def test_api_freezes_configuration_and_rejects_stale_or_invalid_input(self):
        category, revision, points = self.category()
        app = create_app(self.db.settings, resource_store=self.service.store, analysis_client=self.client, start_worker=False)
        app.dependency_overrides[teacher_user] = lambda: {'id': 'demo-teacher', 'role': 'teacher'}
        path = '/api/resources/videos/demo-video-001/analysis-tasks'
        body = {'requestKey': 'api-new-config', 'categoryId': category, 'knowledgeRevision': revision,
                'selectedPointIds': [points[0]['point_id']], 'additionalRequirements': '重点说明条件'}
        with TestClient(app) as client:
            for patch, status in [({'knowledgeRevision': revision + 1}, 409),
                                  ({'selectedPointIds': []}, 422), ({'selectedPointIds': ['outside']}, 400),
                                  ({'additionalRequirements': 'x' * 2001}, 422)]:
                response = client.post(path, json={**body, **patch})
                self.assertEqual(response.status_code, status, response.text)
            response = client.post(path, json=body)
            self.assertEqual(response.status_code, 202, response.text)
            snapshot = self.snapshot(response.json()['taskId'])
            self.assertEqual(snapshot['additional_requirements'], body['additionalRequirements'])
            self.assertEqual(snapshot['knowledge_points'], [points[0]['name']])
            self.assertTrue(client.post(path, json=body).json()['reused'])

if __name__ == '__main__':
    unittest.main()
