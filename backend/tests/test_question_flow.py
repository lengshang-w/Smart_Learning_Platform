from pathlib import Path
import tempfile
import unittest

from backend.app.core.auth import AuthService
from backend.app.core.config import Settings
from backend.app.core.database import Database
from backend.app.modules.resources.category import assign_test_category_owner
from backend.app.modules.resources.question_router import QuestionCreate
from backend.app.modules.resources.question_seed import seed_question_examples
from backend.app.modules.resources.questions import QuestionService
from backend.app.modules.resources.uploads import UploadError


class QuestionFlowTest(unittest.TestCase):
    def setUp(self):
        temp = tempfile.TemporaryDirectory(dir=Path(__file__).resolve().parents[2] / '.runtime')
        self.addCleanup(temp.cleanup)
        root = Path(temp.name)
        self.database = Database(Settings(root, root / 'questions.sqlite3'))
        self.database.initialize()
        AuthService(self.database).initialize()
        assign_test_category_owner(self.database)
        seed_question_examples(self.database)
        self.service = QuestionService(self.database)

    def test_list_filter_detail_create_and_failed_create_is_atomic(self):
        category = 'linear-algebra-test'
        point = 'cd6a314d-ce8e-4412-a1b5-f311362e1e20'
        self.assertEqual(self.service.list(category)['total'], 2)
        filtered = self.service.list(category, question_type='multiple_choice', point_id=point,
                                     uploaded_by='demo-teacher', question_id='octant')
        self.assertEqual(filtered['total'], 1)
        self.assertEqual(self.service.get('example-space-octant-multi-v1')['correctOptionIds'], ['A', 'D'])

        fields = {'categoryId': category, 'questionType': 'single_choice', 'stem': '测试题',
                  'options': [{'optionId': 'one', 'text': '对'}, {'optionId': 'two', 'text': '错'}],
                  'correctOptionIds': ['one'], 'knowledgePointIds': [point],
                  'explanation': '', 'confirmed': True}
        created = self.service.create(QuestionCreate.model_validate(fields), 'demo-teacher')
        self.assertEqual(created['uploadedBy'], 'demo-teacher')
        self.assertIsNone(created['explanation'])
        self.assertEqual(self.service.list(category)['total'], 3)

        with self.assertRaises(UploadError) as context:
            self.service.create(QuestionCreate.model_validate({**fields, 'knowledgePointIds': ['missing']}), 'demo-teacher')
        self.assertEqual(context.exception.code, 'INVALID_POINTS')
        self.assertEqual(self.service.list(category)['total'], 3)

    def test_multi_choice_validation_and_confirm_guard(self):
        fields = {'categoryId': 'linear-algebra-test', 'questionType': 'multiple_choice', 'stem': '测试多选',
                  'options': [{'optionId': x, 'text': x} for x in ('A', 'B', 'C')],
                  'correctOptionIds': ['A', 'B'],
                  'knowledgePointIds': ['cd6a314d-ce8e-4412-a1b5-f311362e1e20'],
                  'confirmed': False}
        with self.assertRaises(UploadError) as context:
            self.service.create(QuestionCreate.model_validate(fields), 'demo-teacher')
        self.assertEqual(context.exception.code, 'CONFIRM_REQUIRED')
        with self.assertRaises(UploadError) as context:
            self.service.create(QuestionCreate.model_validate({**fields, 'confirmed': True,
                'correctOptionIds': ['A', 'B', 'C']}), 'demo-teacher')
        self.assertEqual(context.exception.code, 'INVALID_ANSWER')
        self.assertEqual(self.service.list('linear-algebra-test')['total'], 2)


if __name__ == '__main__':
    unittest.main()
