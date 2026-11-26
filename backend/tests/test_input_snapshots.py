import json
from pathlib import Path
import tempfile
import unittest
from unittest.mock import patch

from backend.app.core.config import Settings
from backend.app.core.database import Database, MIGRATIONS_PATH
from backend.app.db import seed_demo
from backend.app.modules.resources.analysis_schema import build_prompt, validate_answer, AnalysisFailure
from backend.app.modules.resources.uploads import UploadError
from backend.tools.import_linear_algebra_demo import import_demo
import test_analysis as fixtures


class SnapshotTests(unittest.TestCase):
    setUp = fixtures.AnalysisTests.setUp
    create = fixtures.AnalysisTests.create

    def snapshot(self, task):
        with self.db.connection() as c:
            return json.loads(c.execute('SELECT input_snapshot_json FROM video_analysis_tasks WHERE task_id=?', (task,)).fetchone()[0])

    def test_fingerprint_normalizes_selection_and_excludes_server_changes(self):
        options = {'selected_point_ids': ['inverse-matrix-test-v1:8', 'inverse-matrix-test-v1:1'],
                   'knowledge_revision': 1, 'additional_requirements': '  重点说明条件  '}
        task = self.create(**options)
        snapshot = self.snapshot(task)
        self.assertNotIn('request_configuration', snapshot)
        self.assertEqual(len(snapshot['request_fingerprint']), 64)
        # A network resubmission must not rebuild inputs from changed server files.
        with patch('backend.app.modules.resources.analysis.build_prompt', side_effect=AssertionError('must not rebuild')), \
             patch.dict('os.environ', {'QWEN_MODEL': 'new-model'}):
            self.assertEqual(self.create(**{**options, 'selected_point_ids': list(reversed(options['selected_point_ids'])),
                                            'additional_requirements': '重点说明条件'}), task)
        self.assertEqual(self.snapshot(task), snapshot)
        for changes in ({'knowledge_revision': 2}, {'additional_requirements': '新的要求'},
                        {'selected_point_ids': ['inverse-matrix-test-v1:1']}):
            with self.subTest(changes=changes), self.assertRaises(UploadError) as caught:
                self.create(**{**options, **changes})
            self.assertEqual(caught.exception.code, 'REQUEST_KEY_CONFLICT')

    def test_old_configuration_object_remains_readable_without_rewriting(self):
        options = {'selected_point_ids': ['inverse-matrix-test-v1:1'], 'knowledge_revision': 1,
                   'additional_requirements': '成立条件'}
        task = self.create(**options)
        snapshot = self.snapshot(task)
        snapshot.pop('request_fingerprint')
        snapshot['request_configuration'] = {'pool_id': 'inverse-matrix-test-v1', **options}
        with self.db.transaction() as c:
            c.execute('UPDATE video_analysis_tasks SET input_snapshot_json=? WHERE task_id=?', (json.dumps(snapshot), task))
        self.assertEqual(self.create(**options), task)
        self.assertEqual(self.snapshot(task), snapshot)
        with self.assertRaises(UploadError):
            self.create(**{**options, 'additional_requirements': '变更要求'})

    def test_prompt_and_validator_share_nondefault_limits(self):
        snapshot = self.snapshot(self.create())
        snapshot.update(max_labels_per_field=1, max_video_knowledge_points=1)
        prompt = build_prompt(snapshot)
        self.assertIn('每个字段最多 1 项', prompt)
        self.assertIn('整视频知识点字符串数组，最多 1 项', prompt)
        self.assertIn('三个标签数组各不超过 1 项', prompt)
        self.assertNotIn('{{', prompt)
        answer = json.loads(fixtures.reply()['answer_text'])
        answer['video_knowledge_points'] = ['逆矩阵的定义', '逆矩阵的运算性质']
        with self.assertRaises(AnalysisFailure) as caught:
            validate_answer(json.dumps(answer), 'video', 60000, snapshot)
        self.assertIn('最多 1 项', caught.exception.message)
        answer['video_knowledge_points'] = []
        answer['segments'][0]['knowledge_points'] = ['逆矩阵的定义', '逆矩阵的运算性质']
        with self.assertRaises(AnalysisFailure) as caught:
            validate_answer(json.dumps(answer), 'video', 60000, snapshot)
        self.assertIn('最多允许 1 项', caught.exception.message)

    def test_retry_sends_original_prompt_and_call_has_no_duplicate_snapshot(self):
        task = self.create()
        snapshot = self.snapshot(task)
        with self.db.transaction() as c:
            c.execute("UPDATE video_analysis_tasks SET status='failed' WHERE task_id=?", (task,))
        self.service.retry(task)
        with patch('backend.app.modules.resources.analysis.build_prompt', side_effect=AssertionError('must not rebuild')), \
             patch.object(self.client, 'analyze', wraps=self.client.analyze) as analyze:
            self.service.process_one()
        self.assertEqual(analyze.call_args.args[1], snapshot['prompt'])
        self.assertEqual(analyze.call_args.args[2], snapshot)
        with self.db.connection() as c:
            self.assertNotIn('request_snapshot_json', [row['name'] for row in c.execute('PRAGMA table_info(model_calls)')])
            call = c.execute('SELECT c.*,t.input_snapshot_json FROM model_calls c JOIN video_analysis_tasks t USING(task_id)').fetchone()
        self.assertEqual(call['status'], 'succeeded')
        self.assertEqual(json.loads(call['input_snapshot_json']), snapshot)


class SnapshotMigrationTests(unittest.TestCase):
    def test_upgrade_preserves_task_and_call_evidence_and_result_links(self):
        with tempfile.TemporaryDirectory() as directory:
            root = Path(directory)
            migrations = root / 'old-migrations'
            migrations.mkdir()
            for source in MIGRATIONS_PATH.glob('*.sql'):
                if source.name < '0027':
                    (migrations / source.name).write_bytes(source.read_bytes())
            db = Database(Settings(root, root / 'db.sqlite3'))
            db.initialize(migrations)
            seed_demo(db)
            snapshot = json.dumps({'prompt': '历史完整提示词', 'knowledge_points': ['历史候选']}, ensure_ascii=False)
            with db.transaction() as c:
                c.execute("""INSERT INTO video_analysis_tasks
                    (task_id,video_id,request_key,requested_by,trigger_type,input_snapshot_json,created_at)
                    VALUES ('task','demo-video-001','key','teacher','initial',?,'now')""", (snapshot,))
                c.execute("""INSERT INTO model_calls
                    (call_id,task_id,call_no,model,prompt_version,request_snapshot_json,status,started_at,usage_json,raw_response_path,provider_request_id)
                    VALUES ('call','task',1,'old-model','v6',?,'succeeded','now','{"total_tokens":123}','raw/call.json','provider-id')""", (snapshot,))
                c.execute("""INSERT INTO video_understandings
                    (result_id,video_id,source_task_id,source_call_id,content_json,updated_by,created_at,updated_at)
                    VALUES ('result','demo-video-001','task','call','{}','teacher','now','now')""")
                c.execute("UPDATE video_analysis_tasks SET status='succeeded' WHERE task_id='task'")
            db.initialize()
            self.assertTrue(db.last_backup.is_file())
            db.initialize()
            with db.connection() as c:
                self.assertNotIn('request_snapshot_json', [row['name'] for row in c.execute('PRAGMA table_info(model_calls)')])
                row = c.execute('SELECT c.*,t.input_snapshot_json FROM model_calls c JOIN video_analysis_tasks t USING(task_id)').fetchone()
                self.assertEqual(row['input_snapshot_json'], snapshot)
                self.assertEqual((row['model'], row['usage_json'], row['raw_response_path'], row['provider_request_id']),
                                 ('old-model', '{"total_tokens":123}', 'raw/call.json', 'provider-id'))
                self.assertEqual(c.execute('SELECT source_call_id FROM video_understandings').fetchone()[0], 'call')
                self.assertEqual(c.execute('PRAGMA foreign_key_check').fetchall(), [])

    def test_existing_demo_package_imports_and_reimports_after_column_removed(self):
        with tempfile.TemporaryDirectory() as directory:
            root = Path(directory)
            settings = Settings(root, root / 'demo.sqlite3')
            self.assertGreater(import_demo(settings), 0)
            self.assertEqual(import_demo(settings), 0)
            with Database(settings).connection() as c:
                self.assertGreater(c.execute('SELECT count(*) FROM model_calls').fetchone()[0], 0)
                self.assertEqual(c.execute('PRAGMA foreign_key_check').fetchall(), [])


if __name__ == '__main__':
    unittest.main()
