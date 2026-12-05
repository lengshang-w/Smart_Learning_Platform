import io
import os
from pathlib import Path
import socket
import sqlite3
import tempfile
import threading
import time
from types import SimpleNamespace as NS
import unittest
from unittest.mock import patch
from uuid import uuid4
from urllib.parse import parse_qs, urlsplit
from contextlib import asynccontextmanager

import httpx
import alibabacloud_oss_v2 as oss
from pypdf import PdfWriter

from backend.app.core.auth import AuthService
from backend.app.core.config import Settings
from backend.app.core.database import Database
from backend.app.core.database import MIGRATIONS_PATH
from backend.app.modules.resources.documents import DocumentService
from backend.app.modules.resources.uploads import UploadError
from backend.app.modules.resources.oss import OssStore
from backend.app.modules.teaching.service import TeachingService
from backend.app.modules.teaching.errors import TeachingError
from backend.app.modules.student.quiz_unlock import section_evidence
from backend.app.modules.student.resource_catalog import catalog
from test_teaching import seed_video


def pdf_bytes(encrypted=False):
    out=io.BytesIO(); writer=PdfWriter(); writer.add_blank_page(width=100,height=100)
    if encrypted: writer.encrypt('password')
    writer.write(out)
    return out.getvalue()


def sdk_failure(status, code='AccessDenied'):
    return oss.exceptions.OperationError(name='ObjectOperation',error=oss.exceptions.ServiceError(
        status_code=status,code=code,request_id='test-request',message='private detail',
        ec='test-code',timestamp='test-time',request_target='test-target'))


class PdfStore:
    bucket='test-bucket'

    def __init__(self):
        self.objects={}; self.puts=0; self.downloads=0; self.fail_after_put=False; self.corrupt=False; self.on_put=None

    def put_document(self,path,key,upload_id,sha256):
        self.puts+=1
        self.objects[key]=(Path(path).read_bytes(),upload_id,sha256)
        if self.on_put: self.on_put()
        if self.fail_after_put: raise TimeoutError('unknown result')

    def matches(self,data):
        value=self.objects.get(data['oss_object_key'])
        return bool(value) and (len(value[0]),value[1],value[2])==(data['size_bytes'],data['upload_id'],data['file_sha256'])

    def delete(self,data):
        del self.objects[data['oss_object_key']]

    def sign_document(self,bucket,key,filename):
        return {'downloadUrl':f'https://example.invalid/{key}','expiresAt':'2030-01-01T00:00:00Z'}

    def download_document(self,bucket,key,path):
        self.downloads+=1
        Path(path).write_bytes(b'corrupt' if self.corrupt else self.objects[key][0])


def setup_course(db):
    teaching=TeachingService(db)
    course=teaching.create_course(NS(name='文档测试',category_id='linear-algebra-test'),'demo-teacher')['courseId']
    chapter=teaching.create_chapter(course,NS(title='章',sort_order=1),'demo-teacher')['chapterId']
    section=teaching.create_section(course,NS(chapter_id=chapter,title='小节',sort_order=1),'demo-teacher')['sectionId']
    return teaching,course,section


class DocumentTests(unittest.TestCase):
    def setUp(self):
        temp=tempfile.TemporaryDirectory(); self.addCleanup(temp.cleanup)
        root=Path(temp.name); self.db=Database(Settings(root,root/'test.sqlite3'))
        self.db.initialize(); AuthService(self.db).initialize()
        self.store=PdfStore(); self.service=DocumentService(self.db,self.store)
        self.teaching,self.course,self.section=setup_course(self.db)
        self.teacher='demo-teacher'; self.category='linear-algebra-test'

    def upload(self,section=None,**kwargs):
        return self.service.upload(io.BytesIO(pdf_bytes()),'原始.pdf','文档',self.teacher,self.category,section,**kwargs)

    def test_standalone_and_section_uploads_allow_same_content_and_name(self):
        standalone=self.upload(); bound=self.upload(self.section)
        self.assertIsNone(standalone['boundTarget'])
        self.assertEqual(bound['boundTarget']['sectionId'],self.section)
        self.assertIsNone(bound['pendingSectionId'])
        with self.db.connection() as c:
            self.assertEqual(c.execute('SELECT count(*) FROM documents').fetchone()[0],2)
            self.assertEqual(c.execute('SELECT count(*) FROM section_documents').fetchone()[0],1)
            self.assertEqual(c.execute('SELECT count(*) FROM learning_events').fetchone()[0],0)
            self.assertTrue(section_evidence(c,'demo-student',self.course,self.section)['unlocked'])
        tree=self.teaching.get_course_tree(self.course,self.teacher)
        self.assertEqual(tree['chapters'][0]['sections'][0]['documents'][0]['originalFilename'],'原始.pdf')

    def test_rejects_fake_empty_encrypted_and_oversize_pdf_before_oss(self):
        for content in [b'%PDF-1.7\ninvalid',b'',pdf_bytes(True),b'not pdf']:
            with self.subTest(content=content[:15]),self.assertRaises(UploadError):
                self.service.upload(io.BytesIO(content),'fake.pdf','x',self.teacher,self.category)
        self.service.max_bytes=1
        with self.assertRaises(UploadError) as e:self.upload()
        self.assertEqual(e.exception.status,413)
        self.assertEqual(self.store.puts,0)

    def test_upload_id_retry_does_not_upload_or_bind_again(self):
        key=str(uuid4()); first=self.upload(self.section,upload_id=key)
        self.teaching.publish_course(self.course,self.teacher)
        self.teaching.unpublish_course(self.course,self.teacher)
        # A successful request can be replayed without changing revision.
        second=self.upload(self.section,upload_id=key)
        self.assertEqual(first['documentId'],second['documentId'])
        self.assertEqual(self.store.puts,1)
        with self.assertRaises(UploadError):
            self.service.upload(io.BytesIO(pdf_bytes()),'原始.pdf','changed',self.teacher,self.category,upload_id=key)

    def test_oss_unknown_result_recovery_and_registration_retry(self):
        self.store.fail_after_put=True
        with self.assertRaises(UploadError) as e:self.upload(self.section)
        key=e.exception.extra['uploadId']
        result=self.service.recover(key,user_id=self.teacher)
        self.assertEqual(result['boundTarget']['sectionId'],self.section)
        self.assertEqual(self.store.puts,1)
        with self.assertRaises(UploadError):self.service.abandon(key,user_id=self.teacher)

    def test_database_failure_keeps_recoverable_journal(self):
        with patch.object(self.service,'register_once',side_effect=sqlite3.OperationalError('busy')):
            with self.assertRaises(UploadError) as e:self.upload()
        key=e.exception.extra['uploadId']
        self.assertEqual(self.service.read(key)['state'],'pending_registration')
        self.service.recover(key,user_id=self.teacher)
        self.assertEqual(self.store.puts,1)

    def test_binding_failure_preserves_formal_document_and_retry(self):
        self.store.on_put=lambda:self.teaching.publish_course(self.course,self.teacher)
        result=self.upload(self.section)
        self.assertEqual(result['bindingErrorCode'],'COURSE_PUBLISHED')
        self.assertEqual(result['pendingSectionId'],self.section)
        with self.assertRaises(UploadError):self.service.finish_binding(result['documentId'],'other-teacher')
        self.teaching.unpublish_course(self.course,self.teacher)
        self.service.finish_binding(result['documentId'],self.teacher)
        self.assertIsNone(self.service.finish_binding(result['documentId'],self.teacher))

    def test_bind_order_version_noop_and_unbinding(self):
        first=self.upload()['documentId']; second=self.upload()['documentId']
        self.service.bind(self.section,[first,second],self.teacher)
        v1=self.teaching.publish_course(self.course,self.teacher)['publishedVersion']
        with self.assertRaises(TeachingError):self.service.bind(self.section,[],self.teacher)
        self.teaching.unpublish_course(self.course,self.teacher)
        self.service.bind(self.section,[first,second],self.teacher)
        self.assertEqual(self.teaching.publish_course(self.course,self.teacher)['publishedVersion'],v1)
        self.teaching.unpublish_course(self.course,self.teacher)
        self.service.bind(self.section,[second,first],self.teacher)
        self.assertEqual(self.teaching.publish_course(self.course,self.teacher)['publishedVersion'],v1+1)
        self.teaching.unpublish_course(self.course,self.teacher)
        self.service.bind(self.section,[],self.teacher)
        with self.db.connection() as c:self.assertEqual(c.execute('SELECT count(*) FROM documents').fetchone()[0],2)

    def test_cross_category_and_foreign_course_binding_are_rejected(self):
        document=self.upload()['documentId']
        with self.assertRaises(TeachingError):self.service.bind(self.section,[document],'foreign-teacher')
        with self.assertRaises(UploadError):self.service.bind(self.section,[document,document],self.teacher)
        other=self.teaching.create_category('另一类别',self.teacher)['categoryId']
        foreign=self.service.upload(io.BytesIO(pdf_bytes()),'x.pdf','x',self.teacher,other)['documentId']
        with self.assertRaises(UploadError):self.service.bind(self.section,[foreign],self.teacher)

    def test_student_requires_current_membership_publication_and_exact_binding(self):
        doc=self.upload(self.section)['documentId']; student={'id':'demo-student','role':'student'}
        with self.assertRaises(UploadError):self.service.download(doc,student,self.course,self.section)
        self.teaching.publish_course(self.course,self.teacher)
        with self.assertRaises(UploadError):self.service.download(doc,student,self.course,self.section)
        self.teaching.set_roster(self.course,['demo-student'],self.teacher)
        self.assertIn('downloadUrl',self.service.download(doc,student,self.course,self.section))
        with self.assertRaises(UploadError):self.service.download(doc,student,self.course,'wrong-section')
        with self.db.transaction() as c:c.execute("UPDATE course_memberships SET status='removed',left_at='2026-11-24T00:00:00.000Z' WHERE course_id=?",(self.course,))
        with self.assertRaises(UploadError):self.service.download(doc,student,self.course,self.section)

    def test_resource_catalog_searches_documents_in_accessible_sections(self):
        document = self.service.upload(io.BytesIO(pdf_bytes()), 'MatrixNotes.pdf', '矩阵辅导资料',
                                       self.teacher, self.category, self.section)
        self.upload()
        seed_video(self.db, 'document-section-video', published=True)
        self.teaching.bind_videos(self.section, ['document-section-video'], [])
        publication = NS(read_published=lambda _: dict(video_knowledge_point_ids=['rank'],
            video_knowledge_points=['矩阵的秩'], knowledge_point_source='formal'))
        student = {'id': 'demo-student', 'role': 'student'}

        def search(keyword='', point=''):
            return catalog(self.db, publication, student['id'], kind='document', keyword=keyword,
                           point=point, max_minutes=3, mode='all', page=1, page_size=12)

        self.assertEqual(search()['total'], 0)
        self.teaching.publish_course(self.course, self.teacher)
        self.assertEqual(search()['total'], 0)
        self.teaching.set_roster(self.course, [student['id']], self.teacher)
        self.assertEqual(search()['knowledgePoints'], ['矩阵的秩'])
        for keyword, point in [('', ''), ('辅导资料', ''), ('matrixnotes.PDF', ''), ('矩阵的秩', ''), ('', '矩阵的秩')]:
            with self.subTest(keyword=keyword, point=point):
                result = search(keyword, point)
                self.assertEqual(result['total'], 1)
                item = result['items'][0]
                self.assertEqual(item['documentId'], document['documentId'])
                self.assertNotIn('downloadUrl', item)
                self.assertIn('downloadUrl', self.service.download(item['documentId'], student,
                                                                   item['courseId'], item['sectionId']))
        self.assertEqual(search(point='行列式')['total'], 0)
        with patch('backend.app.modules.student.resource_catalog.weak_points',
                   return_value=({'rank': dict(pointId='rank', name='矩阵的秩', percentage=50)},
                                 'no_matching_resources')):
            recommended = catalog(self.db, publication, student['id'], kind='document', keyword='',
                                  point='', max_minutes=None, mode='recommended', page=1, page_size=12)
        self.assertEqual(recommended['recommendationState'], 'ready')
        self.assertEqual(recommended['items'][0]['documentId'], document['documentId'])
        self.assertIn('小节', recommended['items'][0]['reason'])
        self.teaching.set_roster(self.course, [], self.teacher)
        self.assertEqual(search()['total'], 0)

    def test_pdf_cache_is_id_named_atomic_verified_and_reusable(self):
        doc=self.upload()['documentId']; path=self.service.cache_pdf(doc)
        self.assertEqual(path.name,doc+'.pdf'); self.assertEqual(path.parent.name,'mycode')
        self.service.cache_pdf(doc); self.assertEqual(self.store.downloads,1)
        path.write_bytes(b'old-invalid-cache'); self.store.corrupt=True
        with self.assertRaises(UploadError):self.service.cache_pdf(doc)
        self.assertEqual(path.read_bytes(),b'old-invalid-cache')
        self.assertFalse(list(path.parent.glob('*.part')))
        with self.assertRaises(UploadError):self.service.cache_pdf('../outside')

    def test_signed_download_is_attachment_with_encoded_original_name(self):
        with patch.dict(os.environ,{'OSS_ACCESS_KEY_ID':'test-id','OSS_ACCESS_KEY_SECRET':'test-secret'}):
            result=OssStore().sign_document('bucket','documents/test.pdf','原始.pdf')
        self.assertIn('attachment',result['downloadUrl'])
        self.assertNotIn('test-secret',result['downloadUrl'])
        query=parse_qs(urlsplit(result['downloadUrl']).query)
        self.assertNotIn('response-content-type',query)
        disposition=query['response-content-disposition'][0]
        self.assertIn('%E5%8E%9F',disposition)

    def test_sdk_wrapped_permission_errors_are_explained_without_leaking_details(self):
        denied=sdk_failure(403)
        with patch.object(self.store,'put_document',side_effect=denied):
            with self.assertRaises(UploadError) as caught:self.upload()
        self.assertEqual(caught.exception.code,'OSS_ACCESS_DENIED')
        self.assertIn('oss:PutObject',caught.exception.message)
        self.assertNotIn('private detail',caught.exception.message)
        upload_id=caught.exception.extra['uploadId']
        with patch.object(self.store,'matches',side_effect=denied):
            with self.assertRaises(UploadError) as caught:self.service.recover(upload_id,user_id=self.teacher)
        self.assertEqual(caught.exception.code,'OSS_ACCESS_DENIED')

    def test_sdk_wrapped_missing_object_allows_safe_abandon_without_delete(self):
        missing=sdk_failure(404,'NoSuchKey')
        denied=sdk_failure(403)
        store=OssStore(); client=NS(head_object=lambda request:None)
        data={'oss_bucket':'test','oss_object_key':'documents/x.pdf'}
        with patch.object(store,'client',return_value=client),patch.object(client,'head_object',side_effect=missing):
            self.assertFalse(store.matches(data))
        with patch.object(store,'client',return_value=client),patch.object(client,'head_object',side_effect=denied):
            with self.assertRaises(oss.exceptions.OperationError):store.matches(data)

    def test_upgrade_adds_only_document_tables_and_preserves_existing_courses(self):
        root=self.db.settings.repository_root/'upgrade'; root.mkdir()
        migrations=root/'migrations'; migrations.mkdir()
        for migration in MIGRATIONS_PATH.glob('*.sql'):
            if migration.name < '0026':
                (migrations/migration.name).write_bytes(migration.read_bytes())
        db=Database(Settings(root,root/'old.sqlite3')); db.initialize(migrations)
        AuthService(db).initialize(); _,course,_=setup_course(db)
        db.initialize()
        with db.connection() as c:
            self.assertEqual(c.execute('SELECT name FROM courses WHERE course_id=?',(course,)).fetchone()[0],'文档测试')
            self.assertEqual(c.execute('SELECT count(*) FROM documents').fetchone()[0],0)
            self.assertEqual(c.execute('SELECT count(*) FROM student_video_notes').fetchone()[0],0)
            actual = {row[0] for row in c.execute('SELECT version FROM schema_migrations')}
            self.assertEqual(actual, {path.stem for path in MIGRATIONS_PATH.glob('*.sql')})
        self.assertIsNotNone(db.last_backup)

    def test_pending_target_cancellation_and_unknown_oss_cleanup_are_safe(self):
        self.store.on_put=lambda:self.teaching.publish_course(self.course,self.teacher)
        doc=self.upload(self.section)['documentId']
        with self.db.transaction() as c:
            with self.assertRaises(sqlite3.IntegrityError):c.execute('DELETE FROM sections WHERE section_id=?',(self.section,))
        self.service.cancel_target(doc,self.teacher)
        with self.db.transaction() as c:c.execute('DELETE FROM sections WHERE section_id=?',(self.section,))
        self.assertIsNone(self.service.finish_binding(doc,self.teacher))
        self.store.on_put=None; self.store.fail_after_put=True
        with self.assertRaises(UploadError) as e:self.upload()
        key=e.exception.extra['uploadId']
        with patch.object(self.store,'matches',side_effect=TimeoutError()):
            with self.assertRaises(UploadError):self.service.abandon(key,user_id=self.teacher)
        self.assertNotEqual(self.service.read(key)['state'],'abandoned')

    def test_publishing_checks_document_category_even_if_binding_was_written_outside_service(self):
        other=self.teaching.create_category('异类',self.teacher)['categoryId']
        doc=self.service.upload(io.BytesIO(pdf_bytes()),'x.pdf','x',self.teacher,other)['documentId']
        with self.db.transaction() as c:c.execute('INSERT INTO section_documents VALUES (?,?,1)',(self.section,doc))
        with self.assertRaises(TeachingError):self.teaching.publish_course(self.course,self.teacher)


def http_app():
    from backend.app.main import create_app
    root=Path(os.environ['DOCUMENT_TEST_ROOT'])
    app=create_app(Settings(root,root/'test.sqlite3'),resource_store=PdfStore(),start_worker=False)
    original=app.router.lifespan_context
    @asynccontextmanager
    async def lifespan(app):
        async with original(app):
            setup_course(app.state.database)
            app.state.document_service.max_bytes=2048
            app.state.knowledge_update_service.updater=lambda root: {'built':1,'paragraphs':1,'knowledge_points':1}
            yield
    app.router.lifespan_context=lifespan
    return app


class DocumentHttpTests(unittest.TestCase):
    def test_http_roles_confirmation_upload_binding_and_student_download(self):
        with tempfile.TemporaryDirectory() as directory:
            with socket.socket() as sock:
                sock.bind(('127.0.0.1',0)); port=sock.getsockname()[1]
            import uvicorn
            with patch.dict(os.environ,{'DOCUMENT_TEST_ROOT':directory,'DOCUMENT_UPLOAD_MAX_BYTES':'2048',
                                        'DOCUMENT_KNOWLEDGE_ASSISTANT_ENABLED':'false'}):
                server=uvicorn.Server(uvicorn.Config(http_app(),host='127.0.0.1',port=port,log_level='error',lifespan='on'))
                thread=threading.Thread(target=server.run,daemon=True)
                thread.start()
                try:
                    with httpx.Client(base_url=f'http://127.0.0.1:{port}',timeout=8,trust_env=False) as client:
                        for _ in range(100):
                            try:
                                if client.get('/api/health').status_code==200:break
                            except httpx.TransportError:pass
                            if not thread.is_alive():self.fail('HTTP test server stopped before becoming ready')
                            time.sleep(.05)
                        else:self.fail('server startup timed out')
                        endpoint='/api/resources/documents'
                        self.assertEqual(client.get(endpoint+'/knowledge-update').status_code,401)
                        self.assertEqual(client.get(endpoint,params={'categoryId':'linear-algebra-test'}).status_code,401)
                        def login(role):
                            response=client.post('/api/auth/login',json={'username':role,'password':role.capitalize()+'123!','role':role})
                            self.assertEqual(response.status_code,200,response.text)
                        login('student')
                        self.assertEqual(client.post(endpoint+'/knowledge-update').status_code,403)
                        self.assertEqual(client.get(endpoint+'/upload-config').status_code,403)
                        login('teacher')
                        oversized=client.post('/api/resources/documents/uploads',content=b'x'*(1024*1024+2049))
                        self.assertEqual(oversized.status_code,413,oversized.text)
                        courses=client.get('/api/teacher/courses').json()['items']; course=courses[0]['courseId']
                        tree=client.get(f'/api/teacher/courses/{course}/tree').json(); section=tree['chapters'][0]['sections'][0]['sectionId']
                        files={'file':('文档.pdf',pdf_bytes(),'application/pdf')}
                        data={'courseId':course,'sectionId':section,'title':'PDF'}
                        self.assertEqual(client.post(endpoint+'/uploads',data=data,files=files).status_code,422)
                        response=client.post(endpoint+'/uploads',data={**data,'confirmed':'true'},files=files)
                        self.assertEqual(response.status_code,201,response.text); document=response.json()['documentId']
                        listed=client.get(endpoint,params={'categoryId':'linear-algebra-test'}).json()
                        self.assertEqual(listed['total'],1); self.assertNotIn('oss_object_key',str(listed))
                        self.assertEqual(listed['uploaders'][0]['userId'],'demo-teacher')
                        filtered=client.get(endpoint,params={'categoryId':'linear-algebra-test','documentId':document[:12],'uploadedBy':'demo-teacher'}).json()
                        self.assertEqual(filtered['items'][0]['documentId'],document)
                        filtered=client.get(endpoint,params={'categoryId':'linear-algebra-test','uploadedBy':'demo-student'}).json()
                        self.assertEqual(filtered['total'],0)
                        self.assertEqual(filtered['uploaders'],listed['uploaders'])
                        run=client.post(endpoint+'/knowledge-update')
                        self.assertEqual(run.status_code,202,run.text)
                        for _ in range(100):
                            status=client.get(endpoint+'/knowledge-update').json()
                            if status['status']!='running':break
                            time.sleep(.02)
                        self.assertEqual(status['status'],'succeeded',status)
                        self.assertTrue(status['knowledgeUpdated']); self.assertEqual(status['readyCount'],1)
                        self.assertEqual(client.post(f'/api/teacher/courses/{course}/publish').status_code,200)
                        self.assertEqual(client.post(f'/api/teacher/courses/{course}/members',json={'studentId':'demo-student'}).status_code,200)
                        self.assertEqual(client.post(endpoint+'/uploads',data={**data,'confirmed':'true'},files=files).status_code,409)
                        login('student')
                        url=f'/api/student/courses/{course}/sections/{section}/documents/{document}/download'
                        response=client.get(url); self.assertEqual(response.status_code,200,response.text)
                        self.assertIn('downloadUrl',response.json()); self.assertEqual(response.headers['cache-control'],'no-store')
                        self.assertEqual(client.get(url.replace(section,'wrong-section')).status_code,403)
                        login('teacher')
                        self.assertEqual(client.post(f'/api/teacher/courses/{course}/unpublish').status_code,200)
                        login('student')
                        self.assertEqual(client.get(url).status_code,403)
                        self.assertEqual(client.post(endpoint+'/uploads',data={**data,'confirmed':'true'},files=files).status_code,403)
                finally:
                    server.should_exit=True
                    thread.join(timeout=10)
                    self.assertFalse(thread.is_alive(),'HTTP test server did not stop')


if __name__=='__main__':unittest.main()
