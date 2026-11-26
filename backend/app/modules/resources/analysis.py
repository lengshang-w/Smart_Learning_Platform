import hashlib
import json
import os
from pathlib import Path
import sqlite3
import threading
import time
from uuid import uuid4

from filelock import FileLock, Timeout

from ...core.database import utc_now
from .analysis_schema import DATA, PROMPT_VERSION, AnalysisFailure, build_prompt, load_labels, validate_answer
from .uploads import UploadError


def seed_test_candidates(database):
    fixture = json.loads((DATA / 'inverse_matrix_test.json').read_text(encoding='utf-8'))
    with database.transaction() as connection:
        for order, name in enumerate(fixture['names'], 1):
            connection.execute('''INSERT INTO resource_knowledge_candidates
                (candidate_id,pool_id,name,sort_order,source,created_at) VALUES (?,?,?,?,?,?)
                ON CONFLICT(candidate_id) DO NOTHING''',
                (f"{fixture['pool_id']}:{order}", fixture['pool_id'], name, order, fixture['source'], utc_now()))


def request_fingerprint(configuration):
    """Hash teacher-submitted intent, excluding mutable server templates/config."""
    canonical = json.dumps(configuration, ensure_ascii=False, sort_keys=True, separators=(',', ':'))
    return hashlib.sha256(canonical.encode('utf-8')).hexdigest()


class AnalysisService:
    def __init__(self, database, store, client):
        self.db, self.store, self.client = database, store, client
        self.stop_event = threading.Event()
        self.worker_lock = FileLock(str(database.settings.resources_path / 'analysis-worker.lock'), timeout=0, thread_local=False)
        self.thread = None

    def pools(self, *, category_id=None):
        with self.db.connection() as connection:
            rows = [] if category_id is not None else connection.execute(
                'SELECT pool_id,source,count(*) AS total FROM resource_knowledge_candidates GROUP BY pool_id,source').fetchall()
            categories = connection.execute("""SELECT c.category_id,c.knowledge_set_name,c.knowledge_revision,count(p.point_id) AS total
                FROM course_categories c JOIN knowledge_points p USING(category_id)
                WHERE c.knowledge_set_created_at IS NOT NULL
                AND (? IS NULL OR c.category_id=?)
                GROUP BY c.category_id ORDER BY c.created_at,c.category_id""", (category_id, category_id)).fetchall()
        return ([{**dict(row), 'name': '逆矩阵测试候选池' if row['pool_id'] == 'inverse-matrix-test-v1' else row['pool_id']} for row in rows] +
                [{'pool_id': 'category:' + row['category_id'], 'source': 'category', 'name': row['knowledge_set_name'],
                  'category_id': row['category_id'], 'knowledge_revision': row['knowledge_revision'], 'total': row['total']} for row in categories])

    def create(self, video_id, user_id, request_key, pool_id=None, confirm_reanalysis=False, *,
               selected_point_ids=None, knowledge_revision=None, additional_requirements=''):
        if not isinstance(request_key, str) or not 1 <= len(request_key) <= 128:
            raise UploadError('INVALID_REQUEST_KEY', '缺少有效的分析请求幂等键')
        if not isinstance(additional_requirements, str) or len(additional_requirements) > 2000:
            raise UploadError('INVALID_REQUIREMENTS', '附加要求最多 2000 字')
        additional_requirements = additional_requirements.strip()
        if selected_point_ids is not None and (not isinstance(selected_point_ids, list) or not selected_point_ids
                or any(not isinstance(point, str) or not point for point in selected_point_ids)
                or len(set(selected_point_ids)) != len(selected_point_ids)):
            raise UploadError('INVALID_POINT_SELECTION', '请至少选择一个知识点，且不得重复')
        if selected_point_ids is not None and knowledge_revision is None:
            raise UploadError('KNOWLEDGE_REVISION_REQUIRED', '选择子集前请读取最新知识点候选')
        configuration = {'pool_id': pool_id, 'selected_point_ids': sorted(selected_point_ids) if selected_point_ids is not None else None,
                         'knowledge_revision': knowledge_revision, 'additional_requirements': additional_requirements}
        fingerprint = request_fingerprint(configuration)
        with self.db.transaction() as connection:
            old = connection.execute('SELECT * FROM video_analysis_tasks WHERE request_key=?', (request_key,)).fetchone()
            if old:
                if old['video_id'] != video_id or old['requested_by'] != user_id:
                    raise UploadError('REQUEST_KEY_CONFLICT', '幂等键与其他请求冲突', 409)
                old_snapshot = json.loads(old['input_snapshot_json'])
                old_fingerprint = old_snapshot.get('request_fingerprint')
                if old_fingerprint is None:
                    old_configuration = old_snapshot.get('request_configuration', {
                        'pool_id': old_snapshot.get('pool_id'), 'selected_point_ids': None,
                        'knowledge_revision': None, 'additional_requirements': '',
                    })
                    old_fingerprint = request_fingerprint(old_configuration)
                if old_fingerprint != fingerprint:
                    raise UploadError('REQUEST_KEY_CONFLICT', '幂等键已用于其他分析配置，请重新提交', 409)
                return {'taskId': old['task_id'], 'status': old['status'], 'reused': True}
            if not self.client.configured():
                raise UploadError('MODEL_NOT_CONFIGURED', '请先填写后端模型 API Key 与端点并重启', 503)
            video = connection.execute('SELECT * FROM videos WHERE video_id=?', (video_id,)).fetchone()
            if not video:
                raise UploadError('VIDEO_NOT_FOUND', '视频不存在', 404)
            if connection.execute("SELECT 1 FROM video_understandings WHERE video_id=? AND review_status IN ('publishing','published')", (video_id,)).fetchone():
                raise UploadError('VIDEO_FROZEN', '视频正在发布或已发布，不能重新分析', 409)
            if connection.execute("SELECT 1 FROM video_analysis_tasks WHERE video_id=? AND status IN ('queued','running')", (video_id,)).fetchone():
                raise UploadError('TASK_ACTIVE', '该视频已有待处理或正在执行的分析任务', 409)
            current = connection.execute('SELECT source_task_id FROM video_understandings WHERE video_id=?', (video_id,)).fetchone()
            previous = current or connection.execute(
                'SELECT task_id AS source_task_id FROM video_analysis_tasks WHERE video_id=? ORDER BY created_at DESC,task_id DESC LIMIT 1',
                (video_id,)).fetchone()
            points, candidate_source, candidate_category_id, knowledge_revision = [], None, None, None
            if pool_id and pool_id.startswith('course:'):
                course = connection.execute('SELECT category_id FROM courses WHERE course_id=?', (pool_id[len('course:'):],)).fetchone()
                if not course or not course['category_id']:
                    raise UploadError('POOL_NOT_FOUND', '课程尚未关联类别知识点集，请刷新候选组', 404)
                pool_id = 'category:' + course['category_id']
            if pool_id and pool_id.startswith('category:'):
                candidate_category_id = pool_id[len('category:'):]
                if candidate_category_id != video['category_id']:
                    raise UploadError('CATEGORY_MISMATCH', '知识点集必须属于视频所在类别', 409)
                category = connection.execute("""SELECT knowledge_revision FROM course_categories
                    WHERE category_id=? AND knowledge_set_created_at IS NOT NULL""", (candidate_category_id,)).fetchone()
                if not category:
                    raise UploadError('POOL_NOT_FOUND', '类别知识点集不存在', 404)
                rows = connection.execute('SELECT point_id AS candidate_id,name FROM knowledge_points WHERE category_id=? ORDER BY sort_order,point_id', (candidate_category_id,)).fetchall()
                if not rows:
                    raise UploadError('POOL_EMPTY', '该类别尚无知识点，请先新增知识点')
                points = [dict(row) for row in rows]
                candidate_source = 'category'
                knowledge_revision = category['knowledge_revision']
                if configuration['knowledge_revision'] is not None and configuration['knowledge_revision'] != knowledge_revision:
                    raise UploadError('KNOWLEDGE_REVISION_CHANGED', '知识点候选已更新，请重新读取并确认本次选择', 409)
            elif pool_id:
                rows = connection.execute('SELECT candidate_id,name FROM resource_knowledge_candidates WHERE pool_id=? ORDER BY sort_order', (pool_id,)).fetchall()
                if not rows:
                    raise UploadError('POOL_NOT_FOUND', '候选池不存在，请刷新候选组后重试')
                points = [dict(row) for row in rows]
                candidate_source = 'test_fixture'
            if selected_point_ids is not None:
                allowed = {point['candidate_id'] for point in points}
                if not set(selected_point_ids) <= allowed:
                    raise UploadError('INVALID_POINT_SELECTION', '所选知识点不属于本次类别的最新候选')
                points = [point for point in points if point['candidate_id'] in selected_point_ids]
            labels = load_labels()
            snapshot = {
                'pool_id': pool_id, 'knowledge_points': [row['name'] for row in points],
                'knowledge_candidates': points, 'candidate_source': candidate_source, 'candidate_category_id': candidate_category_id, 'candidate_knowledge_revision': knowledge_revision,
                'selection_mode': 'subset' if selected_point_ids is not None else 'all',
                'additional_requirements': additional_requirements, 'request_fingerprint': fingerprint,
                'teaching_roles': labels['teaching_roles'], 'presentation_modes': labels['presentation_modes'],
                'labels_version': labels['version'], 'prompt_version': PROMPT_VERSION, 'max_labels_per_field': 2, 'max_video_knowledge_points': 3,
                'duration_ms': video['duration_ms'], 'category_id': video['category_id'],
                'model': os.getenv('QWEN_MODEL', 'qwen3.8-omni-flash'),
                'base_url': os.getenv('DASHSCOPE_BASE_URL', ''),
                'timeout_ms': int(os.getenv('MODEL_TIMEOUT_SECONDS', '600')) * 1000,
                'max_tokens': int(os.getenv('MODEL_MAX_TOKENS', '8192')),
                'auto_retry_limit': int(os.getenv('MODEL_AUTO_RETRY_LIMIT', '1')),
            }
            if not 1000 <= snapshot['timeout_ms'] <= 1800000 or not 1 <= snapshot['max_tokens'] <= 131072 or not 0 <= snapshot['auto_retry_limit'] <= 2:
                raise UploadError('MODEL_CONFIG_INVALID', '模型超时、输出上限或重试配置超出支持范围')
            snapshot['prompt'] = build_prompt(snapshot)
            task_id = str(uuid4())
            connection.execute('''INSERT INTO video_analysis_tasks
                (task_id,video_id,request_key,requested_by,trigger_type,previous_task_id,input_snapshot_json,status,created_at)
                VALUES (?,?,?,?,?,?,?,'queued',?)''',
                (task_id, video_id, request_key, user_id, 'reanalyze' if previous else 'initial',
                 previous['source_task_id'] if previous else None, json.dumps(snapshot, ensure_ascii=False), utc_now()))
        return {'taskId': task_id, 'status': 'queued', 'reused': False}

    def task(self, task_id):
        with self.db.connection() as connection:
            row = connection.execute('SELECT * FROM video_analysis_tasks WHERE task_id=?', (task_id,)).fetchone()
            if not row:
                raise UploadError('TASK_NOT_FOUND', '分析任务不存在', 404)
            calls = connection.execute('''SELECT call_id,call_no,status,elapsed_ms,error_code,usage_json
                FROM model_calls WHERE task_id=? ORDER BY call_no''', (task_id,)).fetchall()
            result = connection.execute('SELECT result_id FROM video_understandings WHERE source_task_id=?', (task_id,)).fetchone()
        return {'taskId': task_id, 'videoId': row['video_id'], 'status': row['status'], 'createdAt': row['created_at'],
                'startedAt': row['started_at'], 'finishedAt': row['finished_at'], 'errorCode': row['error_code'],
                'errorMessage': row['error_message'], 'resultId': result['result_id'] if result else None,
                'calls': [{'callId': c['call_id'], 'callNo': c['call_no'], 'status': c['status'],
                           'elapsedMs': c['elapsed_ms'], 'errorCode': c['error_code'],
                           'usage': json.loads(c['usage_json']) if c['usage_json'] else None} for c in calls]}

    def retry(self, task_id):
        if not self.client.configured():
            raise UploadError('MODEL_NOT_CONFIGURED', '请先填写模型配置并重启后端', 503)
        with self.db.transaction() as connection:
            self.check_restart(connection, task_id, 'retry')
            connection.execute("UPDATE video_analysis_tasks SET status='queued',finished_at=NULL,error_code=NULL,error_message=NULL WHERE task_id=?", (task_id,))
        return self.task(task_id)

    def check_restart(self, connection, task_id, action):
        row = connection.execute('SELECT * FROM video_analysis_tasks WHERE task_id=?', (task_id,)).fetchone()
        if not row:
            raise UploadError('TASK_NOT_FOUND', '分析任务不存在', 404)
        if row['status'] not in ('failed', 'interrupted'):
            code = 'TASK_NOT_RETRYABLE' if action == 'retry' else 'TASK_NOT_REPARSABLE'
            raise UploadError(code, '仅失败或中断任务允许重新请求或重新解析', 409)
        if connection.execute("SELECT 1 FROM video_analysis_tasks WHERE video_id=? AND task_id!=? AND status IN ('queued','running')",
                              (row['video_id'], task_id)).fetchone():
            raise UploadError('TASK_ACTIVE', '该视频已有其他待处理或正在执行的分析任务，请等待完成', 409)
        current = connection.execute('SELECT review_status,source_task_id FROM video_understandings WHERE video_id=?',
                                     (row['video_id'],)).fetchone()
        if current and current['review_status'] != 'draft':
            raise UploadError('VIDEO_FROZEN', '视频正在发布或已发布，不能重新分析', 409)
        if current and current['source_task_id'] != row['previous_task_id']:
            raise UploadError('STALE_REANALYSIS', '已有更新的理解草稿，请重新发起理解', 409)
        return row

    def result(self, result_id):
        with self.db.connection() as connection:
            row = connection.execute('''SELECT r.*,v.title,v.duration_ms,t.input_snapshot_json
                FROM video_understandings r JOIN videos v USING(video_id)
                JOIN video_analysis_tasks t ON t.task_id=r.source_task_id WHERE result_id=?''', (result_id,)).fetchone()
        if not row:
            raise UploadError('RESULT_NOT_FOUND', '分析结果不存在', 404)
        result = {'resultId': result_id, 'videoId': row['video_id'], 'taskId': row['source_task_id'],
                'reviewStatus': row['review_status'], 'revision': row['revision'], 'title': row['title'],
                'durationMs': row['duration_ms'],
                'publishError': row['publish_error'], 'publishedAt': row['published_at'],
                'publishedBy': row['published_by'], 'content': json.loads(row['content_json'])}
        if row['review_status'] == 'draft':
            snapshot = json.loads(row['input_snapshot_json'])
            result['editOptions'] = {
                'knowledgePoints': snapshot.get('knowledge_candidates', []),
                'teachingRoles': snapshot['teaching_roles'],
                'presentationModes': snapshot['presentation_modes'],
                'maxVideoKnowledgePoints': snapshot.get('max_video_knowledge_points', 3),
                'maxLabelsPerField': snapshot.get('max_labels_per_field', 2),
            }
        return result

    def edit(self, result_id, user_id, revision, video_points, segments, acknowledge_long_gaps):
        def clock(ms):
            return f'{ms // 3600000:02}:{ms // 60000 % 60:02}:{ms // 1000 % 60:02}.{ms % 1000:03}'

        with self.db.transaction() as connection:
            row = connection.execute('''SELECT r.*,v.duration_ms,t.input_snapshot_json
                FROM video_understandings r JOIN videos v USING(video_id)
                JOIN video_analysis_tasks t ON t.task_id=r.source_task_id WHERE r.result_id=?''', (result_id,)).fetchone()
            if not row:
                raise UploadError('RESULT_NOT_FOUND', '分析结果不存在', 404)
            if row['review_status'] != 'draft':
                raise UploadError('VIDEO_FROZEN', '仅待审核草稿允许编辑', 409)
            if row['revision'] != revision:
                raise UploadError('REVISION_CONFLICT', '草稿已变化，请刷新后重新编辑', 409)
            if connection.execute("SELECT 1 FROM video_analysis_tasks WHERE video_id=? AND status IN ('queued','running')",
                                  (row['video_id'],)).fetchone():
                raise UploadError('TASK_ACTIVE', '重新理解正在进行，请等待完成后再编辑', 409)
            content = json.loads(row['content_json'])
            snapshot = json.loads(row['input_snapshot_json'])
            existing_ids = {segment['draft_segment_id'] for segment in content['segments']}
            used_ids, identifiers, submitted = set(), [], []
            if not 1 <= len(segments) <= 1000:
                raise UploadError('INVALID_DRAFT', '草稿至少保留一个片段，最多 1000 个', 422)
            for index, segment in enumerate(segments, 1):
                identifier = segment.draftSegmentId or str(uuid4())
                if identifier not in existing_ids and segment.draftSegmentId is not None:
                    raise UploadError('INVALID_SEGMENT_ID', f'片段 {index} 的标识不属于当前草稿', 422)
                if identifier in used_ids:
                    raise UploadError('DUPLICATE_SEGMENT_ID', f'片段 {index} 的标识重复', 422)
                used_ids.add(identifier)
                identifiers.append(identifier)
                submitted.append({'start_time': clock(segment.startMs), 'end_time': clock(segment.endMs),
                                  'title': segment.title, 'summary': segment.summary,
                                  'knowledge_points': segment.knowledgePoints,
                                  'teaching_roles': segment.teachingRoles,
                                  'presentation_modes': segment.presentationModes})
            original_warnings = [warning for warning in content['warnings']
                                 if not warning.startswith(('时间留白 ', '末尾留白 '))]
            try:
                normalized = validate_answer(json.dumps({
                    'status': 'ok', 'warnings': original_warnings,
                    'video_knowledge_points': video_points, 'segments': submitted,
                }, ensure_ascii=False), row['video_id'], row['duration_ms'], snapshot)
            except AnalysisFailure as error:
                raise UploadError('INVALID_DRAFT', error.message, 422) from error
            gaps, previous_end = [], 0
            for segment in normalized['segments']:
                if segment['start_ms'] > previous_end:
                    gaps.append({'startMs': previous_end, 'endMs': segment['start_ms'],
                                 'durationMs': segment['start_ms'] - previous_end})
                previous_end = segment['end_ms']
            if previous_end < row['duration_ms']:
                gaps.append({'startMs': previous_end, 'endMs': row['duration_ms'],
                             'durationMs': row['duration_ms'] - previous_end})
            if any(gap['durationMs'] > 15000 for gap in gaps) and not acknowledge_long_gaps:
                raise UploadError('LONG_GAP_CONFIRM_REQUIRED', '存在超过 15 秒的留白，请确认后保存', 409, gaps=gaps)
            for segment, identifier in zip(normalized['segments'], identifiers):
                segment['draft_segment_id'] = identifier
            now = utc_now()
            connection.execute('''UPDATE video_understandings
                SET content_json=?,revision=revision+1,updated_by=?,updated_at=?
                WHERE result_id=? AND review_status='draft' AND revision=?''',
                (json.dumps(normalized, ensure_ascii=False), user_id, now, result_id, revision))
        return {'resultId': result_id, 'revision': revision + 1, 'gaps': gaps}

    def recover_interrupted(self):
        with self.db.transaction() as connection:
            now = utc_now()
            connection.execute("UPDATE model_calls SET status='interrupted',finished_at=?,error_code='PROCESS_INTERRUPTED',error_message='服务中断，供应商执行与费用状态可能未知' WHERE status='running'", (now,))
            connection.execute("UPDATE video_analysis_tasks SET status='interrupted',finished_at=?,error_code='PROCESS_INTERRUPTED',error_message='服务中断，请检查已有调用和原始响应后手动重试或重新解析' WHERE status='running'", (now,))

    def raw_path(self, call_id):
        return self.db.settings.resources_path / 'raw' / f'{call_id}.json'

    def save_raw(self, path, data):
        temporary = path.with_suffix('.tmp')
        with temporary.open('w', encoding='utf-8') as stream:
            json.dump(data, stream, ensure_ascii=False)
            stream.flush(); os.fsync(stream.fileno())
        os.replace(temporary, path)

    def persist_reply(self, task, call_id, raw, elapsed_ms):
        if not raw.get('complete') or raw.get('finish_reason') != 'stop':
            raise AnalysisFailure('MODEL_TRUNCATED', '原始响应不完整，不能生成有效草稿')
        if not isinstance(raw.get('answer_text'), str) or not raw['answer_text'].strip():
            raise AnalysisFailure('MODEL_EMPTY', '原始响应没有分析正文，不能生成有效草稿')
        with self.db.transaction() as connection:
            connection.execute("UPDATE model_calls SET status='succeeded',finished_at=?,elapsed_ms=?,usage_json=?,provider_request_id=?,error_code=NULL,error_message=NULL WHERE call_id=?",
                               (utc_now(), elapsed_ms, json.dumps(raw.get('usage')) if raw.get('usage') else None, raw.get('provider_request_id'), call_id))
        normalized = validate_answer(raw['answer_text'], task['video_id'], task['duration_ms'], json.loads(task['input_snapshot_json']))
        if self.stop_event.is_set():
            raise AnalysisFailure('PROCESS_INTERRUPTED', '服务停止，原始响应已保存，待重新解析', interrupted=True)
        with self.db.transaction() as connection:
            now = utc_now()
            current = connection.execute('SELECT source_task_id,revision,review_status FROM video_understandings WHERE video_id=?',
                                         (task['video_id'],)).fetchone()
            if current and current['review_status'] != 'draft':
                raise AnalysisFailure('VIDEO_FROZEN', '视频正在发布或已发布，不能替换理解内容')
            if current and current['source_task_id'] != task['previous_task_id']:
                raise AnalysisFailure('STALE_REANALYSIS', '已有更新的理解草稿，本次结果未覆盖')
            revision = current['revision'] + 1 if current else 1
            if current:
                connection.execute("DELETE FROM video_understandings WHERE video_id=? AND review_status='draft'",
                                   (task['video_id'],))
            connection.execute('''INSERT INTO video_understandings
                (result_id,video_id,source_task_id,source_call_id,content_json,revision,updated_by,created_at,updated_at)
                VALUES (?,?,?,?,?,?,?,?,?)''', (str(uuid4()), task['video_id'], task['task_id'], call_id,
                                               json.dumps(normalized, ensure_ascii=False), revision, task['requested_by'], now, now))
            connection.execute("UPDATE video_analysis_tasks SET status='succeeded',finished_at=?,error_code=NULL,error_message=NULL WHERE task_id=?", (now, task['task_id']))

    def fail_task(self, task_id, error, retry=False):
        with self.db.transaction() as connection:
            connection.execute('UPDATE video_analysis_tasks SET status=?,finished_at=?,error_code=?,error_message=? WHERE task_id=?',
                               ('queued' if retry else ('interrupted' if error.interrupted else 'failed'),
                                None if retry else utc_now(), error.code, error.message, task_id))

    def process_one(self):
        """Caller must own worker_lock; tests may invoke in an isolated database."""
        with self.db.transaction() as connection:
            row = connection.execute("""SELECT t.*,v.duration_ms,v.oss_bucket,v.oss_object_key,
                EXISTS(SELECT 1 FROM video_understandings u WHERE u.video_id=t.video_id AND u.review_status IN ('publishing','published')) AS has_frozen_understanding
                FROM video_analysis_tasks t JOIN videos v USING(video_id)
                WHERE t.status='queued' ORDER BY t.created_at,t.task_id LIMIT 1""").fetchone()
            if not row:
                return False
            if row['has_frozen_understanding']:
                connection.execute("""UPDATE video_analysis_tasks
                    SET status='interrupted',finished_at=?,error_code='VIDEO_FROZEN',
                        error_message='视频正在发布或已发布，分析任务已停止'
                    WHERE task_id=?""", (utc_now(), row['task_id']))
                return True
            current = connection.execute('SELECT source_task_id FROM video_understandings WHERE video_id=?', (row['video_id'],)).fetchone()
            if current and current['source_task_id'] != row['previous_task_id']:
                connection.execute("""UPDATE video_analysis_tasks SET status='interrupted',finished_at=?,
                    error_code='STALE_REANALYSIS',error_message='已有更新的理解草稿，请基于最新草稿重新理解'
                    WHERE task_id=?""", (utc_now(), row['task_id']))
                return True
            task = dict(row)
            connection.execute("UPDATE video_analysis_tasks SET status='running',started_at=COALESCE(started_at,?),finished_at=NULL WHERE task_id=?", (utc_now(), task['task_id']))
            call_no = connection.execute('SELECT COALESCE(max(call_no),0)+1 FROM model_calls WHERE task_id=?', (task['task_id'],)).fetchone()[0]
        snapshot = json.loads(task['input_snapshot_json'])
        call_id, started = str(uuid4()), time.monotonic()
        raw_path = self.raw_path(call_id)
        try:
            signed = self.store.sign(task['oss_bucket'], task['oss_object_key'])
            with self.db.transaction() as connection:
                connection.execute('''INSERT INTO model_calls
                    (call_id,task_id,call_no,model,prompt_version,status,started_at,raw_response_path)
                    VALUES (?,?,?,?,?,'running',?,?)''',
                    (call_id, task['task_id'], call_no, snapshot['model'], snapshot['prompt_version'],
                     utc_now(),
                     self.db.settings.relative_resource_path(raw_path)))
            started = time.monotonic()
            raw = self.client.analyze(signed['playUrl'], snapshot['prompt'], snapshot)
            elapsed = round((time.monotonic() - started) * 1000)
            self.save_raw(raw_path, {**raw, 'elapsed_ms': elapsed})
            self.persist_reply(task, call_id, raw, elapsed)
        except AnalysisFailure as error:
            elapsed = round((time.monotonic() - started) * 1000)
            if error.raw:
                self.save_raw(raw_path, {**error.raw, 'elapsed_ms': elapsed, 'error_code': error.code})
                with self.db.transaction() as connection:
                    connection.execute('''UPDATE model_calls SET status=?,finished_at=?,elapsed_ms=?,error_code=?,error_message=?,usage_json=? WHERE call_id=?''',
                                       ('interrupted' if error.interrupted else 'failed', utc_now(), elapsed, error.code, error.message,
                                        json.dumps(error.raw.get('usage')) if error.raw.get('usage') else None, call_id))
            retry = error.retryable and call_no <= snapshot['auto_retry_limit'] and not self.stop_event.is_set()
            self.fail_task(task['task_id'], error, retry)
            if retry:
                self.stop_event.wait(2)
        except Exception:
            # Never put SDK exception strings (possibly containing signed URLs) in DB/logs.
            error = AnalysisFailure('ANALYSIS_EXECUTION_ERROR', '执行或持久化失败，请检查原始响应与本地配置，不自动再次调用模型')
            with self.db.transaction() as connection:
                connection.execute("UPDATE model_calls SET status='interrupted',finished_at=?,error_code=? WHERE call_id=? AND status='running'", (utc_now(), error.code, call_id))
            self.fail_task(task['task_id'], error)
        return True

    def reparse(self, task_id):
        with self.db.transaction() as connection:
            self.check_restart(connection, task_id, 'reparse')
            row = connection.execute('SELECT t.*,v.duration_ms FROM video_analysis_tasks t JOIN videos v USING(video_id) WHERE task_id=?', (task_id,)).fetchone()
            call = connection.execute('SELECT call_id FROM model_calls WHERE task_id=? ORDER BY call_no DESC LIMIT 1', (task_id,)).fetchone()
            if not call or not self.raw_path(call['call_id']).exists():
                raise UploadError('RAW_NOT_FOUND', '没有可重新解析的原始响应', 409)
            connection.execute("UPDATE video_analysis_tasks SET status='running',finished_at=NULL WHERE task_id=?", (task_id,))
        try:
            raw = json.loads(self.raw_path(call['call_id']).read_text(encoding='utf-8'))
            self.persist_reply(dict(row), call['call_id'], raw, raw.get('elapsed_ms', 0))
        except AnalysisFailure as error:
            self.fail_task(task_id, error)
        except Exception:
            self.fail_task(task_id, AnalysisFailure('REPARSE_FAILED', '原始响应读取或持久化失败，未调用模型'))
        return self.task(task_id)

    def start(self):
        try:
            self.worker_lock.acquire()
        except Timeout:
            return False
        try:
            self.recover_interrupted()
        except Exception:
            self.worker_lock.release()
            raise
        def loop():
            try:
                while not self.stop_event.is_set():
                    try:
                        processed = self.process_one()
                    except Exception:
                        processed = False
                    self.stop_event.wait(.5 if processed else 1)
            finally:
                self.worker_lock.release()
        self.thread = threading.Thread(target=loop, daemon=True, name='video-analysis-worker')
        self.thread.start()
        return True

    def stop(self):
        self.stop_event.set()
        if self.thread:
            self.thread.join(timeout=2)
