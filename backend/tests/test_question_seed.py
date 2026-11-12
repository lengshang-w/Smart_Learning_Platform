import json
from pathlib import Path
import sqlite3
import tempfile
import unittest

from backend.app.core.auth import AuthService
from backend.app.core.config import Settings
from backend.app.core.database import Database, utc_now
from backend.app.modules.resources.category import assign_test_category_owner
from backend.app.modules.resources.question_seed import seed_question_examples


class QuestionSeedTest(unittest.TestCase):
    def setUp(self):
        temp = tempfile.TemporaryDirectory(dir=Path(__file__).resolve().parents[2] / '.runtime')
        self.addCleanup(temp.cleanup)
        root = Path(temp.name)
        self.database = Database(Settings(root, root / 'questions.sqlite3'))
        self.database.initialize()
        AuthService(self.database).initialize()
        assign_test_category_owner(self.database)

    def test_seed_is_idempotent_and_preserves_answer_and_attribution(self):
        seed_question_examples(self.database)
        seed_question_examples(self.database)
        with self.database.connection() as connection:
            rows = connection.execute('''SELECT q.*, p.name AS point_name
                FROM questions q JOIN question_knowledge_points qp USING(question_id)
                JOIN knowledge_points p USING(point_id) ORDER BY q.question_id''').fetchall()
        self.assertEqual(len(rows), 2)
        self.assertEqual({row['uploaded_by'] for row in rows}, {'demo-teacher'})
        self.assertEqual({row['point_name'] for row in rows}, {'空间直角坐标系'})
        answers = {row['question_type']: json.loads(row['answer_json'])['correct_option_ids'] for row in rows}
        self.assertEqual(answers, {'multiple_choice': ['A', 'D'], 'single_choice': ['C']})
        self.assertIsNone(next(row['explanation'] for row in rows if row['question_type'] == 'single_choice'))
        self.assertTrue(all(row['grading_method'] is None for row in rows))

    def test_invalid_answer_and_formal_edit_are_rejected(self):
        seed_question_examples(self.database)
        with self.assertRaises(sqlite3.IntegrityError), self.database.transaction() as connection:
            connection.execute('''INSERT INTO questions (question_id,category_id,uploaded_by,
                question_type,stem,options_json,answer_json,confirmed_by,confirmed_at)
                VALUES (?,?,?,?,?,?,?,?,?)''', (
                    'bad-answer', 'linear-algebra-test', 'demo-teacher', 'single_choice', '题目',
                    '[{"option_id":"A","text":"甲"},{"option_id":"B","text":"乙"}]',
                    '{"correct_option_ids":["C"]}', 'demo-teacher', utc_now(),
                ))
        with self.assertRaises(sqlite3.IntegrityError), self.database.transaction() as connection:
            connection.execute("UPDATE questions SET stem='修改' WHERE question_id='example-space-octant-multi-v1'")


if __name__ == '__main__':
    unittest.main()
