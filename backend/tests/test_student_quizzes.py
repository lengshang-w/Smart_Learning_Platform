import json
import sqlite3
import unittest
from concurrent.futures import ThreadPoolExecutor
from types import SimpleNamespace as NS

from fastapi import HTTPException
from fastapi.testclient import TestClient
import test_quizzes as fixtures
from backend.app.core.auth import COOKIE
from backend.app.modules.student.enrollment import EnrollmentService
from backend.app.modules.student.quizzes import StudentQuizService
from backend.app.modules.student.router import router, QuizWriteInput


class StudentQuizTests(unittest.TestCase):
    def setUp(self):
        fixtures.QuizTests.setUp(self)
        fixtures.QuizTests.bank(self)
        fixtures.QuizTests.append(self,'q1',5)
        view=fixtures.QuizTests.append(self,'q2',7.5)
        self.qid=view['quiz']['quizId']
        self.teaching=self.app.state.teaching_service
        self.teaching.publish_course(self.cid,self.teacher)
        self.enrollment=EnrollmentService(self.db,self.teaching)
        self.enrollment.add(self.cid,'demo-student',self.teacher)
        self.student=StudentQuizService(self.db)
        self.app.include_router(router)

    def start(self,key='start'):
        return self.student.start('demo-student',self.qid,key)

    def payload(self,revision=1,single=None,multiple=None):
        return QuizWriteInput(revision=revision,answers=[dict(questionId='q1',selectedOptionIds=single or []),
            dict(questionId='q2',selectedOptionIds=multiple or [])])

    def test_start_idempotency_and_parallel_open_attempt(self):
        with ThreadPoolExecutor(2) as pool:
            results=list(pool.map(self.start,['key-a','key-b']))
        self.assertEqual(results[0]['attemptId'],results[1]['attemptId'])
        self.assertEqual(self.start('key-a')['attemptId'],results[0]['attemptId'])
        self.assertNotIn('correctOptionIds',results[0]['paper']['items'][0])
        self.assertNotIn('explanation',results[0]['paper']['items'][0])
        self.student.write('demo-student',results[0]['attemptId'],self.payload(),True)
        self.assertEqual(self.start('key-b')['attemptId'],results[0]['attemptId'])
        with self.db.connection() as c:
            self.assertEqual(c.execute('SELECT count(*) FROM quiz_attempts').fetchone()[0],1)

    def test_grading_exact_subset_wrong_and_blank(self):
        for single,multiple,expected in [(['choice-beta'],['choice-alpha','choice-gamma'],12.5),
                (['choice-beta'],['choice-alpha'],8.75), ([],['choice-alpha','choice-beta'],0),([],[],0)]:
            attempt=self.start(str(expected)+str(multiple))
            result=self.student.write('demo-student',attempt['attemptId'],self.payload(single=single,multiple=multiple),True)
            self.assertEqual(result['totalScore'],expected)
            self.assertEqual(len(result['answers']),2)
            with self.db.connection() as c:
                row=c.execute('SELECT * FROM quiz_attempts WHERE attempt_id=?',(attempt['attemptId'],)).fetchone()
                self.assertEqual(row['total_score'],expected)
                self.assertEqual(row['status'],'submitted')
                self.assertEqual(sum(a['score'] for a in json.loads(row['answers_json'])),expected)

    def test_snapshot_survives_teacher_changes_and_submission_is_immutable(self):
        attempt=self.start()
        with self.db.transaction() as c:
            c.execute('UPDATE quiz_items SET max_score=100 WHERE quiz_id=?',(self.qid,))
            c.execute("DELETE FROM quiz_items WHERE quiz_id=? AND question_id='q2'",(self.qid,))
        result=self.student.write('demo-student',attempt['attemptId'],self.payload(single=['choice-beta'],multiple=['choice-alpha']),True)
        self.assertEqual(result['totalMaxScore'],12.5)
        self.assertEqual(result['totalScore'],8.75)
        self.assertEqual(len(result['paper']['items']),2)
        with self.db.transaction() as c:
            with self.assertRaises(sqlite3.IntegrityError):c.execute("UPDATE quiz_attempts SET total_score=0")
            with self.assertRaises(sqlite3.IntegrityError):c.execute("DELETE FROM quiz_attempts")
        newer=self.start('retake')
        self.assertEqual(newer['totalMaxScore'],100)
        self.assertNotEqual(newer['attemptId'],attempt['attemptId'])

    def test_save_restore_stale_version_and_invalid_options(self):
        a=self.start()
        saved=self.student.write('demo-student',a['attemptId'],self.payload(single=['choice-beta']))
        self.assertEqual(saved['revision'],2)
        self.assertEqual(self.student.get('demo-student',a['attemptId'])['answers'],saved['answers'])
        for data in [self.payload(),self.payload(2,single=['made-up']),self.payload(2,single=['choice-alpha','choice-beta']),
                QuizWriteInput(revision=2,answers=[dict(questionId='q1',selectedOptionIds=[])]*2)]:
            with self.assertRaises(HTTPException):self.student.write('demo-student',a['attemptId'],data,True)
        self.assertEqual(self.student.get('demo-student',a['attemptId'])['revision'],2)
        result=self.student.write('demo-student',a['attemptId'],QuizWriteInput(revision=2,answers=[]),True)
        self.assertEqual(result['totalScore'],0)
        self.assertTrue(all(x['answer']['selected_option_ids']==[] for x in result['answers']))

    def test_retry_after_lost_response_and_different_answers_conflict(self):
        a=self.start()
        payload=self.payload(multiple=['choice-alpha','choice-gamma'])
        first=self.student.write('demo-student',a['attemptId'],payload,True)
        payload.answers[1].selectedOptionIds.reverse()
        retry=self.student.write('demo-student',a['attemptId'],payload,True)
        self.assertEqual(first,retry)
        with self.assertRaises(HTTPException) as error:self.student.write('demo-student',a['attemptId'],self.payload(),True)
        self.assertEqual(error.exception.status_code,409)
        with self.db.connection() as c:
            self.assertEqual(c.execute('SELECT count(submission_order) FROM quiz_attempts').fetchone()[0],1)

    def test_parallel_submit_commits_once(self):
        a=self.start()
        with ThreadPoolExecutor(2) as pool:
            results=list(pool.map(lambda _:self.student.write('demo-student',a['attemptId'],self.payload(),True),range(2)))
        self.assertEqual(results[0],results[1])
        self.assertEqual(results[0]['submissionOrder'],1)

    def test_failed_commit_has_no_partial_result(self):
        a=self.start()
        with self.db.transaction() as c:
            c.execute("CREATE TRIGGER fail_quiz BEFORE UPDATE ON quiz_attempts WHEN NEW.status='submitted' BEGIN SELECT RAISE(ABORT,'simulated write failure'); END;")
        with self.assertRaises(sqlite3.IntegrityError):self.student.write('demo-student',a['attemptId'],self.payload(),True)
        result=self.student.get('demo-student',a['attemptId'])
        self.assertEqual(result['status'],'in_progress')
        self.assertIsNone(result['totalScore'])
        self.assertEqual(result['answers'],[])

    def test_membership_unpublished_and_ownership(self):
        a=self.start()
        with self.assertRaises(HTTPException) as error:self.student.get('demo-teacher',a['attemptId'])
        self.assertEqual(error.exception.status_code,404)
        self.teaching.unpublish_course(self.cid)
        with self.assertRaises(HTTPException):self.student.write('demo-student',a['attemptId'],self.payload(),True)
        self.teaching.publish_course(self.cid,self.teacher)
        self.enrollment.leave('demo-student',self.cid,1)
        with self.assertRaises(HTTPException):self.student.catalog('demo-student',self.cid)
        self.enrollment.add(self.cid,'demo-student',self.teacher,2)
        with self.assertRaises(HTTPException):self.student.write('demo-student',a['attemptId'],self.payload(),True)
        newer=self.start('after-rejoin')
        self.assertNotEqual(newer['attemptId'],a['attemptId'])
        with self.db.connection() as c:
            self.assertEqual(c.execute('SELECT validity FROM quiz_attempts WHERE attempt_id=?',(a['attemptId'],)).fetchone()[0],'invalid')

    def test_http_auth_and_no_client_scores(self):
        with TestClient(self.app) as client:
            start=f'/api/student/quizzes/{self.qid}/attempts'
            self.assertEqual(client.post(start,json={'requestKey':'http'}).status_code,401)
            token=self.app.state.auth_service.login(dict(username='student',password='Student123!',role='student'),'fixture')[1]
            client.cookies.set(COOKIE,token)
            result=client.post(start,json={'requestKey':'http'})
            self.assertEqual(result.status_code,200,result.text)
            url='/api/student/quiz-attempts/'+result.json()['attemptId']
            invalid=client.post(url+'/submit',json={'revision':1,'answers':[],'totalScore':100})
            self.assertEqual(invalid.status_code,422)
            save=client.put(url+'/answers',json=self.payload().model_dump())
            self.assertEqual(save.status_code,200,save.text)
            submit=client.post(url+'/submit',json=self.payload(2).model_dump())
            self.assertEqual(submit.status_code,200,submit.text)
            self.assertEqual(client.get(url).json(),submit.json())
            self.assertEqual(client.get(f'/api/student/courses/{self.cid}/quizzes').json()['items'][0]['attempts'][0]['totalScore'],0)

    def test_decimal_scores(self):
        with self.db.transaction() as c:
            c.execute("UPDATE quiz_items SET max_score=0.1 WHERE question_id='q1'")
            c.execute("UPDATE quiz_items SET max_score=0.2 WHERE question_id='q2'")
        a=self.start()
        result=self.student.write('demo-student',a['attemptId'],self.payload(single=['choice-beta'],multiple=['choice-alpha','choice-gamma']),True)
        self.assertEqual(result['totalScore'],.3)
        self.assertEqual(result['totalMaxScore'],.3)

    def test_http_answer_visibility_for_all_draft_and_submitted_responses(self):
        def hidden(response):
            self.assertEqual(response.status_code,200,response.text)
            body=response.json()
            self.assertEqual(body['status'],'in_progress')
            for item in body['paper']['items']:
                self.assertNotIn('correctOptionIds',item)
                self.assertNotIn('explanation',item)
                self.assertTrue(item['stem'])
                self.assertTrue(item['options'])
            return body
        with TestClient(self.app) as client:
            token=self.app.state.auth_service.login(dict(username='student',password='Student123!',role='student'),'visibility')[1]
            client.cookies.set(COOKIE,token)
            start=f'/api/student/quizzes/{self.qid}/attempts'
            draft=hidden(client.post(start,json={'requestKey':'visibility'}))
            url='/api/student/quiz-attempts/'+draft['attemptId']
            hidden(client.post(start,json={'requestKey':'visibility'}))
            hidden(client.post(start,json={'requestKey':'alias'}))
            hidden(client.get(url))
            saved=hidden(client.put(url+'/answers',json=self.payload(single=['choice-beta']).model_dump()))
            self.assertEqual(saved['answers'][0]['answer']['selected_option_ids'],['choice-beta'])
            hidden(client.get(url))
            with self.db.connection() as c:
                snapshot=json.loads(c.execute('SELECT paper_snapshot_json FROM quiz_attempts WHERE attempt_id=?',(draft['attemptId'],)).fetchone()[0])
            self.assertEqual(snapshot['items'][0]['correctOptionIds'],['choice-beta'])
            self.assertEqual(snapshot['items'][0]['explanation'],'解析')
            payload=self.payload(saved['revision'],single=['choice-beta'],multiple=['choice-alpha']).model_dump()
            result=client.post(url+'/submit',json=payload)
            self.assertEqual(result.status_code,200,result.text)
            result=result.json()
            self.assertEqual(result['totalScore'],8.75)
            for item in result['paper']['items']:
                self.assertTrue(item['correctOptionIds'])
                self.assertIn('explanation',item)
            self.assertEqual(client.get(url).json(),result)
            self.assertEqual(client.post(url+'/submit',json=payload).json(),result)
            self.assertEqual(client.post(start,json={'requestKey':'alias'}).json(),result)
            hidden(client.post(start,json={'requestKey':'new-attempt'}))
