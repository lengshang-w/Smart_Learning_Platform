"""Upload journal survives an unavailable DB; recovery never repeats a PUT."""
import hashlib
import json
import os
from pathlib import Path
import sqlite3
import time
from uuid import UUID, uuid4

from filelock import FileLock, Timeout

from ...core.database import utc_now
from .media import inspect_video


class UploadError(Exception):
    def __init__(self, code, message, status=400, **extra):
        self.code, self.message, self.status, self.extra = code, message, status, extra
        super().__init__(message)


class UploadService:
    def __init__(self, database, store, inspector=inspect_video, registration_attempts=3):
        self.db, self.store, self.inspector = database, store, inspector
        self.pending = database.settings.resources_path / 'pending'
        self.pending.mkdir(parents=True, exist_ok=True)
        self.registration_attempts = registration_attempts
        self.max_bytes = int(os.getenv('UPLOAD_MAX_BYTES', str(500 * 1024 * 1024)))

    def journal_path(self, upload_id):
        try:
            if str(UUID(upload_id)) != upload_id:
                raise ValueError()
        except (ValueError, TypeError, AttributeError):
            raise UploadError('INVALID_UPLOAD_ID', '无效的上传编号', 400)
        return self.pending / f'{upload_id}.json'

    def save(self, data):
        path = self.journal_path(data['upload_id'])
        temporary = path.with_suffix('.json.tmp')
        with temporary.open('w', encoding='utf-8') as stream:
            json.dump(data, stream, ensure_ascii=False, indent=2)
            stream.flush()
            os.fsync(stream.fileno())
        os.replace(temporary, path)

    def read(self, upload_id):
        try:
            return json.loads(self.journal_path(upload_id).read_text(encoding='utf-8'))
        except FileNotFoundError:
            raise UploadError('UPLOAD_NOT_FOUND', '未找到上传登记', 404)

    def journals(self):
        return [json.loads(path.read_text(encoding='utf-8')) for path in sorted(self.pending.glob('*.json'))]

    def lock(self, sha256):
        # OS-backed locking works across processes and is released after a crash.
        return FileLock(str(self.pending / f'{sha256}.lock'), timeout=2)

    def duplicate(self, sha256):
        with self.db.connection() as connection:
            return connection.execute('SELECT video_id, title FROM videos WHERE file_sha256=? LIMIT 1', (sha256,)).fetchone()

    def register_once(self, data):
        with self.db.transaction() as connection:
            existing = connection.execute(
                'SELECT * FROM videos WHERE video_id=? OR (oss_bucket=? AND oss_object_key=?)',
                (data['video_id'], data['oss_bucket'], data['oss_object_key']),
            ).fetchone()
            if existing:
                if any(existing[name] != data[name] for name in ('video_id', 'oss_bucket', 'oss_object_key', 'file_sha256', 'size_bytes')):
                    raise UploadError('REGISTRATION_CONFLICT', '对象与已有登记不一致，请人工核查', 409)
                return
            other = connection.execute('SELECT video_id FROM videos WHERE file_sha256=?', (data['file_sha256'],)).fetchone()
            if other:
                raise UploadError('REGISTRATION_CONFLICT', '相同文件已由其他视频登记，保留待登记信息供核查', 409)
            names = ('video_id', 'title', 'course_id', 'oss_bucket', 'oss_object_key', 'file_sha256', 'size_bytes',
                     'duration_ms', 'media_info_json', 'uploaded_by', 'created_at', 'updated_at', 'original_filename')
            connection.execute(f"INSERT INTO videos ({','.join(names)}) VALUES ({','.join('?' for _ in names)})",
                               tuple(data.get(name) for name in names))

    def register(self, data):
        for attempt in range(self.registration_attempts):
            try:
                self.register_once(data)
                data['state'], data['error_code'] = 'registered', None
                self.save(data)
                return self.response(data)
            except sqlite3.Error:
                if attempt + 1 < self.registration_attempts:
                    time.sleep(0.1 * (attempt + 1))
        data['state'], data['error_code'] = 'pending_registration', 'DATABASE_REGISTRATION_FAILED'
        self.save(data)
        raise UploadError('PENDING_REGISTRATION', 'OSS 已保存，数据库登记暂未完成。请恢复登记，无需重新上传。', 503, uploadId=data['upload_id'])

    def response(self, data):
        payload = {'videoId': data['video_id'], 'title': data['title'], 'durationMs': data['duration_ms'],
                   'sizeBytes': data['size_bytes'], 'uploadId': data['upload_id'], 'state': 'registered'}
        try:
            payload.update(self.store.sign(data['oss_bucket'], data['oss_object_key']))
        except Exception:
            payload['urlError'] = '视频已保存，暂时无法获取签名地址，可单独重试获取。'
        return payload

    def upload(self, source, filename, title, user_id):
        if not filename or Path(filename).suffix.lower() != '.mp4':
            raise UploadError('INVALID_FILE', '请选择 MP4 视频')
        title = (title or Path(filename).stem).strip()
        if not title or len(title) > 200:
            raise UploadError('INVALID_TITLE', '视频名称须为 1—200 字')
        upload_id = str(uuid4())
        local = self.pending / f'{upload_id}.source'
        try:
            digest, size = hashlib.sha256(), 0
            with local.open('wb') as output:
                while chunk := source.read(1024 * 1024):
                    size += len(chunk)
                    if size > self.max_bytes:
                        raise UploadError('FILE_TOO_LARGE', '视频超过上传大小上限', 413)
                    digest.update(chunk)
                    output.write(chunk)
            if not size:
                raise UploadError('INVALID_FILE', '视频文件为空')
            sha = digest.hexdigest()
            with self.lock(sha):
                existing = self.duplicate(sha)
                if existing:
                    raise UploadError('DUPLICATE_FILE', '该文件已存在，本次未重复上传。', 409,
                                      videoId=existing['video_id'], title=existing['title'])
                for item in self.journals():
                    if item['file_sha256'] == sha and item['state'] not in ('registered', 'abandoned'):
                        raise UploadError('PENDING_UPLOAD_EXISTS', '该文件已有待处理上传，请先恢复登记或明确放弃。', 409, uploadId=item['upload_id'])
                try:
                    media = self.inspector(local)
                except ValueError as error:
                    raise UploadError('INVALID_MEDIA', str(error)) from error
                # Credential/config check before creating an in-flight journal.
                if hasattr(self.store, 'client'):
                    try:
                        self.store.client()
                    except ValueError as error:
                        raise UploadError('OSS_NOT_CONFIGURED', str(error), 503) from error
                now = utc_now()
                data = dict(upload_id=upload_id, video_id=str(uuid4()), title=title, course_id=None,
                            oss_bucket=self.store.bucket, oss_object_key=f'{self.store.prefix}{upload_id}.mp4',
                            file_sha256=sha, size_bytes=size, duration_ms=media['duration_ms'],
                            original_filename=Path(filename.replace('\\', '/')).name,
                            media_info_json=json.dumps(media['media_info'], ensure_ascii=False), uploaded_by=user_id,
                            created_at=now, updated_at=now, state='uploading', error_code=None)
                self.save(data)  # Durable intent exists BEFORE any OSS side effect.
                try:
                    self.store.put(local, data['oss_object_key'], upload_id, sha)
                except Exception:
                    data['error_code'] = 'OSS_UPLOAD_UNCONFIRMED'
                    self.save(data)
                    raise UploadError('OSS_UPLOAD_UNCONFIRMED', 'OSS 上传失败或结果未确认，保留上传登记。请先检查恢复，不自动重复上传。', 502, uploadId=upload_id)
                data['state'] = 'pending_registration'
                self.save(data)
                return self.register(data)
        except Timeout:
            raise UploadError('UPLOAD_BUSY', '相同文件正在处理，请稍后重试', 409)
        finally:
            local.unlink(missing_ok=True)

    def recover(self, upload_id):
        data = self.read(upload_id)
        with self.lock(data['file_sha256']):
            data = self.read(upload_id)
            if data['state'] == 'abandoned':
                raise UploadError('UPLOAD_ABANDONED', '此上传已明确放弃', 409)
            try:
                matches = self.store.matches(data)
            except Exception:
                raise UploadError('OSS_CHECK_FAILED', '暂时无法核实 OSS 对象，未重新上传或删除，请稍后重试。', 503)
            if not matches:
                raise UploadError('OBJECT_NOT_CONFIRMED', '未确认 OSS 对象存在且属于本次上传；未登记、未删除或重新上传。', 409)
            return self.register(data)

    def abandon(self, upload_id):
        data = self.read(upload_id)
        with self.lock(data['file_sha256']):
            data = self.read(upload_id)
            # A failing DB check aborts cleanup. Never delete a registered/reused object.
            with self.db.connection() as connection:
                existing = connection.execute('SELECT 1 FROM videos WHERE video_id=? OR (oss_bucket=? AND oss_object_key=?)',
                                              (data['video_id'], data['oss_bucket'], data['oss_object_key'])).fetchone()
                if existing or data['state'] == 'registered':
                    raise UploadError('ALREADY_REGISTERED', '视频已登记，不能按待登记上传清理', 409)
                if data['state'] == 'abandoned':
                    return {'state': 'abandoned', 'uploadId': upload_id}
            try:
                if self.store.matches(data):
                    self.store.delete(data)
            except Exception:
                raise UploadError('CLEANUP_UNCONFIRMED', '未能确认清理完成，保留待处理登记，请稍后重试。', 503)
            data['state'], data['error_code'] = 'abandoned', None
            self.save(data)
            return {'state': 'abandoned', 'uploadId': upload_id}
