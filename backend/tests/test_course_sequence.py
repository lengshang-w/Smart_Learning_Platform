import json
import unittest
from types import SimpleNamespace as NS

import test_quiz_pathway as fixture
from test_teaching import seed_video
from backend.app.modules.student.stage_goals import StageGoalInput


class CourseSequenceTests(unittest.TestCase):
    setUp = fixture.QuizPathwayTests.setUp
    start = fixture.QuizPathwayTests.start
    payload = fixture.QuizPathwayTests.payload
    complete_video = fixture.QuizPathwayTests.complete_video

    def prepare(self):
        self.teaching.unpublish_course(self.cid)
        with self.db.transaction() as c:
            ch = c.execute('SELECT chapter_id FROM sections WHERE section_id=?', (self.sid,)).fetchone()[0]
            c.execute("UPDATE sections SET title='第99节（实际在前）', sort_order=1 WHERE section_id=?", (self.sid,))
        chapter = self.teaching.create_chapter(self.cid, NS(title='后一章', sort_order=2))['chapterId']
        second = self.teaching.create_section(self.cid, NS(chapter_id=chapter, title='第1节（实际在后）', sort_order=1))['sectionId']
        for sid, video in [(self.sid, 'sequence-a'), (second, 'sequence-b')]:
            seed_video(self.db, video, published=True)
            self.teaching.bind_videos(sid, [video], [video])
        self.teaching.publish_course(self.cid, self.teacher)
        self.learning.formal_video = lambda video: dict(video_knowledge_point_ids=[self.pid],
            video_knowledge_points=['正式知识点'], knowledge_point_source='formal')
        return ch, second

    def test_sequence_uses_sort_order_crosses_chapter_and_waits_for_submission(self):
        _, second = self.prepare()
        first = self.path.current('demo-student')
        course = first['courseSequence']['courses'][0]
        self.assertEqual([s['sectionId'] for s in course['sections']], [self.sid, second])
        self.assertEqual(course['sections'][0]['nextSectionId'], second)
        self.assertIsNone(course['sections'][1]['nextSectionId'])
        self.assertEqual([i['videoId'] for i in first['tasks']], ['sequence-a'])
        forecast = [i for day in first['weekSchedule']['days'] for i in day['items']]
        self.assertEqual([i.get('videoId') or i['quizId'] for i in forecast], ['sequence-a', self.qid, 'sequence-b'])
        self.complete_video('sequence-a')
        opened = self.path.current('demo-student')
        self.assertTrue(any(i.get('quizId')==self.qid for i in opened['tasks']))
        self.assertFalse(any(i.get('videoId')=='sequence-b' for i in opened['tasks']))
        attempt = self.start()
        self.student.write('demo-student', attempt['attemptId'], self.payload(), True)
        failed = self.path.current('demo-student')
        self.assertEqual(failed['courseSequence']['courses'][0]['currentSectionId'], second)
        self.assertTrue(any(i.get('videoId')=='sequence-b' for i in failed['tasks']))
        self.assertTrue(any(i['kind']=='review' for i in failed['tasks']))
        with self.db.connection() as c:
            stored = json.loads(c.execute('SELECT content_json FROM student_learning_paths WHERE student_id=?', ('demo-student',)).fetchone()[0])
        self.assertEqual(stored['courseSequence'], failed['courseSequence'])

    def test_empty_quiz_warns_but_does_not_block_next_section_or_fake_goal_completion(self):
        chapter, second = self.prepare()
        self.complete_video('sequence-a')
        with self.db.transaction() as c:
            c.execute('DELETE FROM quiz_items WHERE quiz_id=?', (self.qid,))
        result = self.path.current('demo-student')
        self.assertEqual(result['courseSequence']['skippedQuizzes'][0]['quizId'], self.qid)
        self.assertEqual(result['courseSequence']['courses'][0]['currentSectionId'], second)
        self.assertTrue(any(i.get('videoId')=='sequence-b' for i in result['tasks']))
        goal = self.path.current('demo-student', stage_update=('empty-quiz', StageGoalInput(
            courseId=self.cid, chapterIds=[chapter], dueDate=self.path.now().date().isoformat(), revision=1)))
        self.assertEqual(goal['weeklyGoals']['items'][0]['status'], 'blocked')
