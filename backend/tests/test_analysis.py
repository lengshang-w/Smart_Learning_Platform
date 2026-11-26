import copy
import json
from pathlib import Path
import tempfile
import time
import unittest
from types import SimpleNamespace
from unittest.mock import patch

from fastapi.testclient import TestClient

from backend.app.core.config import Settings
from backend.app.core.database import Database
from backend.app.db import seed_demo
from backend.app.main import create_app
from backend.app.modules.resources.analysis import AnalysisService, seed_test_candidates
from backend.app.modules.resources.analysis_schema import AnalysisFailure, load_labels, time_ms, validate_answer
from backend.app.modules.resources.router import teacher_user
from backend.app.modules.resources.uploads import UploadError
from test_uploads import FakeStore


def reply(status='ok'):
    return {'answer_text': json.dumps({'status': status, 'warnings': [], 'video_knowledge_points': [], 'segments': [{
        'start_time': '00:00:00', 'end_time': '00:01:00', 'title': '逆矩阵定义',
        'summary': '解释逆矩阵的定义与条件。', 'knowledge_points': ['逆矩阵的定义'],
        'teaching_roles': ['概念解释'], 'presentation_modes': ['公式与符号演算'],
    }]}, ensure_ascii=False), 'complete': True, 'finish_reason': 'stop', 'chunks': [],
        'usage': {'total_tokens': 100}, 'provider_request_id': 'test-request'}


def two_segment_reply():
    raw = reply()
    answer = json.loads(raw['answer_text'])
    first = answer['segments'][0]
    first['end_time'] = '00:00:30'
    second = copy.deepcopy(first)
    second['start_time'] = '00:00:30'
    second['end_time'] = '00:01:00'
    second['title'] = '后半段'
    answer['segments'].append(second)
    raw['answer_text'] = json.dumps(answer, ensure_ascii=False)
    return raw


class FakeModel:
    def __init__(self, replies=None):
        self.replies, self.calls = list(replies or [reply()]), 0

    def configured(self):
        return True

    def analyze(self, url, prompt, snapshot):
        self.calls += 1
        result = self.replies.pop(0)
        if isinstance(result, Exception):
            raise result
        return result


class AnalysisTests(unittest.TestCase):
    def setUp(self):
        self.temp = tempfile.TemporaryDirectory()
        self.addCleanup(self.temp.cleanup)
        root = Path(self.temp.name)
        self.db = Database(Settings(root, root / 'db.sqlite3'))
        self.db.initialize(); seed_demo(self.db); seed_test_candidates(self.db)
        self.client = FakeModel()
        self.service = AnalysisService(self.db, FakeStore(), self.client)

    def create(self, key='request-1', pool='inverse-matrix-test-v1', **extra):
        return self.service.create('demo-video-001', 'teacher-id', key, pool, **extra)['taskId']

    def test_whole_video_points_persist_and_do_not_break_publication(self):
        raw=reply();answer=json.loads(raw['answer_text'])
        expected=['逆矩阵的定义','逆矩阵的运算性质','矩阵乘法的非交换性']
        answer['video_knowledge_points']=expected
        raw['answer_text']=json.dumps(answer,ensure_ascii=False)
        self.client.replies=[raw]
        task_id=self.create()
        self.service.process_one()
        task=self.service.task(task_id)
        self.assertEqual(task['status'],'succeeded')
        result=self.service.result(task['resultId'])
        self.assertEqual(result['content']['video_knowledge_points'],expected)
        from backend.app.modules.resources.publication import PublicationService
        publication=PublicationService(self.db)
        with TestClient(create_app(self.db.settings, resource_store=FakeStore(), analysis_client=self.client, start_worker=False)) as client:
            login=client.post('/api/auth/login', json={'username':'teacher','password':'Teacher123!','role':'teacher'})
            self.assertEqual(login.status_code,200)
            response=client.get('/api/resources/analysis-results/'+task['resultId'])
            self.assertEqual(response.status_code,200)
            self.assertEqual(response.json()['content']['videoKnowledgePoints'],expected)
            publication.publish(task['resultId'],'teacher-id',1)
            listing = client.get('/api/resources/published-videos',
                                 params={'knowledgePoint': '逆矩阵的运算性质'}).json()
            self.assertEqual(listing['total'], 1)
            self.assertEqual(listing['items'][0]['videoKnowledgePoints'], expected)
            self.assertCountEqual(listing['knowledgePoints'], expected)

        published=publication.read_published(task['resultId'])
        self.assertEqual(published['video_knowledge_points'],expected)
        self.assertEqual(published['video_knowledge_point_ids'],['inverse-matrix-test-v1:1','inverse-matrix-test-v1:8','inverse-matrix-test-v1:7'])
        self.assertEqual(published['segments'][0]['knowledge_point_ids'],['inverse-matrix-test-v1:1'])
        self.assertEqual(published['knowledge_point_source'],'test_fixture')

    def test_candidate_seed_is_idempotent_and_snapshot_does_not_follow_edits(self):
        seed_test_candidates(self.db)
        self.assertEqual(self.service.pools()[0]['total'], 18)
        task_id = self.create()
        with self.db.transaction() as c:
            c.execute("UPDATE resource_knowledge_candidates SET name='变更后的候选' WHERE sort_order=1")
            snap = json.loads(c.execute('SELECT input_snapshot_json FROM video_analysis_tasks WHERE task_id=?', (task_id,)).fetchone()[0])
            self.assertIn('逆矩阵的定义', snap['knowledge_points'])
            self.assertIn('逆矩阵的定义', snap['prompt'])

    def test_success_persists_call_raw_and_draft_but_never_publishes(self):
        task_id = self.create()
        self.assertTrue(self.service.process_one())
        task = self.service.task(task_id)
        self.assertEqual(task['status'], 'succeeded')
        draft = self.service.result(task['resultId'])
        self.assertEqual(draft['reviewStatus'], 'draft')
        segment = draft['content']['segments'][0]
        self.assertEqual(segment['end_ms'], 60000)
        self.assertNotIn('segment_id', segment)
        self.assertTrue(self.service.raw_path(task['calls'][0]['callId']).exists())
        self.assertEqual(list((self.db.settings.resources_path / 'published').glob('*.json')), [])
        with self.db.connection() as c:
            request = c.execute('SELECT t.input_snapshot_json FROM model_calls c JOIN video_analysis_tasks t USING(task_id)').fetchone()[0]
            self.assertNotIn('https://', request.split('prompt')[0])
            self.assertEqual(c.execute('SELECT previous_task_id FROM video_analysis_tasks').fetchone()[0], None)

    def test_successful_draft_can_be_reanalyzed_and_replaced(self):
        task_id = self.create()
        self.assertEqual(self.create(), task_id)
        with self.assertRaises(UploadError): self.create('different')
        self.service.process_one()
        old_result_id = self.service.task(task_id)['resultId']
        old_draft = self.service.result(old_result_id)
        replacement = reply()
        body = json.loads(replacement['answer_text'])
        body['segments'][0]['title'] = '重新理解的片段'
        replacement['answer_text'] = json.dumps(body, ensure_ascii=False)
        self.client.replies = [replacement]
        new_task_id = self.create('new')
        self.assertEqual(self.create('new'), new_task_id)
        with self.db.connection() as c:
            self.assertEqual(c.execute('SELECT previous_task_id FROM video_analysis_tasks WHERE task_id=?',
                                       (new_task_id,)).fetchone()[0], task_id)
        self.assertEqual(self.service.result(old_result_id)['content'], old_draft['content'])
        self.service.process_one()
        new_task = self.service.task(new_task_id)
        self.assertEqual(new_task['status'], 'succeeded')
        self.assertNotEqual(new_task['resultId'], old_result_id)
        self.assertEqual(self.service.result(new_task['resultId'])['revision'], 2)
        self.assertEqual(self.service.result(new_task['resultId'])['content']['segments'][0]['title'], '重新理解的片段')
        with self.assertRaises(UploadError): self.service.result(old_result_id)
        with self.db.connection() as c:
            self.assertEqual(c.execute('SELECT count(*) FROM video_understandings').fetchone()[0], 1)
            self.assertEqual(c.execute('SELECT count(*) FROM model_calls').fetchone()[0], 2)
        self.assertIsNone(self.service.task(task_id)['resultId'])

    def test_failed_reanalysis_keeps_old_draft_and_can_retry(self):
        first = self.create()
        self.service.process_one()
        original = self.service.task(first)['resultId']
        bad = reply(); bad['answer_text'] = 'not json'
        self.client.replies = [bad, reply()]
        second = self.create('second')
        self.service.process_one()
        self.assertEqual(self.service.task(second)['status'], 'failed')
        self.assertEqual(self.service.result(original)['revision'], 1)
        self.service.retry(second)
        self.service.process_one()
        self.assertEqual(self.service.task(second)['status'], 'succeeded')
        self.assertEqual(self.service.result(self.service.task(second)['resultId'])['revision'], 2)

    def test_teacher_can_merge_edit_and_publish_draft(self):
        self.client.replies = [two_segment_reply()]
        task_id = self.create()
        self.service.process_one()
        result_id = self.service.task(task_id)['resultId']
        detail = self.service.result(result_id)
        self.assertEqual(len(detail['editOptions']['knowledgePoints']), 18)
        first = detail['content']['segments'][0]
        segment = SimpleNamespace(draftSegmentId=first['draft_segment_id'], startMs=0, endMs=60000,
                                  title='合并后的片段', summary=first['summary'],
                                  knowledgePoints=first['knowledge_points'], teachingRoles=first['teaching_roles'],
                                  presentationModes=first['presentation_modes'])
        saved = self.service.edit(result_id, 'teacher-id', 1, ['逆矩阵的定义'], [segment], False)
        self.assertEqual(saved['revision'], 2)
        updated = self.service.result(result_id)
        self.assertEqual(len(updated['content']['segments']), 1)
        self.assertEqual(updated['content']['segments'][0]['title'], '合并后的片段')
        self.assertEqual(updated['content']['video_knowledge_points'], ['逆矩阵的定义'])
        from backend.app.modules.resources.publication import PublicationService
        self.assertEqual(PublicationService(self.db).publish(result_id, 'teacher-id', 2)['reviewStatus'], 'published')

    def test_deletion_requires_confirmation_for_long_gap_and_preserves_revision_on_failure(self):
        self.client.replies = [two_segment_reply()]
        task_id = self.create()
        self.service.process_one()
        result_id = self.service.task(task_id)['resultId']
        first = self.service.result(result_id)['content']['segments'][0]
        segment = SimpleNamespace(draftSegmentId=first['draft_segment_id'], startMs=0, endMs=30000,
                                  title=first['title'], summary=first['summary'],
                                  knowledgePoints=first['knowledge_points'], teachingRoles=first['teaching_roles'],
                                  presentationModes=first['presentation_modes'])
        with self.assertRaises(UploadError) as missing_confirmation:
            self.service.edit(result_id, 'teacher-id', 1, [], [segment], False)
        self.assertEqual(missing_confirmation.exception.code, 'LONG_GAP_CONFIRM_REQUIRED')
        self.assertEqual(missing_confirmation.exception.extra['gaps'][0]['durationMs'], 30000)
        self.assertEqual(self.service.result(result_id)['revision'], 1)
        self.assertEqual(self.service.edit(result_id, 'teacher-id', 1, [], [segment], True)['revision'], 2)
        updated = self.service.result(result_id)
        self.assertIn('末尾留白 30000—60000 ms，需人工核对', updated['content']['warnings'])
        with self.assertRaises(UploadError) as stale:
            self.service.edit(result_id, 'teacher-id', 1, [], [segment], True)
        self.assertEqual(stale.exception.code, 'REVISION_CONFLICT')

    def test_new_segment_gets_id_and_frozen_candidates_are_enforced(self):
        task_id = self.create()
        self.service.process_one()
        result_id = self.service.task(task_id)['resultId']
        original = self.service.result(result_id)['content']['segments'][0]
        first = SimpleNamespace(draftSegmentId=original['draft_segment_id'], startMs=0, endMs=30000,
                                title=original['title'], summary=original['summary'],
                                knowledgePoints=original['knowledge_points'], teachingRoles=original['teaching_roles'],
                                presentationModes=original['presentation_modes'])
        second = SimpleNamespace(draftSegmentId=None, startMs=30000, endMs=60000,
                                 title='新增片段', summary='补充后半段教学内容。',
                                 knowledgePoints=['非冻结候选'], teachingRoles=[], presentationModes=[])
        with self.assertRaises(UploadError) as invalid:
            self.service.edit(result_id, 'teacher-id', 1, [], [first, second], False)
        self.assertEqual(invalid.exception.code, 'INVALID_DRAFT')
        self.assertEqual(self.service.result(result_id)['revision'], 1)
        second.knowledgePoints = ['逆矩阵的定义']
        self.assertEqual(self.service.edit(result_id, 'teacher-id', 1, [], [first, second], False)['revision'], 2)
        updated = self.service.result(result_id)['content']['segments']
        self.assertEqual(updated[0]['draft_segment_id'], original['draft_segment_id'])
        self.assertNotEqual(updated[1]['draft_segment_id'], original['draft_segment_id'])
        self.assertEqual(updated[1]['duration_ms'], 30000)

    def test_published_understanding_rejects_new_analysis(self):
        task_id = self.create()
        self.service.process_one()
        from backend.app.modules.resources.publication import PublicationService
        PublicationService(self.db).publish(self.service.task(task_id)['resultId'], 'teacher-id', 1)
        with self.assertRaises(UploadError) as error:
            self.create('new')
        self.assertEqual(error.exception.code, 'VIDEO_FROZEN')

    def test_no_pool_means_empty_candidates(self):
        self.create(pool=None)
        with self.db.connection() as c:
            snap = json.loads(c.execute('SELECT input_snapshot_json FROM video_analysis_tasks').fetchone()[0])
            self.assertEqual(snap['knowledge_points'], [])

    def test_invalid_output_and_partial_are_not_successful_drafts(self):
        for body in ('not json', reply('partial')['answer_text']):
            with self.subTest(body=body):
                raw = reply(); raw['answer_text'] = body
                self.client.replies = [raw]
                task_id = self.create(str(time.monotonic()))
                self.service.process_one()
                task = self.service.task(task_id)
                self.assertEqual(task['status'], 'failed')
                self.assertIsNone(task['resultId'])
                self.assertEqual(task['calls'][0]['status'], 'succeeded')

    def test_temporary_service_error_has_limited_calls_same_task(self):
        self.client.replies = [AnalysisFailure('MODEL_HTTP_429', '限流', retryable=True, raw={'chunks': []}), reply()]
        task_id = self.create()
        self.service.process_one()
        self.assertEqual(self.service.task(task_id)['status'], 'queued')
        self.service.process_one()
        self.assertEqual(self.service.task(task_id)['status'], 'succeeded')
        self.assertEqual(len(self.service.task(task_id)['calls']), 2)

    def test_timeout_does_not_automatically_retry(self):
        self.client.replies = [AnalysisFailure('MODEL_TIMEOUT', '超时', interrupted=True, raw={'chunks': []})]
        task_id = self.create()
        self.service.process_one()
        self.assertEqual(self.service.task(task_id)['status'], 'interrupted')
        self.assertFalse(self.service.process_one())
        self.assertEqual(self.client.calls, 1)

    def test_restart_marks_running_interrupted_without_reissuing(self):
        task_id = self.create()
        with self.db.transaction() as c:
            c.execute("UPDATE video_analysis_tasks SET status='running' WHERE task_id=?", (task_id,))
        self.service.recover_interrupted()
        self.assertEqual(self.service.task(task_id)['status'], 'interrupted')
        self.assertEqual(self.client.calls, 0)

    def test_reparse_recovers_saved_response_without_model_request(self):
        task_id = self.create()
        original = self.service.persist_reply
        with patch.object(self.service, 'persist_reply', side_effect=RuntimeError('simulate persistence failure')):
            self.service.process_one()
        self.assertEqual(self.service.task(task_id)['status'], 'failed')
        self.service.reparse(task_id)
        self.assertEqual(self.service.task(task_id)['status'], 'succeeded')
        self.assertEqual(self.client.calls, 1)

    def test_real_mixed_timestamp_response_recovers_without_new_model_request(self):
        body = (Path(__file__).parent / 'fixtures' / 'mixed_video_timestamps.json').read_text(encoding='utf-8')
        raw = reply(); raw['answer_text'] = body
        self.client.replies = [raw]
        with self.db.transaction() as c:
            c.execute('UPDATE videos SET duration_ms=310010 WHERE video_id=?', ('demo-video-001',))
        task_id = self.create(pool=None)
        # This historical response predates the per-field label limit.
        with self.db.transaction() as c:
            snapshot = json.loads(c.execute('SELECT input_snapshot_json FROM video_analysis_tasks WHERE task_id=?', (task_id,)).fetchone()[0])
            snapshot.pop('max_labels_per_field', None)
            snapshot.pop('max_video_knowledge_points', None)
            snapshot['prompt_version'] = 'video-segmentation-v2'
            c.execute('UPDATE video_analysis_tasks SET input_snapshot_json=? WHERE task_id=?', (json.dumps(snapshot, ensure_ascii=False), task_id))
        # Reproduce the previous validator's rejection, then use the new parser.
        with patch('backend.app.modules.resources.analysis_schema.time_ms', side_effect=ValueError('old format restriction')):
            self.service.process_one()
        self.assertEqual(self.service.task(task_id)['status'], 'failed')
        task = self.service.reparse(task_id)
        self.assertEqual(task['status'], 'succeeded')
        content = self.service.result(task['resultId'])['content']
        self.assertEqual(len(content['segments']), 5)
        self.assertEqual(content['segments'][0]['start_ms'], 6480)
        self.assertEqual(content['segments'][0]['end_ms'], 155920)
        self.assertEqual(content['segments'][-1]['end_ms'], 310010)
        self.assertEqual(self.client.calls, 1)
        self.assertEqual(len(task['calls']), 1)
        with self.assertRaises(UploadError): self.service.reparse(task_id)
        with self.db.connection() as c:
            self.assertEqual(c.execute('SELECT count(*) FROM video_understandings').fetchone()[0], 1)

    def test_reparse_incomplete_response_does_not_mark_call_successful(self):
        self.client.replies = [AnalysisFailure('MODEL_HTTP_401', '鉴权失败', raw={
            'answer_text': '', 'complete': False, 'finish_reason': None, 'chunks': []})]
        task_id = self.create()
        self.service.process_one()
        task = self.service.reparse(task_id)
        self.assertEqual(task['status'], 'failed')
        self.assertEqual(task['calls'][0]['status'], 'failed')
        self.assertEqual(task['calls'][0]['errorCode'], 'MODEL_HTTP_401')
        self.assertIsNone(task['resultId'])
        self.assertEqual(self.client.calls, 1)

    def test_restart_old_task_while_new_task_active_returns_conflict(self):
        self.client.replies = [AnalysisFailure('MODEL_TIMEOUT', '超时', raw={'chunks': []}, interrupted=True)]
        old = self.create()
        self.service.process_one()
        new = self.create('second-task')
        for action in (self.service.retry, self.service.reparse):
            with self.subTest(action=action.__name__), self.assertRaises(UploadError) as error:
                action(old)
            self.assertEqual(error.exception.code, 'TASK_ACTIVE')
            self.assertEqual(error.exception.status, 409)
        self.assertEqual(self.service.task(old)['status'], 'interrupted')
        self.assertEqual(self.service.task(new)['status'], 'queued')
        self.assertEqual(self.client.calls, 1)

    def test_clock_formats_normalize_exactly_and_reject_ambiguous_values(self):
        for value, expected in [('00:02:35.920', 155920), ('02:35.920', 155920),
                                ('05:10.01', 310010), ('00:00.1', 100),
                                (' 00:05:10.010 ', 310010), ('61:00', 3660000)]:
            with self.subTest(value=value): self.assertEqual(time_ms(value), expected)
        for value in (155.92, 155920, True, None, '02:60', '00:60:00', '-02:35',
                      '02:35.1234', '155920', '02:35秒', '2:35'):
            with self.subTest(value=value), self.assertRaises(ValueError): time_ms(value)
        snapshot = {**load_labels(), 'knowledge_points': ['逆矩阵的定义']}
        for end in ('01:01', '00:00'):
            answer = json.loads(reply()['answer_text']); answer['segments'][0]['end_time'] = end
            with self.subTest(end=end), self.assertRaises(AnalysisFailure):
                validate_answer(json.dumps(answer), 'v1', 60000, snapshot)

    def test_worker_lease_prevents_double_execution(self):
        task_id = self.create()
        other = AnalysisService(self.db, FakeStore(), FakeModel())
        self.assertTrue(self.service.start())
        try:
            self.assertFalse(other.start())
            for _ in range(50):
                if self.service.task(task_id)['status'] == 'succeeded': break
                time.sleep(.02)
            self.assertEqual(self.service.task(task_id)['status'], 'succeeded')
        finally:
            self.service.stop()

    def test_time_and_labels_are_strictly_validated(self):
        self.assertEqual(time_ms('00:05:10.010'), 310010)
        with self.assertRaises(ValueError): time_ms('00:99:00')
        snapshot = {**load_labels(), 'knowledge_points': ['逆矩阵的定义']}
        for modify in ('overlap', 'outside', 'label', 'duplicate', 'extra'):
            answer = json.loads(reply()['answer_text'])
            if modify == 'overlap': answer['segments'].append(copy.deepcopy(answer['segments'][0]))
            if modify == 'outside': answer['segments'][0]['end_time'] = '00:02:00'
            if modify == 'label': answer['segments'][0]['teaching_roles'] = ['未知标签']
            if modify == 'duplicate': answer['segments'][0]['knowledge_points'] *= 2
            if modify == 'extra': answer['segments'][0]['segment_id'] = 'forbidden'
            with self.subTest(modify=modify), self.assertRaises(AnalysisFailure):
                validate_answer(json.dumps(answer), 'v1', 60000, snapshot)

    def test_api_creation_and_draft_time_fields(self):
        raw = reply()
        answer = json.loads(raw['answer_text'])
        answer['segments'][0]['knowledge_points'] = ['逆矩阵的定义与性质']
        raw['answer_text'] = json.dumps(answer, ensure_ascii=False)
        self.client.replies = [raw]
        app = create_app(self.db.settings, resource_store=FakeStore(), analysis_client=self.client, start_worker=False)
        with TestClient(app) as client:
            actor = {'id': 'demo-teacher', 'role': 'teacher'}
            app.dependency_overrides[teacher_user] = lambda: actor
            category = 'linear-algebra-test'
            path = '/api/resources/videos/demo-video-001/analysis-tasks'
            with self.db.transaction() as c:
                c.execute("""INSERT INTO course_categories (category_id,name,knowledge_set_name,created_at)
                    VALUES ('other','概率论','概率论','now')""")
            self.assertEqual(client.get('/api/resources/analysis-config?categoryId=other').json()['pools'], [])
            pools = client.get(f'/api/resources/analysis-config?categoryId={category}').json()['pools']
            self.assertEqual([p['source'] for p in pools], ['category'])
            self.assertEqual(client.post(path, json={'requestKey': 'api', 'categoryId': 'other'}).status_code, 404)
            actor['id'] = 'unrelated-teacher'
            self.assertEqual(client.post(path, json={'requestKey': 'api', 'categoryId': category}).status_code, 403)
            actor['id'] = 'demo-teacher'
            response = client.post(path, json={'requestKey': 'api', 'categoryId': category})
            self.assertEqual(response.status_code, 202, response.text)
            app.state.analysis_service.process_one()
            task = client.get('/api/resources/analysis-tasks', params={'categoryId': category}).json()['items'][0]
            self.assertEqual(task['status'], 'succeeded')
            result = client.get('/api/resources/analysis-results/' + task['resultId']).json()
            self.assertEqual(result['content']['segments'][0]['endMs'], 60000)
            self.assertNotIn('end_ms', result['content']['segments'][0])
            self.assertEqual(client.get('/api/resources/analysis-tasks?categoryId=other').json()['total'], 0)
            actor['id'] = 'unrelated-teacher'
            self.assertEqual(client.get(f"/api/resources/analysis-results/{task['resultId']}").status_code, 403)
            self.assertEqual(client.post(f"/api/resources/analysis-results/{task['resultId']}/publish",
                                         json={'confirmed': True, 'revision': 1}).status_code, 403)


if __name__ == '__main__': unittest.main()
