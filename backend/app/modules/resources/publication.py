"""Teacher-confirmed publication with a durable journal and stable segment IDs."""
import hashlib
import json
import os
from uuid import UUID, uuid5, NAMESPACE_URL

from filelock import FileLock, Timeout

from ...core.database import utc_now
from .analysis_schema import AnalysisFailure, validate_answer
from .uploads import UploadError


class PublicationService:
    def __init__(self, database):
        self.db = database
        # Separate from upload journals, whose reader scans pending/*.json.
        self.pending = database.settings.resources_path / 'pending' / 'publications'
        self.pending.mkdir(parents=True, exist_ok=True)

    @staticmethod
    def encode(payload):
        return (json.dumps(payload, ensure_ascii=False, sort_keys=True, indent=2) + '\n').encode('utf-8')

    @staticmethod
    def atomic_write(path, data):
        temporary = path.with_suffix('.tmp')
        with temporary.open('wb') as stream:
            stream.write(data)
            stream.flush()
            os.fsync(stream.fileno())
        os.replace(temporary, path)

    def paths(self, result_id):
        try:
            identifier = str(UUID(result_id))
        except (ValueError, TypeError, AttributeError):
            raise UploadError('RESULT_NOT_FOUND', '分析结果不存在', 404)
        return (self.pending / f'{identifier}.json',
                self.db.settings.resources_path / 'published' / f'{identifier}.json')

    def validated_content(self, row):
        """Revalidate the persisted draft against its immutable task candidates."""
        try:
            content = json.loads(row['content_json'])
            if content['video_id'] != row['video_id'] or content['model_status'] != 'ok' or content['schema_version'] != 1:
                raise ValueError('草稿视频或版本不匹配')
            segments, identifiers = [], set()
            def clock(ms):
                if type(ms) is not int or ms < 0:
                    raise ValueError('片段时间必须是非负整数毫秒')
                return f'{ms // 3600000:02}:{ms // 60000 % 60:02}:{ms // 1000 % 60:02}.{ms % 1000:03}'
            for segment in content['segments']:
                identifier = segment['draft_segment_id']
                if not isinstance(identifier, str) or not identifier or identifier in identifiers:
                    raise ValueError('草稿片段 ID 缺失或重复')
                identifiers.add(identifier)
                if segment['video_id'] != row['video_id']:
                    raise ValueError('片段视频不匹配')
                start, end = segment['start_ms'], segment['end_ms']
                start_clock, end_clock = clock(start), clock(end)
                if type(segment['duration_ms']) is not int or segment['duration_ms'] != end - start:
                    raise ValueError('片段时长不一致')
                segments.append({**{key: segment[key] for key in (
                    'title', 'summary', 'knowledge_points', 'teaching_roles', 'presentation_modes')},
                    'start_time': start_clock, 'end_time': end_clock})
            validate_answer(json.dumps({'status': 'ok', 'warnings': content['warnings'], 'segments': segments,
                            **({'video_knowledge_points': content['video_knowledge_points']} if 'video_knowledge_points' in content else {})}),
                            row['video_id'], row['duration_ms'], json.loads(row['input_snapshot_json']))
            return content
        except (ValueError, KeyError, TypeError, AnalysisFailure) as error:
            raise UploadError('INVALID_DRAFT', '草稿校验未通过，请检查时间、标签及片段结构，未发布', 409) from error

    def payload(self, row, content, user_id, published_at=None):
        now = published_at or utc_now()
        snapshot = json.loads(row['input_snapshot_json'])
        candidates = snapshot.get('knowledge_candidates', [])
        mapping = {p['name']: p['candidate_id'] for p in candidates}
        def point_ids(names):
            if len(mapping) != len(candidates) or any(name not in mapping for name in names):
                raise UploadError('INVALID_DRAFT','知识点不能唯一映射到任务冻结的候选 ID',409)
            return [mapping[name] for name in names]
        video_points = content.get('video_knowledge_points', [])
        segments = []
        for segment in content['segments']:
            segments.append({**{key: value for key, value in segment.items() if key != 'draft_segment_id'},
                             'segment_id': str(uuid5(NAMESPACE_URL, f"smart-learning/{row['result_id']}/{segment['draft_segment_id']}")),
                             'knowledge_point_ids': point_ids(segment['knowledge_points']),
                             'content_version': 1, 'published_at': now})
        return {'schema_version': 1, 'result_id': row['result_id'], 'video_id': row['video_id'],
                'video_title': row['title'], 'course_id': row['course_id'], 'duration_ms': row['duration_ms'],
                'content_version': 1, 'published_by': user_id, 'published_at': now,
                'video_knowledge_points': video_points, 'video_knowledge_point_ids': point_ids(video_points),
                'knowledge_point_source': snapshot.get('candidate_source'),
                'understanding_revision': row['revision'],
                'warnings': content['warnings'], 'segments': segments}

    def publish(self, result_id, user_id, revision):
        journal_path, output_path = self.paths(result_id)
        try:
            with FileLock(str(journal_path.with_suffix('.lock')), timeout=0):
                return self._publish(result_id, user_id, revision, journal_path, output_path)
        except Timeout:
            raise UploadError('PUBLICATION_BUSY', '该结果正在发布，请稍后刷新或恢复', 409)

    def _publish(self, result_id, user_id, revision, journal_path, output_path):
        with self.db.transaction() as connection:
            row = connection.execute('''SELECT r.*,v.title,v.course_id,v.duration_ms,t.status AS task_status,t.input_snapshot_json
                FROM video_results r JOIN videos v USING(video_id) JOIN analysis_tasks t ON t.task_id=r.task_id
                WHERE result_id=?''', (result_id,)).fetchone()
            if not row:
                raise UploadError('RESULT_NOT_FOUND', '分析结果不存在', 404)
            if row['revision'] != revision:
                raise UploadError('REVISION_CONFLICT', '草稿已变化，请刷新后重新核对', 409)
            if row['review_status'] == 'published':
                return self.receipt(row)
            if row['task_status'] != 'succeeded':
                raise UploadError('TASK_NOT_SUCCEEDED', '仅分析成功的草稿可发布', 409)
            if connection.execute("SELECT 1 FROM analysis_tasks WHERE video_id=? AND status IN ('queued','running')", (row['video_id'],)).fetchone():
                raise UploadError('TASK_ACTIVE', '该视频仍有分析任务，请等待完成后审核', 409)
            if connection.execute("SELECT 1 FROM video_results WHERE video_id=? AND result_id!=? AND review_status IN ('publishing','published')",
                                  (row['video_id'], result_id)).fetchone():
                raise UploadError('VIDEO_FROZEN', '该视频已有其他发布中或已发布结果', 409)
            if row['review_status'] == 'draft':
                content = self.validated_content(row)
                journal = {'result_id': result_id, 'revision': revision, 'payload': self.payload(row, content, user_id)}
                # Freeze exact approved content/IDs/reviewer before starting file publication.
                try:
                    self.atomic_write(journal_path, self.encode(journal))
                except OSError as error:
                    raise UploadError('PUBLICATION_STORAGE_ERROR', '无法保存发布恢复信息，仍保留为草稿，请检查磁盘后重试', 503) from error
                connection.execute("UPDATE video_results SET review_status='publishing',publish_error=NULL WHERE result_id=?", (result_id,))
        try:
            journal = json.loads(journal_path.read_text(encoding='utf-8'))
            if journal['result_id'] != result_id or journal['revision'] != revision:
                raise ValueError('Publication journal mismatch')
            expected = self.payload(row, self.validated_content(row), journal['payload']['published_by'], journal['payload']['published_at'])
            if 'video_knowledge_point_ids' not in journal['payload']:
                # Resume a journal frozen by the previous publisher without upgrading its contents.
                for field in ('video_knowledge_points','video_knowledge_point_ids','knowledge_point_source','understanding_revision'):
                    expected.pop(field, None)
                for segment in expected['segments']:
                    segment.pop('knowledge_point_ids', None)
            if journal['payload'] != expected:
                raise ValueError('Publication journal content differs from approved draft')
            data = self.encode(journal['payload'])
            digest = hashlib.sha256(data).hexdigest()
            if output_path.exists():
                if output_path.read_bytes() != data:
                    # A crash can occur after updating the journal timestamp but
                    # before replacing the still-unregistered file.
                    if hashlib.sha256(output_path.read_bytes()).hexdigest() != journal.get('previous_sha256'):
                        raise ValueError('Publication file mismatch')
                    self.atomic_write(output_path, data)
            else:
                self.atomic_write(output_path, data)
            self.register(result_id, revision, journal['payload'], output_path, digest)
        except Exception as error:
            with self.db.transaction() as connection:
                connection.execute("UPDATE video_results SET publish_error='发布未完成，请恢复发布；已有文件不会自动进入正式资源' WHERE result_id=? AND review_status='publishing'", (result_id,))
            raise UploadError('PUBLICATION_INCOMPLETE', '发布尚未完成，已保留恢复信息，请点击恢复发布', 503) from error
        with self.db.connection() as connection:
            return self.receipt(connection.execute('SELECT * FROM video_results WHERE result_id=?', (result_id,)).fetchone())

    def register(self, result_id, revision, payload, output_path, digest):
        with self.db.transaction() as connection:
            # Stamp the actual registration attempt, not the earlier review or
            # a failed attempt. File and DB share this timestamp; files remain
            # invisible until this transaction commits.
            now = utc_now()
            finalized = {**payload, 'published_at': now,
                         'segments': [{**segment, 'published_at': now} for segment in payload['segments']]}
            journal_path, _ = self.paths(result_id)
            journal = json.loads(journal_path.read_text(encoding='utf-8'))
            journal.update(payload=finalized, previous_sha256=digest)
            self.atomic_write(journal_path, self.encode(journal))
            data = self.encode(finalized)
            self.atomic_write(output_path, data)
            digest = hashlib.sha256(data).hexdigest()
            connection.execute('''UPDATE video_results SET review_status='published',published_json_path=?,published_sha256=?,
                published_revision=?,published_by=?,published_at=?,publish_error=NULL
                WHERE result_id=? AND review_status='publishing' AND revision=?''',
                (self.db.settings.relative_resource_path(output_path), digest, revision, payload['published_by'], now, result_id, revision))
            if connection.execute('SELECT changes()').fetchone()[0] != 1:
                raise ValueError('Publication state changed')

    @staticmethod
    def receipt(row):
        return {'resultId': row['result_id'], 'videoId': row['video_id'], 'reviewStatus': row['review_status'],
                'publishedRevision': row['published_revision'], 'publishedAt': row['published_at'],
                'publishedBy': row['published_by']}

    def read_published(self, result_id):
        _, path = self.paths(result_id)
        with self.db.connection() as connection:
            row = connection.execute("SELECT published_sha256 FROM video_results WHERE result_id=? AND review_status='published'", (result_id,)).fetchone()
        if not row:
            raise UploadError('PUBLICATION_NOT_FOUND', '正式资源不存在或尚未发布', 404)
        try:
            data = path.read_bytes()
            if hashlib.sha256(data).hexdigest() != row['published_sha256']:
                raise ValueError('Digest mismatch')
            return json.loads(data)
        except (OSError, ValueError):
            raise UploadError('PUBLICATION_UNAVAILABLE', '正式资源文件缺失或损坏，请检查存储', 503)
