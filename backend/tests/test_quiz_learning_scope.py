import unittest
from unittest.mock import patch
from types import SimpleNamespace as NS
import test_quizzes
from test_teaching import seed_video
from backend.app.modules.teaching.service import TeachingService
from backend.app.modules.resources.publication import PublicationService


class LearningScopeTests(unittest.TestCase):
    def test_required_prefix_scope_and_filter(self):
        t = test_quizzes.QuizTests()
        t.setUp()
        self.addCleanup(t.doCleanups)
        t.bank()
        teaching = TeachingService(t.db)
        with t.db.transaction() as c:
            section = c.execute('SELECT * FROM sections WHERE section_id=?', (t.sid,)).fetchone()
            c.execute('UPDATE sections SET sort_order=2 WHERE section_id=?', (t.sid,))
            point = c.execute('SELECT point_id FROM question_knowledge_points WHERE question_id="q1"').fetchone()[0]
        before = teaching.create_section(t.cid, NS(chapter_id=section['chapter_id'], title='之前', sort_order=1))
        later = teaching.create_section(t.cid, NS(chapter_id=section['chapter_id'], title='之后', sort_order=3))
        for name in ('scope-before','scope-current','scope-optional','scope-later'):
            seed_video(t.db, name, published=True)
        teaching.bind_videos(before['sectionId'], ['scope-before'])
        teaching.bind_videos(t.sid, ['scope-current','scope-optional'], ['scope-current'])
        teaching.bind_videos(later['sectionId'], ['scope-later'])
        with patch.object(PublicationService, 'read_published', return_value={
                'video_knowledge_point_ids': [point], 'video_knowledge_points': ['知识点']}) as read:
            scoped = t.service.candidates(t.sid, t.teacher, page_size=1)
            self.assertEqual([r['questionId'] for r in scoped['items']], ['q1'])
            self.assertEqual(scoped['total'], 1)
            calls = {call.args[0] for call in read.call_args_list}
            self.assertEqual(calls, {'scope-before-result', 'scope-current-result'})
            all_items = t.service.candidates(t.sid, t.teacher, within_scope=False)
            self.assertEqual(all_items['total'], 2)
            self.assertTrue(next(r for r in all_items['items'] if r['questionId']=='q2')['outOfScope'])
            t.append('q2')
            self.assertTrue(t.service.view(t.sid, t.teacher)['items'][0]['outOfScope'])
        teaching.bind_videos(before['sectionId'], [])
        teaching.set_required_items(t.sid, [])
        self.assertEqual(t.service.candidates(t.sid, t.teacher)['total'], 0)
