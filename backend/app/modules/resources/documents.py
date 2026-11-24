"""Formal PDF resources; upload recovery reuses the durable upload journal."""
import hashlib
import os
from pathlib import Path
from uuid import UUID, uuid4

from filelock import Timeout
from pypdf import PdfReader

from ...core.database import utc_now
from .uploads import UploadService, UploadError
from .oss import service_error
from ..teaching.errors import TeachingError


def inspect_pdf(path):
    try:
        with path.open('rb') as stream:
            if stream.read(5) != b'%PDF-':
                raise ValueError('文件内容不是 PDF')
            reader = PdfReader(stream)
            if reader.is_encrypted:
                raise ValueError('暂不支持加密 PDF，请先解除加密')
            if not len(reader.pages):
                raise ValueError('PDF 至少需要一页')
            for page in reader.pages:
                _ = page.mediabox
    except Exception as error:
        raise UploadError('INVALID_PDF', 'PDF 无效、已加密或无法读取，请检查文件') from error


class DocumentService(UploadService):
    def __init__(self, database, store, registration_attempts=3):
        super().__init__(database, store, registration_attempts=registration_attempts)
        self.pending = database.settings.resources_path / 'pending-documents'
        self.pending.mkdir(parents=True, exist_ok=True)
        self.max_bytes = int(os.getenv('DOCUMENT_UPLOAD_MAX_BYTES', str(50 * 1024 * 1024)))
        self.prefix = os.getenv('OSS_DOCUMENT_PREFIX', 'documents/').strip('/') + '/'

    @property
    def teaching(self):
        from ..teaching.service import TeachingService
        return TeachingService(self.db)

    def teacher(self, c, user_id):
        if not c.execute("SELECT 1 FROM users WHERE user_id=? AND role='teacher' AND status='active'", (user_id,)).fetchone():
            raise UploadError('TEACHER_REQUIRED', '仅有效教师可操作文档', 403)

    def check_target(self, c, section_id, category_id, user_id):
        target = self.teaching.section_upload_target(c, section_id)
        self.teaching._editable(c, target['courseId'], user_id)
        if target['categoryId'] != category_id:
            raise TeachingError('RESOURCE_CATEGORY_MISMATCH', '文档与小节必须属于同一类别', 409)
        return target

    def upload(self, source, filename, title, user_id, category_id, pending_section_id=None, upload_id=None):
        with self.db.connection() as c:
            self.teacher(c, user_id)
            if not c.execute('SELECT 1 FROM course_categories WHERE category_id=?', (category_id,)).fetchone():
                raise UploadError('CATEGORY_NOT_FOUND', '请选择有效的课程类别', 404)
            if pending_section_id:
                self.check_target(c, pending_section_id, category_id, user_id)
        filename = Path((filename or '').replace('\\', '/')).name
        if not filename or len(filename)>255 or Path(filename).suffix.lower() != '.pdf':
            raise UploadError('INVALID_FILE', '请选择文件名不超过 255 字的 PDF')
        title = (title or Path(filename).stem).strip()
        if not 1 <= len(title) <= 200:
            raise UploadError('INVALID_TITLE', '文档标题须为 1—200 字')
        upload_id = upload_id or str(uuid4())
        self.journal_path(upload_id)  # Canonical UUID before constructing paths.
        local = self.pending / f'{uuid4()}.source'
        try:
            digest, size = hashlib.sha256(), 0
            with local.open('wb') as out:
                while chunk := source.read(1024 * 1024):
                    size += len(chunk)
                    if size > self.max_bytes:
                        raise UploadError('FILE_TOO_LARGE', '文档超过上传大小上限', 413)
                    digest.update(chunk)
                    out.write(chunk)
            if not size:
                raise UploadError('INVALID_PDF', '文档文件为空')
            sha = digest.hexdigest()
            with self.lock(upload_id):
                if self.journal_path(upload_id).exists():
                    data = self.read(upload_id)
                    self.check_journal_access(data, user_id, category_id)
                    if any(data[k] != v for k,v in dict(file_sha256=sha,category_id=category_id,
                            uploaded_by=user_id,title=title,original_filename=filename,
                            pending_section_id=pending_section_id).items()):
                        raise UploadError('UPLOAD_CONFLICT', '同一上传编号对应的内容或目标不同', 409)
                    if data['state'] == 'registered':
                        return self.response(data)
                    raise UploadError('PENDING_UPLOAD_EXISTS', '请恢复原上传登记，无需重新上传', 409, uploadId=upload_id)
                inspect_pdf(local)
                if hasattr(self.store, 'client'):
                    try:
                        self.store.client()
                    except ValueError as error:
                        raise UploadError('OSS_NOT_CONFIGURED', str(error), 503) from error
                now = utc_now()
                data = dict(upload_id=upload_id, document_id=upload_id, title=title, category_id=category_id,
                            pending_section_id=pending_section_id, original_filename=filename,
                            oss_bucket=self.store.bucket, oss_object_key=f'{self.prefix}{upload_id}.pdf',
                            file_sha256=sha, size_bytes=size, uploaded_by=user_id,
                            created_at=now, updated_at=now, state='uploading', error_code=None)
                self.save(data)
                try:
                    self.store.put_document(local, data['oss_object_key'], upload_id, sha)
                except Exception as error:
                    detail = service_error(error)
                    denied = detail is not None and detail.status_code == 403
                    data['error_code'] = 'OSS_ACCESS_DENIED' if denied else 'OSS_UPLOAD_UNCONFIRMED'
                    self.save(data)
                    if denied:
                        raise UploadError('OSS_ACCESS_DENIED', 'OSS 拒绝上传文档，请检查后端凭证对文档目录的 oss:PutObject 权限；恢复登记还需要 oss:GetObject 权限', 503, uploadId=upload_id) from error
                    raise UploadError('OSS_UPLOAD_UNCONFIRMED', 'OSS 上传结果未确认，请恢复登记，勿重复上传', 502, uploadId=upload_id) from error
                data['state'] = 'pending_registration'
                self.save(data)
                return self.register(data)
        except Timeout as error:
            raise UploadError('UPLOAD_BUSY', '该上传正在处理，请稍后重试', 409) from error
        finally:
            local.unlink(missing_ok=True)

    def register_once(self, data):
        with self.db.transaction() as c:
            self.teacher(c, data['uploaded_by'])
            old = c.execute('SELECT * FROM documents WHERE document_id=? OR (oss_bucket=? AND oss_object_key=?)',
                            (data['document_id'], data['oss_bucket'], data['oss_object_key'])).fetchone()
            if old:
                keys = ('document_id','category_id','uploaded_by','title','original_filename',
                        'oss_bucket','oss_object_key','file_sha256','size_bytes')
                if any(old[k] != data[k] for k in keys):
                    raise UploadError('REGISTRATION_CONFLICT', '对象与正式文档登记不一致', 409)
                return
            keys = ('document_id','category_id','uploaded_by','title','original_filename','oss_bucket',
                    'oss_object_key','file_sha256','size_bytes','pending_section_id','created_at','updated_at')
            c.execute(f"INSERT INTO documents ({','.join(keys)}) VALUES ({','.join('?' for _ in keys)})", tuple(data[k] for k in keys))

    @staticmethod
    def summary(row):
        return {key:row[col] for key,col in dict(documentId='document_id',categoryId='category_id',
            title='title',originalFilename='original_filename',sizeBytes='size_bytes',uploadedBy='uploaded_by',
            createdAt='created_at',pendingSectionId='pending_section_id').items()}

    def response(self, data):
        result = {**self.summary(data), 'uploadId':data['upload_id'], 'state':'registered'}
        try:
            result['boundTarget'] = self.finish_binding(data['document_id'])
        except TeachingError as error:
            result.update(bindingError=error.message, bindingErrorCode=error.code)
        with self.db.connection() as c:
            row = c.execute('SELECT pending_section_id FROM documents WHERE document_id=?', (data['document_id'],)).fetchone()
        result['pendingSectionId'] = row['pending_section_id']
        return result

    def finish_binding(self, document_id, user_id=None):
        with self.db.transaction() as c:
            doc = self.get(c, document_id)
            if user_id is not None and user_id != doc['uploaded_by']:
                raise UploadError('BINDING_FORBIDDEN', '仅上传教师可重试原小节绑定', 403)
            if doc['pending_section_id'] is None:
                return None
            target = self.check_target(c, doc['pending_section_id'], doc['category_id'], doc['uploaded_by'])
            exists = c.execute('SELECT 1 FROM section_documents WHERE section_id=? AND document_id=?',
                               (doc['pending_section_id'],document_id)).fetchone()
            if not exists:
                c.execute('''INSERT INTO section_documents SELECT ?,?,coalesce(max(sort_order),0)+1
                    FROM section_documents WHERE section_id=?''', (doc['pending_section_id'],document_id,doc['pending_section_id']))
                self.bump(c, doc['pending_section_id'])
            c.execute('UPDATE documents SET pending_section_id=NULL,updated_at=? WHERE document_id=?', (utc_now(),document_id))
            return target

    @staticmethod
    def bump(c, section_id):
        c.execute('''UPDATE sections SET revision=CASE WHEN revision>0 THEN revision+1 ELSE 0 END,
            updated_at=? WHERE section_id=?''', (utc_now(),section_id))

    @staticmethod
    def get(c, document_id):
        row = c.execute('SELECT * FROM documents WHERE document_id=?', (document_id,)).fetchone()
        if not row:
            raise UploadError('DOCUMENT_NOT_FOUND', '文档不存在', 404)
        return row

    def bind(self, section_id, document_ids, user_id):
        if len(document_ids)!=len(set(document_ids)):
            raise UploadError('DUPLICATE_DOCUMENT', '同一小节不能重复绑定同一文档', 409)
        with self.db.transaction() as c:
            target = self.teaching.section_upload_target(c, section_id)
            self.check_target(c, section_id, target['categoryId'], user_id)
            for doc_id in document_ids:
                if self.get(c,doc_id)['category_id'] != target['categoryId']:
                    raise UploadError('RESOURCE_CATEGORY_MISMATCH', '文档与课程类别不一致', 409)
            old = [r[0] for r in c.execute('SELECT document_id FROM section_documents WHERE section_id=? ORDER BY sort_order,document_id', (section_id,))]
            if old != document_ids:
                c.execute('DELETE FROM section_documents WHERE section_id=?', (section_id,))
                c.executemany('INSERT INTO section_documents VALUES (?,?,?)',[(section_id,d,i) for i,d in enumerate(document_ids,1)])
                self.bump(c,section_id)
        return {'sectionId':section_id,'documentIds':document_ids}

    def cancel_target(self, document_id, user_id):
        with self.db.transaction() as c:
            doc = self.get(c,document_id)
            if doc['uploaded_by'] != user_id:
                raise UploadError('BINDING_FORBIDDEN', '仅上传教师可取消待绑定目标', 403)
            c.execute('UPDATE documents SET pending_section_id=NULL,updated_at=? WHERE document_id=?', (utc_now(),document_id))
        return {'documentId':document_id,'pendingSectionId':None}

    def abandon(self, upload_id, *, user_id=None, category_id=None):
        data = self.read(upload_id)
        with self.lock(upload_id):
            data = self.read(upload_id)
            self.check_journal_access(data,user_id,category_id)
            with self.db.connection() as c:
                if data['state']=='registered' or c.execute('SELECT 1 FROM documents WHERE document_id=? OR (oss_bucket=? AND oss_object_key=?)',
                        (data['document_id'],data['oss_bucket'],data['oss_object_key'])).fetchone():
                    raise UploadError('ALREADY_REGISTERED', '正式文档不能按待登记上传清理', 409)
            if data['state']=='abandoned':
                return {'state':'abandoned','uploadId':upload_id}
            try:
                if self.store.matches(data):
                    self.store.delete(data)
            except Exception as error:
                raise UploadError('CLEANUP_UNCONFIRMED', '未能确认清理完成，请稍后重试', 503) from error
            data.update(state='abandoned',error_code=None)
            self.save(data)
            return {'state':'abandoned','uploadId':upload_id}

    def recover(self, upload_id, *, user_id=None, category_id=None):
        with self.lock(upload_id):
            data = self.read(upload_id)
            self.check_journal_access(data,user_id,category_id)
            if data['state']=='registered':
                return self.response(data)
            if data['state']=='abandoned':
                raise UploadError('UPLOAD_ABANDONED', '此上传已放弃', 409)
            try:
                matches = self.store.matches(data)
            except Exception as error:
                detail = service_error(error)
                if detail is not None and detail.status_code == 403:
                    raise UploadError('OSS_ACCESS_DENIED', 'OSS 拒绝读取文档，请检查后端凭证对文档目录的 oss:GetObject 权限', 503) from error
                raise UploadError('OSS_CHECK_FAILED', '暂时无法核实 OSS 对象，请稍后重试', 503) from error
            if not matches:
                raise UploadError('OBJECT_NOT_CONFIRMED', '未找到可恢复的匹配对象，请先放弃此次上传，再重新选择文件上传', 409)
            return self.register(data)

    def download(self, document_id, user, course_id=None, section_id=None):
        with self.db.connection() as c:
            c.execute('BEGIN')
            doc = self.get(c,document_id)
            if user['role']=='student':
                allowed = c.execute('''SELECT 1 FROM section_documents sd JOIN sections s USING(section_id)
                    JOIN courses co ON co.course_id=s.course_id JOIN course_memberships m ON m.course_id=co.course_id
                    WHERE sd.document_id=? AND sd.section_id=? AND co.course_id=? AND co.status='published'
                    AND m.student_id=? AND m.status='active' AND co.category_id=?''',
                    (document_id,section_id,course_id,user['id'],doc['category_id'])).fetchone()
                if not allowed:
                    raise UploadError('DOCUMENT_FORBIDDEN', '当前课程小节不可下载此文档', 403)
            elif user['role']!='teacher':
                raise UploadError('DOCUMENT_FORBIDDEN', '仅教师或有效课程学生可下载', 403)
        try:
            signed = self.store.sign_document(doc['oss_bucket'],doc['oss_object_key'],doc['original_filename'])
        except Exception as error:
            raise UploadError('URL_UNAVAILABLE', '暂时无法获取下载地址，请检查 OSS 配置及权限', 503) from error
        return {'documentId':document_id,'originalFilename':doc['original_filename'],**signed}

    def cache_pdf(self, document_id):
        """Trusted D/server entry point. No model calls or knowledge state changes."""
        try:
            if str(UUID(document_id)) != document_id:
                raise ValueError()
        except (ValueError,TypeError,AttributeError) as error:
            raise UploadError('INVALID_DOCUMENT_ID', '无效的文档编号', 422) from error
        with self.db.connection() as c:
            doc = self.get(c,document_id)
        folder = self.db.settings.repository_root / 'lxh_code/mycode'
        folder.mkdir(parents=True,exist_ok=True)
        path = folder / f'{document_id}.pdf'
        def matches(candidate):
            return candidate.is_file() and candidate.stat().st_size==doc['size_bytes'] and hashlib.sha256(candidate.read_bytes()).hexdigest()==doc['file_sha256']
        with self.lock('cache-'+document_id):
            if matches(path):
                return path
            temporary = folder / f'.{document_id}.{uuid4()}.part'
            try:
                self.store.download_document(doc['oss_bucket'],doc['oss_object_key'],temporary)
                if not matches(temporary):
                    raise UploadError('PDF_INTEGRITY_FAILED', 'OSS PDF 大小或哈希与登记不一致', 409)
                inspect_pdf(temporary)
                os.replace(temporary,path)
            finally:
                temporary.unlink(missing_ok=True)
        return path
