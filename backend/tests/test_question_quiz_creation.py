import unittest
from unittest.mock import patch
from uuid import uuid4

import test_quizzes
from backend.app.modules.resources.questions import QuestionService
from backend.app.modules.resources.question_router import QuestionCreate
from backend.app.modules.resources.uploads import UploadError
from backend.app.modules.teaching.quizzes import QuizService


class QuestionQuizCreationTests(unittest.TestCase):
    def test_atomic_create_retry_and_append(self):
        fixture = test_quizzes.QuizTests()
        fixture.setUp()
        self.addCleanup(fixture.doCleanups)
        fixture.bank()
        with fixture.db.connection() as c:
            point = c.execute("SELECT point_id FROM knowledge_points WHERE category_id='linear-algebra-test' LIMIT 1").fetchone()[0]
        payload = dict(categoryId='linear-algebra-test', questionType='single_choice', stem='新题目',
            options=[dict(optionId='a', text='甲'), dict(optionId='b', text='乙')],
            correctOptionIds=['a'], knowledgePointIds=[point], confirmed=True,
            sectionId=fixture.sid, courseId=fixture.cid, maxScore=6.5, questionId=str(uuid4()))
        service = QuestionService(fixture.db)
        first = service.create(QuestionCreate(**payload), fixture.teacher)
        self.assertEqual(service.create(QuestionCreate(**payload), fixture.teacher)['questionId'], first['questionId'])
        view = fixture.service.view(fixture.sid, fixture.teacher)
        self.assertEqual(view['totalScore'], 6.5)
        self.assertEqual(len(view['items']), 1)
        payload['questionId'] = str(uuid4())
        payload['quizId'] = view['quiz']['quizId']
        with patch.object(QuizService, 'append', side_effect=RuntimeError('append failed')):
            with self.assertRaises(RuntimeError):
                service.create(QuestionCreate(**payload), fixture.teacher)
        with fixture.db.connection() as c:
            self.assertIsNone(c.execute('SELECT 1 FROM questions WHERE question_id=?', (payload['questionId'],)).fetchone())
        with self.assertRaises(UploadError) as denied:
            service.create(QuestionCreate(**payload), 'other-teacher')
        self.assertEqual(denied.exception.status, 403)
        service.create(QuestionCreate(**payload), fixture.teacher)
        view2 = fixture.service.view(fixture.sid, fixture.teacher)
        self.assertEqual(len(view2['items']), 2)
        self.assertEqual(view2['quiz']['quizId'], view['quiz']['quizId'])
