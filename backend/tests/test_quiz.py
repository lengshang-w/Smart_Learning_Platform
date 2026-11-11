"""Quiz closure: shared questions, section quiz, attempts and course-profile aggregation."""
import tempfile
import unittest
from pathlib import Path
from types import SimpleNamespace as NS

from backend.app.core.auth import AuthService
from backend.app.core.config import Settings
from backend.app.core.database import Database
from backend.app.modules.quiz.models import QuestionCreate, QuizItemInput, QuizInput, AnswerInput, AttemptSubmit
from backend.app.modules.quiz.service import QuizService
from backend.app.modules.student.service import LearningService
from backend.app.modules.teaching.gateway import CourseTeachingGateway
from backend.app.modules.teaching.service import TeachingService
from test_teaching import seed_video


class QuizTests(unittest.TestCase):
    def setUp(self):
        temp = tempfile.TemporaryDirectory(); self.addCleanup(temp.cleanup)
        root = Path(temp.name)
        self.db = Database(Settings(root, root / 'test.sqlite3')); self.db.initialize()
        AuthService(self.db).initialize()
        self.teaching = TeachingService(self.db)
        self.quiz = QuizService(self.db)
        category = self.teaching.create_category('测试类别A', 'demo-teacher')
        self.category_id = category['categoryId']
        self.teaching.create_knowledge_set(self.category_id, '线性代数词库', 'demo-teacher')
        self.teaching.add_category_point(self.category_id, '矩阵乘法', 'demo-teacher')
        with self.db.connection() as c:
            self.point = dict(c.execute('SELECT point_id FROM knowledge_points WHERE category_id=?', (self.category_id,)).fetchone())
        self.course = self.teaching.create_course(NS(name='线性代数A', category_id=self.category_id, teacher=None), 'demo-teacher')
        self.cid = self.course['courseId']
        self.chapter = self.teaching.create_chapter(self.cid, NS(title='第一章', sort_order=1))
        self.section = self.teaching.create_section(self.cid, NS(chapter_id=self.chapter['chapterId'], title='矩阵', sort_order=1))
        seed_video(self.db, 'formal', published=True, category_id=self.category_id)
        self.teaching.bind_videos(self.section['sectionId'], ['formal'], ['formal'])
        self.question = self.quiz.create_question(QuestionCreate(categoryId=self.category_id, questionType='single_choice',
            stem='2+2=?', options=['3', '4'], answer=['4'], pointIds=[self.point['point_id']]), 'demo-teacher')
        self.quiz.set_quiz(self.section['sectionId'], QuizInput(title='矩阵小测', items=[
            QuizItemInput(questionId=self.question['questionId'], sortOrder=1, maxScore=10)]), 'demo-teacher')
        self.teaching.publish_course(self.cid, 'demo-teacher')
        self.teaching.set_roster(self.cid, ['demo-student'], 'demo-teacher')

    def attempt(self, answer):
        quiz_id = self.quiz.get_quiz(self.section['sectionId'])['quizId']
        self.quiz.start_attempt('demo-student', quiz_id)
        return self.quiz.submit_attempt('demo-student', quiz_id, AttemptSubmit(
            answers=[AnswerInput(questionId=self.question['questionId'], answer=answer)]))

    def test_attempt_scoring_and_latest_submission_wins(self):
        first = self.attempt(['4'])
        self.assertEqual(first['totalScore'], 10); self.assertEqual(first['totalMaxScore'], 10)
        second = self.attempt(['3'])
        self.assertEqual(second['totalScore'], 0)
        latest = self.quiz.latest_attempts(self.quiz.get_quiz(self.section['sectionId'])['quizId'])
        self.assertEqual(latest['demo-student']['total_score'], 0)
        progress = LearningService(self.db, None, CourseTeachingGateway(self.teaching)).course_progress(self.cid)
        self.assertEqual(progress['quizScoreRate']['value'], 0)
        self.assertEqual(progress['quizCoverage']['value'], 1)
        self.assertEqual(progress['sections'][0]['quizScoreRate']['value'], 0)
        self.assertEqual(progress['sections'][0]['students'][0]['quizScoreRate']['value'], 0)

    def test_profile_aggregation_and_knowledge_weak_points(self):
        self.attempt(['4'])
        progress = LearningService(self.db, None, CourseTeachingGateway(self.teaching)).course_progress(self.cid)
        self.assertEqual(progress['quizScoreRate']['value'], 1)
        self.assertEqual(progress['chapters'][0]['quizScoreRate']['value'], 1)
        self.assertEqual(progress['quizPublishedCount'], 1)
        self.assertEqual(progress['quizScoredCount'], 1)
        weak = progress['knowledgeWeakPoints']
        self.assertEqual(weak[0]['pointId'], self.point['point_id'])
        self.assertEqual(weak[0]['scoreRate'], 1)
        self.assertEqual(progress['sections'][0]['activity']['sessionCount'], 0)
        self.assertEqual(progress['sections'][0]['students'][0]['name'], '演示学生')

    def test_quiz_follows_course_publish_and_editable_only_when_draft(self):
        from backend.app.modules.teaching.errors import TeachingError
        with self.assertRaises(TeachingError):
            self.quiz.set_quiz(self.section['sectionId'], QuizInput(title='改', items=[
                QuizItemInput(questionId=self.question['questionId'], sortOrder=1, maxScore=5)]), 'demo-teacher')
        self.teaching.unpublish_course(self.cid)
        updated = self.quiz.set_quiz(self.section['sectionId'], QuizInput(title='改', items=[
            QuizItemInput(questionId=self.question['questionId'], sortOrder=1, maxScore=5)]), 'demo-teacher')
        self.assertEqual(updated['revision'], 1)