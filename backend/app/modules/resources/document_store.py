"""Local PDF persistence, with read compatibility for documents already in OSS."""
import base64
from datetime import datetime, timezone
import hashlib
import hmac
import json
import os
from pathlib import Path
import secrets
import shutil
import time
from uuid import uuid4

from .oss import OssStore
from .uploads import UploadError

LOCAL_BUCKET = '__local_documents__'


class DocumentStore:
    def __init__(self, database):
        self.cloud = OssStore()
        self.mode = os.getenv('DOCUMENT_STORAGE', 'local').strip().lower()
        if self.mode not in ('local', 'oss'):
            raise ValueError('DOCUMENT_STORAGE 必须为 local 或 oss')
        self.bucket = LOCAL_BUCKET if self.mode == 'local' else self.cloud.bucket
        self.root = database.settings.resources_path / 'document-files'
        self.root.mkdir(parents=True, exist_ok=True)
        self.secret = secrets.token_bytes(32)

    def client(self):
        if self.mode == 'oss':
            return self.cloud.client()

    def _path(self, key):
        path = (self.root / key).resolve()
        if not path.is_relative_to(self.root.resolve()) or path == self.root.resolve():
            raise ValueError('Invalid document object key')
        return path

    def put_document(self, source, key, upload_id, sha256):
        if self.mode == 'oss':
            self.cloud.client()
            return self.cloud.put_document(source, key, upload_id, sha256)
        target = self._path(key)
        target.parent.mkdir(parents=True, exist_ok=True)
        if target.exists():
            raise FileExistsError('Document already saved')
        temporary = target.with_suffix('.' + uuid4().hex + '.part')
        try:
            shutil.copyfile(source, temporary)
            metadata = target.with_suffix('.meta.json')
            metadata.write_text(json.dumps({'upload_id': upload_id, 'sha256': sha256}), encoding='utf-8')
            os.replace(temporary, target)
        finally:
            temporary.unlink(missing_ok=True)

    def matches(self, manifest):
        if manifest['oss_bucket'] != LOCAL_BUCKET:
            return self.cloud.matches(manifest)
        path = self._path(manifest['oss_object_key'])
        if not path.exists():
            return False
        metadata = json.loads(path.with_suffix('.meta.json').read_text(encoding='utf-8'))
        return (path.stat().st_size == manifest['size_bytes']
                and metadata == {'upload_id': manifest['upload_id'], 'sha256': manifest['file_sha256']}
                and hashlib.sha256(path.read_bytes()).hexdigest() == manifest['file_sha256'])

    def download_document(self, bucket, key, path):
        if bucket != LOCAL_BUCKET:
            return self.cloud.download_document(bucket, key, path)
        shutil.copyfile(self._path(key), path)

    def sign_document(self, bucket, key, filename):
        if bucket != LOCAL_BUCKET:
            return self.cloud.sign_document(bucket, key, filename)
        if not self._path(key).is_file():
            raise FileNotFoundError('Document missing')
        expires = int(time.time()) + self.cloud.ttl
        payload = base64.urlsafe_b64encode(json.dumps(
            {'key': key, 'filename': filename, 'expires': expires}, ensure_ascii=False).encode()).decode().rstrip('=')
        signature = hmac.new(self.secret, payload.encode(), hashlib.sha256).hexdigest()
        return {'downloadUrl': '/api/resources/documents/local-file?token=' + payload + '.' + signature,
                'expiresAt': datetime.fromtimestamp(expires, timezone.utc).isoformat()}

    def resolve_download(self, token):
        try:
            payload, signature = token.rsplit('.', 1)
            expected = hmac.new(self.secret, payload.encode(), hashlib.sha256).hexdigest()
            if not hmac.compare_digest(expected, signature):
                raise ValueError()
            data = json.loads(base64.urlsafe_b64decode(payload + '=' * (-len(payload) % 4)))
            if data['expires'] <= time.time():
                raise ValueError()
            path = self._path(data['key'])
            if not path.is_file():
                raise ValueError()
            return path, Path(data['filename']).name
        except (ValueError, KeyError, TypeError):
            raise UploadError('DOWNLOAD_EXPIRED', '下载链接无效或已过期，请重新获取', 403) from None

    def delete(self, manifest):
        if manifest['oss_bucket'] != LOCAL_BUCKET:
            return self.cloud.delete(manifest)
        path = self._path(manifest['oss_object_key'])
        path.unlink(missing_ok=True)
        path.with_suffix('.meta.json').unlink(missing_ok=True)
