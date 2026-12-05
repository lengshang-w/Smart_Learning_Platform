import json
import unittest
from datetime import datetime, timedelta, timezone
from types import SimpleNamespace as NS

from fastapi import HTTPException
from fastapi.testclient import TestClient

import test_quiz_pathway as fixture
from test_teaching import seed_video
from backend.app.modules.student.inquiry import InquiryInput, submit
from backend.app.modules.student.router import QuizWriteInput
from backend.app.core.auth import COOKIE
from backend.app.modules.teaching.models import QuizItemInput


class AdvancedPortraitTests(unittest.TestCase):
    def setUp(self):
        fixture.QuizPathwayTests.setUp(self)
        self.app.state.learning_service = self.learning

    def test_student_inquiry_readback_default_revisions_and_teacher_portrait(self):
        def data(revision=1, suffix='first', complete=True):
            return InquiryInput(courseId=self.cid, revision=revision, title='探究任务',
                responses={key: [f'{suffix}-{key}-{i}-完整的过程证据描述' if complete else '' for i in range(4)]
                           for key in ('question', 'plan', 'evidence', 'reflection')})
        before = self.learning.portrait('demo-student')
        self.assertTrue(before['radar'][-1]['isDefault'])
        self.assertEqual(before['radar'][-1]['displayValue'], 50)
        with TestClient(self.app) as client:
            url = '/api/student/inquiry-tasks/task-1/submissions'
            self.assertEqual(client.post(url, json=data().model_dump()).status_code, 401)
            token = self.app.state.auth_service.login(dict(username='student', password='Student123!', role='student'), 'test')[1]
            client.cookies.set(COOKIE, token)
            response = client.post(url, json=data().model_dump())
            self.assertEqual(response.status_code, 200, response.text)
            self.assertEqual(client.post(url, json=data().model_dump()).json(), response.json())
            self.assertEqual(client.post('/api/student/inquiry-tasks/copy/submissions', json=data().model_dump()).status_code, 409)
            self.assertEqual(len(client.get('/api/student/inquiry-tasks').json()['tasks']), 1)
        self.assertIsNone(self.learning.portrait('demo-student')['inquirySummary']['axis']['value'])
        zero = data(suffix='zero', complete=False)
        zero.responses.question[0] = '短文本'
        submit(self.db, 'demo-student', 'task-2', zero)
        two = self.learning.portrait('demo-student')
        self.assertEqual(two['inquirySummary']['axis']['value'], 50)
        self.assertFalse(two['inquirySummary']['axis']['isDefault'])
        submit(self.db, 'demo-student', 'task-2', data(2, 'updated'))
        newer = self.learning.portrait('demo-student')
        self.assertEqual(newer['inquirySummary']['axis']['value'], 100)
        self.assertEqual(len(newer['inquirySummary']['tasks']), 2)
        self.assertEqual(self.learning.portrait('demo-student')['snapshotId'], newer['snapshotId'])
        with TestClient(self.app) as client:
            token = self.app.state.auth_service.login(dict(username='teacher', password='Teacher123!', role='teacher'), 'test')[1]
            client.cookies.set(COOKIE, token)
            result = client.get('/api/teacher/students/demo-student/portrait')
            self.assertEqual(result.status_code, 200, result.text)
            self.assertEqual(result.json()['radar'], newer['radar'])
            self.assertEqual(client.post('/api/student/inquiry-tasks/teacher/submissions', json=data().model_dump()).status_code, 403)
        with self.assertRaises(HTTPException):
            submit(self.db, 'demo-admin', 'other', data())
        with self.db.connection() as c:
            old = json.loads(c.execute('SELECT content_json FROM student_portrait_snapshots WHERE snapshot_id=?',
                                      (two['snapshotId'],)).fetchone()[0])
            self.assertEqual(old['inquirySummary']['axis']['value'], 50)
        self.learning.now = lambda: int((datetime.now(timezone.utc) + timedelta(days=91)).timestamp()*1000)
        expired = self.learning.portrait('demo-student')['inquirySummary']['axis']
        self.assertIsNone(expired['value'])
        self.assertEqual(expired['displayValue'], 50)

    def test_independent_knowledge_evidence_and_coverage(self):
        self.teaching.unpublish_course(self.cid)
        with self.db.transaction() as c:
            points = list(c.execute("SELECT point_id,name FROM knowledge_points WHERE category_id='linear-algebra-test' ORDER BY point_id LIMIT 3"))
            original = dict(c.execute("SELECT * FROM questions WHERE question_id='q1'").fetchone())
            c.execute('DELETE FROM quiz_items WHERE quiz_id=?', (self.qid,))
            for index, point in enumerate(points):
                for sample in range(3):
                    qid = f'knowledge-{index}-{sample}'
                    row = {**original, 'question_id': qid, 'stem': qid}
                    c.execute(f"INSERT INTO questions ({','.join(row)}) VALUES ({','.join('?' for _ in row)})", tuple(row.values()))
                    c.execute('INSERT INTO question_knowledge_points VALUES (?,?)', (qid, point[0]))
            chapter = c.execute('SELECT chapter_id FROM sections WHERE section_id=?', (self.sid,)).fetchone()[0]
        seed_video(self.db, 'scope-video', published=True)
        self.teaching.bind_videos(self.sid, ['scope-video'], ['scope-video'])
        self.learning.formal_video = lambda video: dict(video_knowledge_point_ids=[p[0] for p in points],
            video_knowledge_points=[p[1] for p in points], knowledge_point_source='formal')
        second = self.teaching.create_section(self.cid, NS(chapter_id=chapter, title='第二评估', sort_order=2))['sectionId']
        first_ids = [f'knowledge-{i}-{j}' for i in range(3) for j in range(2)]
        second_ids = [f'knowledge-{i}-2' for i in range(3)]
        self.service.append(self.sid, self.teacher, [QuizItemInput(questionId=qid, maxScore=1) for qid in first_ids])
        q2 = self.service.append(second, self.teacher, [QuizItemInput(questionId=qid, maxScore=1) for qid in second_ids])['quiz']['quizId']
        self.teaching.publish_course(self.cid, self.teacher)
        fixture.QuizPathwayTests.complete_video(self, 'scope-video')
        def submit(quiz, ids, key, correct=True):
            attempt = self.student.start('demo-student', quiz, key)
            self.student.write('demo-student', attempt['attemptId'], QuizWriteInput(revision=1,
                answers=[dict(questionId=qid, selectedOptionIds=['choice-beta'] if correct else []) for qid in ids]), True)
        submit(self.qid, first_ids, 'first')
        self.assertIsNone(self.learning.portrait('demo-student')['knowledgeSummary']['axis']['value'])
        submit(self.qid, first_ids, 'retry')
        self.assertIsNone(self.learning.portrait('demo-student')['knowledgeSummary']['axis']['value'])
        submit(q2, second_ids, 'second')
        portrait = self.learning.portrait('demo-student')
        self.assertEqual(portrait['knowledgeSummary']['axis']['value'], 100)
        self.assertEqual(portrait['knowledgeSummary']['coverage'], 1)
        self.assertEqual(portrait['knowledgeSummary']['readyPointCount'], 3)
        self.assertEqual([p['evidenceCount'] for p in portrait['knowledgeSummary']['points']], [3, 3, 3])
        old_snapshot = portrait['snapshotId']
        submit(self.qid, first_ids, 'worse', correct=False)
        worse = self.learning.portrait('demo-student')
        self.assertEqual(worse['knowledgeSummary']['axis']['value'], 33.33)
        self.assertEqual([p['evidenceCount'] for p in worse['knowledgeSummary']['points']], [3, 3, 3])
        submit(self.qid, first_ids, 'improved')
        self.assertEqual(self.learning.portrait('demo-student')['knowledgeSummary']['axis']['value'], 100)
        with self.db.connection() as c:
            saved = json.loads(c.execute('SELECT content_json FROM student_portrait_snapshots WHERE snapshot_id=?', (old_snapshot,)).fetchone()[0])
        self.assertEqual(saved['knowledgeSummary']['axis']['value'], 100)
        self.learning.formal_video = lambda video: {}
        self.assertIsNone(self.learning.portrait('demo-student')['knowledgeSummary']['axis']['value'])

    def test_multitag_question_uses_original_score_for_each_point_and_keeps_latest_result(self):
        self.teaching.unpublish_course(self.cid)
        fixture.QuizPathwayTests.link(self, self.pid)
        fixture.QuizPathwayTests.link(self, self.pid2)
        seed_video(self.db, 'multitag-scope', published=True)
        self.teaching.bind_videos(self.sid, ['multitag-scope'], ['multitag-scope'])
        self.teaching.publish_course(self.cid, self.teacher)
        self.learning.formal_video = lambda video: dict(
            video_knowledge_point_ids=[self.pid, self.pid2],
            video_knowledge_points=['知识点一', '知识点二'], knowledge_point_source='formal')
        fixture.QuizPathwayTests.complete_video(self, 'multitag-scope')

        before = fixture.QuizPathwayTests.start(self, 'multitag-first')
        result = self.student.write('demo-student', before['attemptId'],
            fixture.QuizPathwayTests.payload(self, single=['choice-beta'], multiple=['choice-alpha', 'choice-gamma']), True)
        self.assertEqual(result['totalScore'], 12.5)
        retry = fixture.QuizPathwayTests.start(self, 'multitag-retry')
        result = self.student.write('demo-student', retry['attemptId'],
            fixture.QuizPathwayTests.payload(self, single=['choice-beta'], multiple=['choice-alpha']), True)
        self.assertEqual(result['totalScore'], 8.75)

        # Recompute from already-submitted attempts, as when reading data after a rule upgrade.
        self.learning.now = lambda: int((datetime.now(timezone.utc) + timedelta(days=1)).timestamp() * 1000)
        portrait = self.learning.portrait('demo-student')
        points = {item['pointId']: item for item in portrait['knowledgeSummary']['points']}
        for point_id in (self.pid, self.pid2):
            rows = [row for row in points[point_id]['evidence'] if row['questionId'] == 'q2']
            self.assertEqual(len(rows), 1)
            self.assertEqual((rows[0]['score'], rows[0]['maxScore']), (3.75, 7.5))
            self.assertEqual(rows[0]['attemptId'], retry['attemptId'])
            self.assertEqual(rows[0]['knowledgePointCount'], 2)

        self.assertEqual(self.student.get('demo-student', before['attemptId'])['totalScore'], 12.5)
        self.assertEqual(self.student.get('demo-student', retry['attemptId'])['totalScore'], 8.75)
