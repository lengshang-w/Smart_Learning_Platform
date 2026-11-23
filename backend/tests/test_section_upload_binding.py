"""Small in-process checks for publishing a video uploaded from a course section."""
import io
import tempfile
import unittest
from pathlib import Path
from types import SimpleNamespace as NS

from backend.app.core.config import Settings
from backend.app.core.database import Database
from backend.app.modules.resources.analysis import AnalysisService, seed_test_candidates
from backend.app.modules.resources.publication import PublicationService
from backend.app.modules.resources.router import PublishRequest, publish_result, retry_section_binding
from backend.app.modules.resources.uploads import UploadService
from backend.app.modules.teaching.errors import TeachingError
from backend.app.modules.teaching.service import TeachingService
from test_analysis import FakeModel
from test_uploads import FakeStore


class SectionUploadTests(unittest.TestCase):
    def setUp(self):
        temporary = tempfile.TemporaryDirectory()
        self.addCleanup(temporary.cleanup)
        root = Path(temporary.name)
        self.db = Database(Settings(root, root / 'test.sqlite3'))
        self.db.initialize()
        seed_test_candidates(self.db)
        self.teaching = TeachingService(self.db)
        self.user = {'id': 'demo-teacher', 'role': 'teacher'}
        self.category = 'linear-algebra-test'
        self.course, self.section = self.make_section(self.user['id'])
        store = FakeStore()
        uploads = UploadService(self.db, store, lambda path: {'duration_ms': 60000, 'media_info': {}})
        analysis = AnalysisService(self.db, store, FakeModel())
        self.video = uploads.upload(io.BytesIO(b'video'), 'sample.mp4', '矩阵', self.user['id'],
                                    self.category, self.section)['videoId']
        task = analysis.create(self.video, self.user['id'], 'analyze', 'inverse-matrix-test-v1')
        analysis.process_one()
        self.result = analysis.task(task['taskId'])['resultId']
        self.request = NS(app=NS(state=NS(database=self.db, publication_service=PublicationService(self.db),
                                          teaching_service=self.teaching)))

    def make_section(self, teacher):
        course = self.teaching.create_course(NS(name='课程', category_id=self.category), teacher)['courseId']
        chapter = self.teaching.create_chapter(course, NS(title='章', sort_order=1), teacher)['chapterId']
        section = self.teaching.create_section(course, NS(chapter_id=chapter, title='小节', sort_order=1), teacher)
        return course, section['sectionId']

    def publish(self):
        return publish_result(self.result, PublishRequest(revision=1, confirmed=True),
                              self.request, self.user, self.category)

    def test_publish_once_and_remove(self):
        with self.assertRaises(TeachingError):
            self.teaching.check_upload_target(self.section, self.course, self.category, 'other-teacher')
        self.assertEqual(self.publish()['boundTarget']['sectionId'], self.section)
        section = self.teaching.get_course_tree(self.course)['chapters'][0]['sections'][0]
        self.assertEqual(section['requiredVideoIds'], [self.video])
        self.assertEqual(section['videoDetails'][self.video]['durationMs'], 60000)
        self.teaching.bind_videos(self.section, [], user_id=self.user['id'])
        self.assertNotIn('boundTarget', self.publish())
        self.assertEqual(self.teaching.get_course_tree(self.course)['chapters'][0]['sections'][0]['videoIds'], [])

    def test_publish_locked_then_retry_after_other_teacher_selects_video(self):
        self.teaching.publish_course(self.course, self.user['id'])
        receipt = self.publish()
        self.assertEqual(receipt['reviewStatus'], 'published')
        self.assertIn('bindingError', receipt)
        _, other = self.make_section('other-teacher')
        self.teaching.bind_videos(other, [self.video], [], 'other-teacher')
        self.teaching.unpublish_course(self.course, self.user['id'])
        retried = retry_section_binding(self.video, self.request, self.user, self.category)
        self.assertEqual(retried['boundTarget']['sectionId'], self.section)
        self.assertIsNone(retry_section_binding(self.video, self.request, self.user, self.category)['boundTarget'])
        with self.db.connection() as c:
            links = dict(c.execute('SELECT section_id,is_required FROM section_videos WHERE video_id=?', (self.video,)))
        self.assertEqual(links, {self.section: 1, other: 0})
