"""Course publication, draft edits, public catalog and role boundaries."""
import unittest
import tempfile
from pathlib import Path
from types import SimpleNamespace as NS
from backend.app.core.config import Settings
from backend.app.core.database import Database
from backend.app.modules.teaching.service import TeachingService
from backend.app.modules.teaching.models import CoursePatch, ChapterPatch, SectionPatch
from backend.app.modules.teaching.errors import TeachingError
from test_teaching import seed_video, build_app
from backend.app.modules.student.router import router as student_router
from fastapi.testclient import TestClient
from backend.app.auth_routes import router as auth_router

class CoursePublicationTests(unittest.TestCase):
    def setUp(self):
        temp = tempfile.TemporaryDirectory(); self.addCleanup(temp.cleanup)
        root = Path(temp.name)
        self.db = Database(Settings(root, root / 'test.sqlite3')); self.db.initialize()
        self.service = TeachingService(self.db)
        self.course = self.service.create_course(NS(name='线性代数', teacher='教师'), 'demo-teacher')
        self.cid = self.course['courseId']
        self.week = self.service.create_chapter(self.cid, NS(title='第一周', sort_order=1))
        self.section = self.service.create_section(self.cid, NS(chapter_id=self.week['chapterId'], title='矩阵', sort_order=1))
        seed_video(self.db, 'formal', published=True)
        self.service.bind_videos(self.section['sectionId'], ['formal'], ['formal'])

    def test_new_binding_defaults_to_required_and_preserves_optional(self):
        section_id = self.section['sectionId']
        self.service.set_required_items(section_id, [], 'demo-teacher')
        seed_video(self.db, 'second', published=True)
        result = self.service.bind_videos(section_id, ['formal', 'second'], user_id='demo-teacher')
        self.assertEqual(result['requiredVideoIds'], ['second'])
        result = self.service.bind_videos(section_id, ['formal'], user_id='demo-teacher')
        self.assertEqual(result['requiredVideoIds'], [])

    def test_publication_exposure_idempotence_and_withdrawal(self):
        self.assertEqual(self.service.student_courses()['items'], [])
        with self.assertRaises(TeachingError): self.service.student_tree(self.cid)
        second = self.service.create_section(self.cid, NS(chapter_id=self.week['chapterId'], title='逆矩阵', sort_order=2))
        self.service.unpublish(second['sectionId'])
        receipt = self.service.publish_course(self.cid, 'demo-teacher')
        self.assertEqual(receipt['sectionCount'], 2)
        self.assertEqual(self.service.publish_course(self.cid, 'demo-teacher')['publishedVersion'], receipt['publishedVersion'])
        tree = self.service.student_tree(self.cid)
        self.assertEqual(len(tree['chapters'][0]['sections']), 2)
        self.assertEqual(tree['chapters'][0]['sections'][0]['videos'][0], {'videoId':'formal','title':'正式视频','durationMs':60000,'required':True})
        self.assertIsNotNone(self.service.get_binding(self.cid, self.week['chapterId'], self.section['sectionId'], 'formal'))
        self.service.unpublish_course(self.cid)
        self.assertIsNone(self.service.get_binding(self.cid, self.week['chapterId'], self.section['sectionId'], 'formal'))
        self.assertEqual(self.service.student_courses()['items'], [])
        with self.assertRaises(TeachingError): self.service.student_tree(self.cid)
        with self.db.connection() as c:
            self.assertEqual(c.execute('SELECT COUNT(*) FROM sections s JOIN chapters ch USING(chapter_id) WHERE ch.course_id=?', (self.cid,)).fetchone()[0],2)

    def test_publish_validation_is_atomic(self):
        seed_video(self.db, 'draft')
        second = self.service.create_section(self.cid, NS(chapter_id=self.week['chapterId'], title='无效小节', sort_order=2))
        with self.db.transaction() as c:
            c.execute('INSERT INTO section_videos VALUES (?,?,1,0)', (second['sectionId'],'draft'))
        with self.assertRaises(TeachingError): self.service.publish_course(self.cid, 'demo-teacher')
        self.assertEqual(self.service.get_course_tree(self.cid)['status'], 'draft')
        self.assertTrue(all(s['status']=='draft' for s in self.service.get_course_tree(self.cid)['chapters'][0]['sections']))

    def test_draft_edit_swap_and_published_lock(self):
        week2 = self.service.create_chapter(self.cid, NS(title='第二周', sort_order=2))
        section2 = self.service.create_section(self.cid, NS(chapter_id=self.week['chapterId'], title='第二节', sort_order=2))
        self.service.update_course(self.cid, CoursePatch(name='高等代数'))
        self.service.update_chapter(self.week['chapterId'], ChapterPatch(title='改名周', sortOrder=2))
        self.service.update_section(self.section['sectionId'], SectionPatch(title='改名节', sortOrder=2))
        tree = self.service.get_course_tree(self.cid)
        self.assertEqual(tree['name'],'高等代数')
        self.assertEqual(tree['chapters'][0]['chapterId'],week2['chapterId'])
        self.assertEqual(tree['chapters'][1]['sections'][0]['sectionId'],section2['sectionId'])
        self.service.publish_course(self.cid,'demo-teacher')
        for action in [lambda:self.service.update_course(self.cid,CoursePatch(name='禁止')),
                       lambda:self.service.update_chapter(self.week['chapterId'],ChapterPatch(title='禁止')),
                       lambda:self.service.update_section(self.section['sectionId'],SectionPatch(title='禁止')),
                       lambda:self.service.bind_videos(self.section['sectionId'],[],[])]:
            with self.assertRaises(TeachingError) as error: action()
            self.assertEqual(error.exception.code,'COURSE_PUBLISHED')
        self.service.unpublish_course(self.cid)
        self.service.update_course(self.cid,CoursePatch(name='允许'))

    def test_section_versions_follow_actual_changes_and_course_release(self):
        sid = self.section['sectionId']
        other = self.service.create_section(self.cid, NS(chapter_id=self.week['chapterId'], title='不修改', sort_order=2))
        untouched = self.service.create_section(self.cid, NS(chapter_id=self.week['chapterId'], title='保持不变', sort_order=3))
        def versions():
            return {s['sectionId']: s['publishedVersion'] for w in self.service.get_course_tree(self.cid)['chapters'] for s in w['sections']}
        self.service.publish_course(self.cid,'demo-teacher')
        self.service.unpublish_course(self.cid)
        self.service.update_section(sid, SectionPatch(title='新标题'))
        self.assertEqual(versions()[sid],2)
        self.service.update_section(sid, SectionPatch(title='新标题'))
        self.service.bind_videos(sid,['formal'],['formal'])
        self.service.set_required_items(sid,['formal'])
        self.assertEqual(versions()[sid],2)
        self.service.update_section(sid, SectionPatch(sortOrder=2))
        self.assertEqual(versions(),{sid:3,other['sectionId']:2,untouched['sectionId']:1})
        self.service.update_section(sid, SectionPatch(sortOrder=2))
        self.assertEqual(versions()[sid],3)
        self.service.set_required_items(sid,[])
        self.assertEqual(versions()[sid],4)
        self.service.bind_videos(sid,[],[])
        self.assertEqual(versions()[sid],5)
        before=versions()
        self.assertEqual(self.service.publish_course(self.cid,'demo-teacher')['publishedVersion'],2)
        self.assertEqual(versions(),before)
        self.assertEqual(self.service.publish_course(self.cid,'demo-teacher')['publishedVersion'],2)
        self.service.unpublish_course(self.cid)
        self.service.update_course(self.cid, CoursePatch(name='课程改名'))
        self.service.update_chapter(self.week['chapterId'], ChapterPatch(title='周改名'))
        self.assertEqual(self.service.publish_course(self.cid,'demo-teacher')['publishedVersion'],3)
        self.assertEqual(versions(),before)

    def test_section_reactivation_does_not_bump_unchanged_version(self):
        sid=self.section['sectionId']
        self.service.publish_course(self.cid,'demo-teacher')
        self.service.unpublish_course(self.cid)
        self.service.unpublish(sid)
        self.service.publish(sid,'demo-teacher')
        self.assertEqual(self.service.get_course_tree(self.cid)['chapters'][0]['sections'][0]['publishedVersion'],1)
        self.service.unpublish(sid)
        self.service.update_section(sid,SectionPatch(title='下架期间修改'))
        self.service.publish_course(self.cid,'demo-teacher')
        self.assertEqual(self.service.get_course_tree(self.cid)['chapters'][0]['sections'][0]['publishedVersion'],2)

    def test_http_catalog_roles_and_course_publication(self):
        app = build_app(self.db); app.include_router(auth_router); app.include_router(student_router)
        with TestClient(app) as client:
            self.assertEqual(client.get('/api/student/courses').status_code,401)
            self.assertEqual(client.post('/api/teacher/courses/'+self.cid+'/publish').status_code,401)
            def login(role):
                r=client.post('/api/auth/login',json={'username':role,'password':role.capitalize()+'123!','role':role})
                self.assertEqual(r.status_code,200)
            login('student')
            self.assertEqual(client.get('/api/student/courses').json(),{'items':[]})
            self.assertEqual(client.get(f'/api/student/courses/{self.cid}/tree').status_code,403)
            self.assertEqual(client.post(f'/api/teacher/courses/{self.cid}/publish').status_code,403)
            login('teacher')
            self.assertEqual(client.post(f'/api/teacher/courses/{self.cid}/publish').status_code,200)
            self.assertEqual(client.get('/api/student/courses').status_code,403)
            self.assertEqual(client.put(f'/api/teacher/courses/{self.cid}/roster',json={'studentIds':['demo-student']}).status_code,200)
            login('student')
            self.assertEqual(len(client.get('/api/student/courses').json()['items']),1)
            self.assertEqual(client.get(f'/api/student/courses/{self.cid}/tree').json()['chapters'][0]['sections'][0]['videos'][0]['videoId'],'formal')
