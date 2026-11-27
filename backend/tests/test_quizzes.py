import json
import tempfile
import unittest
from pathlib import Path

from fastapi.testclient import TestClient

from backend.app.core.config import Settings
from backend.app.core.database import Database, utc_now
from backend.app.modules.teaching.errors import TeachingError
from backend.app.modules.teaching.models import QuizItemInput
from backend.app.modules.teaching.quizzes import QuizService
from backend.tools.seed_linear_algebra_course import seed
from test_teaching import build_app


class QuizTests(unittest.TestCase):
    def setUp(self):
        temporary = tempfile.TemporaryDirectory()
        self.addCleanup(temporary.cleanup)
        root = Path(temporary.name)
        self.db = Database(Settings(root, root / 'platform.sqlite3'))
        self.db.initialize()
        self.app = build_app(self.db)
        ids = seed(self.db)
        self.cid, self.sid = ids['courseId'], ids['sectionId']
        self.service = QuizService(self.db)
        self.app.state.quiz_service = self.service
        self.teacher = 'demo-teacher'

    def bank(self, links=True):
        # Use the real migrated schema, including teacher/JSON/category guards.
        with self.db.transaction() as c:
            c.execute('''INSERT INTO course_categories(category_id,name,knowledge_set_name,created_at)
                VALUES('other','其他类','其他知识点集',?)''', (utc_now(),))
            for qid, category in [('q1', 'linear-algebra-test'), ('q2', 'linear-algebra-test'), ('q3', 'other')]:
                options = [{'option_id': 'choice-alpha', 'text': '甲'}, {'option_id': 'choice-beta', 'text': '乙'}]
                answers = ['choice-beta']
                if qid == 'q2':
                    options.append({'option_id': 'choice-gamma', 'text': '丙'})
                    answers = ['choice-alpha', 'choice-gamma']
                c.execute('''INSERT INTO questions(question_id,category_id,question_type,stem,
                    options_json,answer_json,explanation,uploaded_by,confirmed_by,confirmed_at)
                    VALUES(?,?,?,?,?,?,?,?,?,?)''',
                    (qid, category, 'multiple_choice' if qid == 'q2' else 'single_choice', f'题目 {qid}',
                     json.dumps(options), json.dumps({'correct_option_ids': answers}), '解析',
                     self.teacher, self.teacher, utc_now()))
            if links:
                point = c.execute("SELECT point_id FROM knowledge_points WHERE category_id='linear-algebra-test' ORDER BY sort_order LIMIT 1").fetchone()[0]
                c.execute('INSERT INTO question_knowledge_points VALUES(?,?)', ('q1', point))

    def append(self, qid, score=5):
        return self.service.append(self.sid, self.teacher, [QuizItemInput(questionId=qid, maxScore=score)])

    def test_seed_idempotent_and_empty_with_migrated_bank(self):
        self.assertEqual(seed(self.db)['sectionId'], self.sid)
        view = self.service.view(self.sid, self.teacher)
        self.assertIsNone(view['quiz'])
        self.assertEqual(view['items'], [])
        self.assertTrue(view['questionBank']['ready'])
        self.assertTrue(view['questionBank']['knowledgeReady'])
        self.assertEqual(self.service.candidates(self.sid, self.teacher)['items'], [])
        with self.db.connection() as c:
            self.assertEqual(c.execute('SELECT COUNT(*) FROM sections').fetchone()[0], 1)
            self.assertEqual(c.execute('SELECT category_id FROM courses WHERE course_id=?', (self.cid,)).fetchone()[0], 'linear-algebra-test')
        with self.assertRaises(TeachingError) as error:
            self.append('q1')
        self.assertEqual(error.exception.code, 'QUESTION_NOT_FOUND')

    def test_real_bank_connection_and_category_filter(self):
        self.bank()
        self.assertEqual(self.service.candidates(self.sid, self.teacher)['total'], 0)
        result = self.service.candidates(self.sid, self.teacher, page_size=1, within_scope=False)
        self.assertEqual(result['total'], 2)
        self.assertEqual(result['items'][0]['questionId'], 'q1')
        self.assertTrue(result['items'][0]['knowledgePoints'])
        self.assertEqual(self.service.candidates(self.sid, self.teacher, keyword='q2', within_scope=False)['items'][0]['questionId'], 'q2')
        self.assertEqual(self.service.candidates(self.sid, self.teacher, keyword='%', within_scope=False)['total'], 0)

    def test_create_append_scores_order_and_update_same_quiz(self):
        self.bank()
        first = self.append('q2', 7.5)
        second = self.append('q1', 12)
        self.assertEqual(first['quiz']['quizId'], second['quiz']['quizId'])
        self.assertEqual(first['quiz']['createdAt'], second['quiz']['createdAt'])
        self.assertEqual([(i['questionId'], i['sortOrder'], i['maxScore']) for i in second['items']], [('q2', 1, 7.5), ('q1', 2, 12)])
        self.assertEqual(second['totalScore'], 19.5)
        self.assertEqual(second['items'][1]['options'][1], {'option_id': 'choice-beta', 'text': '乙'})
        self.assertEqual(second['items'][1]['answer'], {'correct_option_ids': ['choice-beta']})
        self.assertEqual(second['items'][1]['correctOptionIds'], ['choice-beta'])
        self.assertEqual(second['items'][0]['correctOptionIds'], ['choice-alpha', 'choice-gamma'])
        self.assertTrue(all(i['assigned'] for i in self.service.candidates(self.sid, self.teacher)['items']))

    def test_batch_validation_rolls_back_quiz_and_items(self):
        self.bank()
        for qid in ('missing', 'q3'):
            with self.assertRaises(TeachingError):
                self.service.append(self.sid, self.teacher, [QuizItemInput(questionId='q1', maxScore=5), QuizItemInput(questionId=qid, maxScore=5)])
            self.assertIsNone(self.service.view(self.sid, self.teacher)['quiz'])
        self.append('q1')
        with self.assertRaises(TeachingError):
            self.append('q1', 20)
        self.assertEqual(self.service.view(self.sid, self.teacher)['totalScore'], 5)

    def test_missing_knowledge_links_and_missing_question_after_binding(self):
        self.bank(links=False)
        with self.db.transaction() as c:
            c.execute('DROP TABLE question_knowledge_points')
        view = self.append('q1')
        self.assertTrue(view['questionBank']['ready'])
        self.assertFalse(view['questionBank']['knowledgeReady'])
        with self.db.transaction() as c:
            c.execute('DROP TABLE questions')
        view = self.service.view(self.sid, self.teacher)
        self.assertEqual(len(view['items']), 1)
        self.assertFalse(view['items'][0]['questionAvailable'])
        self.assertEqual(view['totalScore'], 5)

    def test_missing_bank_is_still_reported_without_creating_quiz(self):
        with self.db.transaction() as c:
            c.execute('DROP TABLE question_knowledge_points')
            c.execute('DROP TABLE questions')
        self.assertFalse(self.service.view(self.sid, self.teacher)['questionBank']['ready'])
        self.assertEqual(self.service.candidates(self.sid, self.teacher)['items'], [])
        with self.assertRaises(TeachingError) as error:
            self.append('q1')
        self.assertEqual(error.exception.code, 'QUESTION_BANK_UNAVAILABLE')
        self.assertIsNone(self.service.view(self.sid, self.teacher)['quiz'])

    def test_question_creation_api_is_immediately_available_for_quiz(self):
        from backend.app.main import create_app
        app = create_app(self.db.settings, resource_store=object(), analysis_client=object(), start_worker=False)
        with self.db.connection() as c:
            point = c.execute("SELECT point_id FROM knowledge_points WHERE category_id='linear-algebra-test' LIMIT 1").fetchone()[0]
        with TestClient(app) as client:
            self.assertEqual(client.post('/api/auth/login', json={
                'username': 'teacher', 'password': 'Teacher123!', 'role': 'teacher',
            }).status_code, 200)
            created = client.post('/api/resources/questions', json={
                'categoryId': 'linear-algebra-test', 'questionType': 'single_choice', 'stem': '从录题到组卷',
                'options': [{'optionId': 'internal-uuid-one', 'text': '甲'}, {'optionId': 'internal-uuid-two', 'text': '乙'}],
                'correctOptionIds': ['internal-uuid-two'], 'knowledgePointIds': [point],
                'explanation': '选择第二项', 'confirmed': True,
            })
            self.assertEqual(created.status_code, 201, created.text)
            qid = created.json()['questionId']
            url = f'/api/teacher/sections/{self.sid}/quiz'
            self.assertEqual(client.get(url + '/questions').json()['total'], 0)
            candidates = client.get(url + '/questions', params={'withinScope': False}).json()
            self.assertEqual(candidates['total'], 1)
            self.assertEqual(candidates['items'][0]['questionId'], qid)
            self.assertEqual(candidates['items'][0]['correctOptionIds'], ['internal-uuid-two'])
            saved = client.post(url + '/items', json={'items': [{'questionId': qid, 'maxScore': 9.5}]})
            self.assertEqual(saved.status_code, 201, saved.text)
            self.assertEqual(client.get(url).json()['items'][0]['knowledgePoints'][0]['pointId'], point)
            self.assertEqual(client.get(url).json()['totalScore'], 9.5)
            with self.db.connection() as c:
                self.assertEqual(c.execute('SELECT count(*) FROM quizzes WHERE section_id=?', (self.sid,)).fetchone()[0], 1)
                self.assertEqual(c.execute('SELECT max_score FROM quiz_items WHERE question_id=?', (qid,)).fetchone()[0], 9.5)

    def test_published_courses_allow_quiz_maintenance_by_course_owner(self):
        self.bank()
        for method in (self.service.view, self.service.candidates):
            with self.assertRaises(TeachingError) as error:
                method(self.sid, 'another-teacher')
            self.assertEqual(error.exception.status, 403)
        self.app.state.teaching_service.publish_course(self.cid, self.teacher)
        self.assertTrue(self.service.view(self.sid, self.teacher)['editable'])
        self.append('q1', 7.5)
        view = self.append('q2', 12)
        self.assertEqual([(item['sortOrder'], item['maxScore']) for item in view['items']], [(1, 7.5), (2, 12)])
        self.assertEqual(view['totalScore'], 19.5)
        with self.db.connection() as c:
            self.assertEqual(c.execute('SELECT status FROM courses WHERE course_id=?', (self.cid,)).fetchone()[0], 'published')
        with self.assertRaises(TeachingError) as error:
            self.service.append(self.sid, 'another-teacher', [QuizItemInput(questionId='q1', maxScore=5)])
        self.assertEqual(error.exception.status, 403)

    def test_quiz_changes_publication_hash_and_section_revision(self):
        self.bank()
        with self.db.connection() as c:
            before = self.app.state.teaching_service._arrangement_hash(c, self.cid)
        with self.db.transaction() as c:
            c.execute('UPDATE sections SET revision=1 WHERE section_id=?', (self.sid,))
        self.append('q1')
        with self.db.connection() as c:
            after = self.app.state.teaching_service._arrangement_hash(c, self.cid)
            self.assertEqual(c.execute('SELECT revision FROM sections WHERE section_id=?', (self.sid,)).fetchone()[0], 2)
        self.assertNotEqual(before, after)

    def test_http_roles_and_invalid_scores(self):
        self.bank()
        with TestClient(self.app) as client:
            url = f'/api/teacher/sections/{self.sid}/quiz'
            self.assertEqual(client.get(url).status_code, 401)
            login = self.app.state.auth_service.login({'username': 'student', 'password': 'Student123!', 'role': 'student'}, 'test')
            from backend.app.core.auth import COOKIE
            client.cookies.set(COOKIE, login[1])
            self.assertEqual(client.get(url).status_code, 403)
            teacher = self.app.state.auth_service.login({'username': 'teacher', 'password': 'Teacher123!', 'role': 'teacher'}, 'test')
            client.cookies.set(COOKIE, teacher[1])
            for invalid in (0, -1, 'NaN', 'Infinity'):
                response = client.post(url + '/items', json={'items': [{'questionId': 'q1', 'maxScore': invalid}]})
                self.assertEqual(response.status_code, 422)
            self.assertEqual(client.post(url + '/items', json={'items': [{'questionId': 'q1', 'maxScore': 8}]}).status_code, 201)
            self.assertEqual(client.get(url).json()['totalScore'], 8)
