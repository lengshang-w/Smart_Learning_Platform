"""Real quiz submissions -> frozen question evidence -> persisted learning path."""
import json
import unittest
from types import SimpleNamespace as NS
from unittest.mock import patch

import test_student_quizzes as fixture
from backend.app.modules.student.assessments import AssessmentGateway
from backend.app.modules.student.pathway import PathwayService
from backend.app.modules.student.service import LearningService
from backend.app.modules.resources.publication import PublicationService
from test_teaching import seed_video
from backend.app.modules.teaching.models import SectionInput, QuizItemInput


class QuizPathwayTests(unittest.TestCase):
    start = fixture.StudentQuizTests.start
    payload = fixture.StudentQuizTests.payload

    def setUp(self):
        fixture.StudentQuizTests.setUp(self)
        self.gateway = AssessmentGateway(self.db)
        self.learning = LearningService(self.db, PublicationService(self.db))
        self.path = PathwayService(self.db, self.learning)
        with self.db.connection() as c:
            self.pid = c.execute("SELECT point_id FROM question_knowledge_points WHERE question_id='q1'").fetchone()[0]
            self.pid2 = c.execute("SELECT point_id FROM knowledge_points WHERE category_id='linear-algebra-test' AND point_id<>? LIMIT 1", (self.pid,)).fetchone()[0]

    def report(self):
        return next(r for r in self.gateway.read('demo-student')['assessmentSummary'] if r['courseId']==self.cid)

    def submit(self, key='a', single=None, multiple=None):
        attempt=self.start(key)
        return self.student.write('demo-student',attempt['attemptId'],self.payload(single=single,multiple=multiple),True)

    def link(self, pid):
        with self.db.transaction() as c:
            c.execute("INSERT INTO question_knowledge_points VALUES ('q2',?)", (pid,))

    def test_equal_question_weight_multitag_and_snapshot_survives_changes(self):
        self.link(self.pid)
        self.link(self.pid2)
        result=self.submit(single=['choice-beta'])
        points={p['pointId']:p for p in self.report()['points']}
        self.assertEqual(points[self.pid]['percentage'],50)  # NOT 5/12.5=40%
        self.assertEqual(points[self.pid2]['percentage'],0)
        self.assertEqual(points[self.pid]['questionCount'],2)
        self.assertEqual(points[self.pid]['quizCount'],1)
        self.assertEqual({e['attemptId'] for e in points[self.pid]['evidence']},{result['attemptId']})
        before=self.report()
        with self.db.transaction() as c:
            c.execute("UPDATE quiz_items SET max_score=99 WHERE quiz_id=?",(self.qid,))
            c.execute("DELETE FROM quiz_items WHERE quiz_id=? AND question_id='q2'",(self.qid,))
        self.assertEqual(self.report(),before)

    def test_latest_whole_attempt_not_best_score_and_draft_does_not_override(self):
        self.link(self.pid)
        first=self.submit(single=['choice-beta'],multiple=['choice-alpha','choice-gamma'])
        draft=self.start('draft')
        self.student.write('demo-student',draft['attemptId'],self.payload())
        self.assertEqual(self.report()['points'][0]['percentage'],100)
        self.assertEqual(self.report()['tests'][0]['attemptId'],first['attemptId'])
        self.student.write('demo-student',draft['attemptId'],self.payload(2),True)
        self.assertEqual(self.report()['points'][0]['percentage'],0)
        self.assertEqual(self.report()['tests'][0]['attemptId'],draft['attemptId'])
        invalid=self.start('invalid')
        with self.db.transaction() as c:
            c.execute("UPDATE quiz_attempts SET validity='invalid' WHERE attempt_id=?",(invalid['attemptId'],))
        self.assertEqual(self.report()['tests'][0]['attemptId'],draft['attemptId'])

    def test_real_evidence_suppresses_legacy_even_unmapped_questions(self):
        with self.db.transaction() as c:
            c.execute('INSERT INTO student_assessment_results VALUES (?,?,?,?,?,?,?,?,?,?,?)',
                ('demo','demo-student',self.cid,'demo','虚拟测验',1,0,100,'final','demo','2026-11-12'))
            c.execute('INSERT INTO student_assessment_point_scores VALUES (?,?,?,?)',('demo',self.pid2,0,100))
        self.submit(single=['choice-beta'])
        report=self.report()
        self.assertEqual([p['pointId'] for p in report['points']],[self.pid])
        self.assertEqual(report['points'][0]['percentage'],100)
        self.assertEqual(report['tests'][0]['unmappedQuestionCount'],1)
        self.assertEqual(len(report['unmappedQuizzes']),1)
        with self.db.transaction() as c:
            c.execute("DELETE FROM quiz_items WHERE quiz_id=? AND question_id='q1'",(self.qid,))
        attempt=self.start('unmapped')
        self.student.write('demo-student',attempt['attemptId'],NS(revision=1,answers=[]),True)
        self.assertEqual(self.report()['points'],[])
        self.assertEqual(self.path.current('demo-student')['tasks'],[])

    def test_course_access_and_student_scope(self):
        self.submit()
        self.assertEqual(self.gateway.read('demo-teacher')['assessmentSummary'],[])
        self.teaching.unpublish_course(self.cid)
        self.assertEqual(self.gateway.read('demo-student')['assessmentSummary'],[])
        self.teaching.publish_course(self.cid,self.teacher)
        self.enrollment.leave('demo-student',self.cid,1)
        self.assertEqual(self.gateway.read('demo-student')['assessmentSummary'],[])

    def test_formal_submission_refreshes_persisted_path_and_removes_resolved_weakness(self):
        self.assertEqual(self.path.current('demo-student')['tasks'],[])
        self.submit()
        weak=self.path.current('demo-student')
        self.assertEqual(len(weak['tasks']),1)
        task=weak['tasks'][0]
        self.assertEqual(task['focusPointIds'],[self.pid])
        self.assertEqual(task['assessmentEvidence'][0]['percentage'],0)
        self.assertNotIn('videoId',task)  # Missing C video mapping stays explicit.
        with self.db.connection() as c:
            stored=json.loads(c.execute('SELECT content_json FROM student_learning_paths WHERE student_id=?',('demo-student',)).fetchone()[0])
        self.assertEqual(stored['assessmentSummary'],weak['assessmentSummary'])
        self.submit('passed',single=['choice-beta'])
        passed=self.path.current('demo-student')
        self.assertGreater(passed['revision'],weak['revision'])
        self.assertEqual(passed['tasks'],[])

    def test_checked_task_retained_without_claiming_still_weak(self):
        self.submit()
        weak=self.path.current('demo-student')
        self.path.current('demo-student',toggle=NS(taskKey=weak['tasks'][0]['taskKey'],checked=True,revision=weak['revision']))
        self.submit('passed',single=['choice-beta'])
        plan=self.path.current('demo-student')
        self.assertTrue(plan['tasks'][0]['checked'])
        self.assertEqual(plan['assessmentSummary'][0]['points'][0]['status'],'passed')

    def test_formal_video_recommendation_matches_c_point_id(self):
        seed_video(self.db,'quiz-video',published=True)
        self.teaching.unpublish_course(self.cid)
        self.teaching.bind_videos(self.sid,['quiz-video'],['quiz-video'])
        self.teaching.publish_course(self.cid,self.teacher)
        # Only C's external publication boundary is faked; membership/quiz/path use real DB.
        self.learning.formal_video=lambda video:dict(video_knowledge_point_ids=[self.pid],video_knowledge_points=['正式知识点'],knowledge_point_source='formal')
        self.submit()
        plan=self.path.current('demo-student')
        video=next(v for v in plan['videos'] if v['videoId']=='quiz-video')
        self.assertEqual(video['kind'],'review')
        self.assertEqual(video['assessmentEvidence'][0]['evidence'][0]['questionId'],'q1')
        self.assertEqual(video['assessmentEvidence'][0]['matchedVideoCount'],1)

    def test_multiple_quizzes_average_questions_not_quiz_totals(self):
        self.link(self.pid)
        self.submit(single=['choice-beta'])  # ratios 1 and 0
        self.teaching.unpublish_course(self.cid)
        chapter=self.teaching.get_course_tree(self.cid)['chapters'][0]['chapterId']
        section=self.teaching.create_section(self.cid,SectionInput(chapterId=chapter,title='第二测验',sortOrder=2))
        second=self.service.append(section['sectionId'],self.teacher,[QuizItemInput(questionId='q1',maxScore=100)])
        self.teaching.publish_course(self.cid,self.teacher)
        a=self.student.start('demo-student',second['quiz']['quizId'],'second-quiz')
        self.student.write('demo-student',a['attemptId'],NS(revision=1,answers=[NS(questionId='q1',selectedOptionIds=['choice-beta'])]),True)
        point=self.report()['points'][0]
        self.assertEqual(point['percentage'],66.67)  # not 93.33% or average quiz percentages
        self.assertEqual(point['questionCount'],3)
        self.assertEqual(point['quizCount'],2)
        self.assertEqual(point['status'],'passed')

    def test_same_millisecond_submission_uses_stable_order(self):
        with patch('backend.app.modules.student.quizzes.utc_now',return_value='2026-11-14T00:00:00.000Z'):
            self.submit(single=['choice-beta'])
            second=self.submit('second')
        self.assertEqual(self.report()['tests'][0]['attemptId'],second['attemptId'])
        self.assertEqual(self.report()['points'][0]['percentage'],0)

    def test_invalid_submitted_record_never_masks_valid_submission(self):
        valid=self.submit(single=['choice-beta'])
        with self.db.transaction() as c:
            # Simulate an externally imported invalid history row (production rows stay immutable).
            c.execute('''INSERT INTO quiz_attempts(attempt_id,student_id,quiz_id,request_key,started_at,
                submitted_at,submission_order,status,validity,paper_snapshot_json,answers_json,
                total_score,total_max_score,revision,submit_hash)
                SELECT 'invalid-import',student_id,quiz_id,'invalid-import','2099-01-01',
                '2099-01-01',999,status,'invalid',paper_snapshot_json,answers_json,
                total_score,total_max_score,revision,submit_hash FROM quiz_attempts WHERE attempt_id=?''',(valid['attemptId'],))
        self.assertEqual(self.report()['tests'][0]['attemptId'],valid['attemptId'])

    def test_same_knowledge_point_in_other_course_does_not_leak(self):
        with self.db.transaction() as c:
            c.execute('''INSERT INTO courses(course_id,name,status,published_version,category_id,teacher_id,created_at,updated_at)
                SELECT 'other-course','另一个同类课程',status,published_version,category_id,teacher_id,created_at,updated_at
                FROM courses WHERE course_id=?''',(self.cid,))
        self.enrollment.add('other-course','demo-student',self.teacher)
        self.submit()
        scores=self.gateway.read('demo-student')['courseAssessments']
        self.assertEqual(scores[self.cid][self.pid],'failed')
        self.assertEqual(scores['other-course'],{})
