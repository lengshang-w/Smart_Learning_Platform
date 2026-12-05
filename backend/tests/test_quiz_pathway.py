"""Real quiz submissions -> frozen question evidence -> persisted learning path."""
import json
import unittest
from datetime import datetime, timedelta
from types import SimpleNamespace as NS
from unittest.mock import patch
from fastapi import HTTPException

import test_student_quizzes as fixture
from test_pathway import use_target_budget
from backend.app.modules.student.assessments import AssessmentGateway
from backend.app.modules.student.models import EvidenceInput, SessionInput
from backend.app.modules.student.pathway import PathwayService
from backend.app.modules.student.portrait_rules import TZ
from backend.app.modules.student.router import student_resources
from backend.app.modules.student.service import LearningService
from backend.app.modules.resources.publication import PublicationService
from test_teaching import seed_video
from backend.app.modules.teaching.models import SectionInput, QuizItemInput
from backend.app.modules.teaching.gateway import CourseTeachingGateway
from backend.app.modules.student.stage_goals import StageGoalInput
from watch_fixture import seed_watch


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

    def complete_video(self, video):
        self.learning.teaching = CourseTeachingGateway(self.teaching)
        with self.db.connection() as c:
            chapter = c.execute('SELECT chapter_id FROM sections WHERE section_id=?', (self.sid,)).fetchone()[0]
        original = self.learning.formal_video
        with patch.object(self.learning, 'formal_video', side_effect=lambda v, segment=None:
                          {**original(v), 'duration_ms': 60000, 'video_title': v, 'understanding_revision': 1}):
            session = self.learning.start('demo-student', SessionInput(requestKey='finish-'+video,
                videoId=video, source='course', courseId=self.cid, chapterId=chapter, sectionId=self.sid))
            seq = seed_watch(self.db, session, 'watch-finish-' + video)
            self.learning.record('demo-student', EvidenceInput(eventId='finish-'+video, sessionId=session['sessionId'],
                sequence=seq, kind='complete', offsetMs=0, positionMs=60000, activeRanges=[]))

    def test_path_reads_legacy_submitted_snapshot_without_section_title(self):
        attempt = self.start('legacy')
        with self.db.transaction() as c:
            c.execute('DROP TRIGGER quiz_snapshot_immutable')
            c.execute("UPDATE quiz_attempts SET paper_snapshot_json=json_remove(paper_snapshot_json,'$.sectionTitle') "
                      'WHERE attempt_id=?', (attempt['attemptId'],))
        self.student.write('demo-student', attempt['attemptId'], self.payload(), True)
        report = self.report()
        self.assertEqual(report['tests'][0]['attemptId'], attempt['attemptId'])
        self.assertEqual(report['points'][0]['evidence'][0]['sectionTitle'], attempt['paper']['sectionTitle'])
        self.assertEqual(self.path.current('demo-student')['budgetMinutes'],120)

    def test_section_unlock_and_frozen_attempt_survive_added_video(self):
        self.learning.teaching = CourseTeachingGateway(self.teaching)
        self.learning.formal_video = lambda video, segment=None: dict(video_title=video, duration_ms=60000,
            understanding_revision=1, video_knowledge_point_ids=[], video_knowledge_points=[])
        for video in ('gate-a', 'gate-b'):
            seed_video(self.db, video, published=True)
        self.teaching.unpublish_course(self.cid)
        self.teaching.bind_videos(self.sid, ['gate-a'], ['gate-a'])
        with self.db.connection() as c:
            chapter = c.execute('SELECT chapter_id FROM sections WHERE section_id=?', (self.sid,)).fetchone()[0]
        other = self.teaching.create_section(self.cid, NS(chapter_id=chapter, title='另一个小节', sort_order=2))['sectionId']
        self.teaching.bind_videos(other, ['gate-a'], ['gate-a'])
        self.teaching.publish_course(self.cid, self.teacher)

        def finish(section, key):
            session = self.learning.start('demo-student', SessionInput(requestKey=key,
                videoId='gate-a', source='course', courseId=self.cid, chapterId=chapter, sectionId=section))
            seq = seed_watch(self.db, session, 'watch-' + key)
            self.learning.record('demo-student', EvidenceInput(eventId=key, sessionId=session['sessionId'],
                sequence=seq, kind='complete', offsetMs=0, positionMs=60000, activeRanges=[]))

        finish(other, 'wrong-section')
        self.assertFalse(self.student.catalog('demo-student', self.cid)['items'][0]['ready'])
        with self.assertRaises(HTTPException) as denied:
            self.start('locked')
        self.assertEqual(denied.exception.status_code, 409)
        finish(self.sid, 'right-section')
        self.assertTrue(self.student.catalog('demo-student', self.cid)['items'][0]['ready'])
        attempt = self.start('unlocked')
        self.assertEqual(attempt['paper']['unlockEvidence']['completedVideos'], 1)
        self.teaching.unpublish_course(self.cid)
        self.teaching.bind_videos(self.sid, ['gate-a', 'gate-b'], ['gate-a', 'gate-b'])
        self.teaching.publish_course(self.cid, self.teacher)
        self.assertTrue(self.student.catalog('demo-student', self.cid)['items'][0]['resumable'])
        self.assertEqual(self.start('resume')['attemptId'], attempt['attemptId'])
        submitted = self.student.write('demo-student', attempt['attemptId'], self.payload(), True)
        self.assertEqual(submitted['paper']['unlockEvidence'], attempt['paper']['unlockEvidence'])
        self.assertFalse(self.student.catalog('demo-student', self.cid)['items'][0]['ready'])
        with self.assertRaises(HTTPException):
            self.start('retake-needs-new-video')

    def test_stage_goal_requires_valid_quiz_submission_not_draft(self):
        from backend.app.modules.teaching.stage_goals import CourseGoalService, CourseGoalInput
        self.path.now = lambda: datetime(2026, 11, 11, 12, tzinfo=TZ)
        with self.db.connection() as c:
            chapter = c.execute('SELECT chapter_id FROM sections WHERE section_id=?', (self.sid,)).fetchone()[0]
        pending = self.path.current('demo-student', stage_update=('quiz-goal', StageGoalInput(
            courseId=self.cid, chapterIds=[chapter], dueDate='2026-11-20', revision=1)))
        self.assertEqual(pending['weeklyGoals']['items'][0]['completedQuizzes'], 0)
        CourseGoalService(self.db, now=self.path.now).save(self.cid,self.teacher,'teacher-quiz',CourseGoalInput(
            title='教师测验要求',chapterIds=[chapter],dueDate='2026-11-19',revision=1))
        shared=self.path.current('demo-student')
        self.assertEqual(len(shared['tasks']),1)
        self.assertEqual(len(shared['tasks'][0]['goalRefs']),2)
        attempt = self.start('stage-draft')
        self.assertNotEqual(self.path.current('demo-student')['weeklyGoals']['items'][0]['status'], 'completed')
        self.student.write('demo-student', attempt['attemptId'], self.payload(single=['choice-beta']), True)
        result = self.path.current('demo-student')['weeklyGoals']['items'][0]
        self.assertEqual(result['completedQuizzes'], 1)
        self.assertEqual(result['status'], 'completed')
        self.assertTrue(all(g['status']=='completed' and g['completedQuizzes']==1
                            for g in self.path.current('demo-student')['weeklyGoals']['items']))

    def test_weekly_course_goal_quiz_requires_submission_and_reports_overflow(self):
        use_target_budget(self)
        self.path.now = lambda: datetime(2026, 11, 15, 12, tzinfo=TZ)
        with self.db.transaction() as c:
            c.execute("INSERT INTO student_learning_targets VALUES ('short','demo-student','2026-11-01',1,'now')")
        payload = NS(weekKey='2026-11-09', courseId=self.cid, selected=True)
        limited = self.path.current('demo-student', goal_update=payload)
        self.assertEqual(limited['weeklyGoals']['items'][0]['quizCount'], 1)
        self.assertEqual(limited['weekSchedule']['days'][0]['items'], [])
        self.assertEqual(limited['weekSchedule']['unscheduled'][0]['remainingMinutes'], 4)
        self.assertEqual(limited['weekSchedule']['unscheduled'][0]['deadlineAt'], '2026-11-15T23:59:59+08:00')
        with self.db.transaction() as c:
            c.execute("UPDATE student_learning_targets SET minutes=10 WHERE target_id='short'")
        assigned = self.path.current('demo-student')
        self.assertEqual([task['quizId'] for task in assigned['tasks']], [self.qid])
        attempt = self.start('weekly-draft')
        self.assertEqual(self.path.current('demo-student')['weeklyGoals']['items'][0]['completedQuizzes'], 0)
        self.student.write('demo-student', attempt['attemptId'], self.payload(single=['choice-beta']), True)
        completed = self.path.current('demo-student')
        self.assertEqual(completed['weeklyGoals']['items'][0]['completedQuizzes'], 1)
        self.assertTrue(completed['tasks'][0]['confirmedCompletion'])
        self.assertTrue(completed['tasks'][0]['checked'])
        self.assertEqual(completed['today']['scheduledMinutes'], 4)

    def test_weekly_courses_share_budget_and_quiz_waits_for_own_section(self):
        use_target_budget(self)
        clock = datetime(2026, 11, 11, 12, tzinfo=TZ)
        self.path.now = lambda: clock
        self.learning.now = lambda: int(clock.timestamp() * 1000)
        self.learning.teaching = CourseTeachingGateway(self.teaching)
        self.learning.formal_video = lambda video, segment=None: dict(video_title=video, duration_ms=60000,
            understanding_revision=1, video_knowledge_point_ids=[], video_knowledge_points=[])
        for video in ('a-first', 'a-second', 'a-next', 'b-first', 'b-second'):
            seed_video(self.db, video, published=True)
        self.teaching.unpublish_course(self.cid)
        with self.db.transaction() as c:
            chapter = c.execute('SELECT chapter_id FROM sections WHERE section_id=?', (self.sid,)).fetchone()[0]
            c.execute("INSERT INTO student_learning_targets VALUES ('greedy','demo-student','2026-11-01',6,'now')")
        second = self.teaching.create_section(self.cid, NS(chapter_id=chapter, title='同章第二节', sort_order=2))['sectionId']
        next_chapter = self.teaching.create_chapter(self.cid, NS(title='第二章', sort_order=2))['chapterId']
        next_section = self.teaching.create_section(self.cid, NS(chapter_id=next_chapter, title='下一节', sort_order=1))['sectionId']
        for section, video in [(self.sid, 'a-first'), (second, 'a-second'), (next_section, 'a-next')]:
            self.teaching.bind_videos(section, [video], [video])
        self.teaching.publish_course(self.cid, self.teacher)
        other = self.teaching.create_course(NS(name='课程 B', teacher='教师'), self.teacher)['courseId']
        other_chapter = self.teaching.create_chapter(other, NS(title='第一章', sort_order=1))['chapterId']
        other_section = self.teaching.create_section(other, NS(chapter_id=other_chapter, title='第一节', sort_order=1))['sectionId']
        self.teaching.bind_videos(other_section, ['b-first', 'b-second'], ['b-first', 'b-second'])
        self.teaching.publish_course(other, self.teacher)
        self.enrollment.add(other, 'demo-student', self.teacher)

        def plan(goal=None):
            update = NS(courseId=goal, weekKey='2026-11-09', selected=True) if goal else None
            return self.path.current('demo-student', goal_update=update)

        plan(self.cid)
        initial = plan(other)
        days = initial['weekSchedule']['days']
        self.assertEqual({item['videoId'] for item in days[0]['items'] if item.get('videoId')}, {'a-first', 'b-first'})
        self.assertEqual([item['quizId'] for item in days[0]['items'] if item.get('quizId')], [self.qid])
        self.assertTrue(next(item for item in days[0]['items'] if item.get('quizId'))['previewOnly'])
        self.assertEqual(next(item for item in days[0]['items'] if item.get('quizId'))['plannedMinutes'], 4)
        self.assertIn('a-second', [item.get('videoId') for item in days[1]['items']])
        self.assertFalse(any(item.get('quizId') for item in initial['tasks']))

        def finish(section, video):
            session = self.learning.start('demo-student', SessionInput(requestKey=video,
                videoId=video, source='course', courseId=self.cid, chapterId=chapter, sectionId=section))
            seq = seed_watch(self.db, session, 'watch-' + video)
            self.learning.record('demo-student', EvidenceInput(eventId=video, sessionId=session['sessionId'],
                sequence=seq, kind='complete', offsetMs=0, positionMs=60000, activeRanges=[]))

        finish(self.sid, 'a-first')
        midway = plan()
        self.assertTrue(any(item.get('quizId') == self.qid for item in midway['tasks']))
        self.assertFalse(any(item.get('videoId') == 'a-second' for item in midway['tasks']))
        finish(second, 'a-second')
        clock += timedelta(days=1)
        unlocked = plan()
        self.assertEqual(next(item for item in unlocked['tasks'] if not item['checked'])['quizId'], self.qid)
        self.assertFalse(any(item.get('videoId') == 'a-next' for item in unlocked['tasks']))
        self.assertNotIn('a-next', [item['videoId'] for item in unlocked['videos']])
        self.submit('chapter-completed', single=['choice-beta'], multiple=['choice-alpha', 'choice-gamma'])
        submitted = plan()
        self.assertTrue(next(item for item in submitted['tasks'] if item.get('quizId') == self.qid)['checked'])
        self.assertIn('a-next', [item['videoId'] for item in submitted['videos']])
        self.assertIn('a-next', [
            item.get('videoId') for day in submitted['weekSchedule']['days'][1:] for item in day['items']
        ])
        self.assertLessEqual(submitted['today']['scheduledMinutes'], 6)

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
        initial = self.path.current('demo-student')
        self.assertEqual([i['quizId'] for i in initial['tasks']], [self.qid])
        self.submit()
        weak=self.path.current('demo-student')
        pending = [t for t in weak['tasks'] if not t['checked']]
        self.assertEqual(len(pending),1)
        task=pending[0]
        self.assertEqual(task['focusPointIds'],[self.pid])
        self.assertEqual(task['assessmentEvidence'][0]['percentage'],0)
        self.assertNotIn('videoId',task)  # Missing C video mapping stays explicit.
        with self.db.connection() as c:
            stored=json.loads(c.execute('SELECT content_json FROM student_learning_paths WHERE student_id=?',('demo-student',)).fetchone()[0])
        self.assertEqual(stored['assessmentSummary'],weak['assessmentSummary'])
        self.submit('passed',single=['choice-beta'])
        passed=self.path.current('demo-student')
        self.assertGreater(passed['revision'],weak['revision'])
        self.assertEqual([t for t in passed['tasks'] if not t['checked']],[])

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
        self.complete_video('quiz-video')
        self.submit()
        plan=self.path.current('demo-student')
        video=next(v for v in plan['videos'] if v['videoId']=='quiz-video')
        self.assertEqual(video['kind'],'review')
        self.assertEqual(video['assessmentEvidence'][0]['evidence'][0]['questionId'],'q1')
        self.assertEqual(video['assessmentEvidence'][0]['matchedVideoCount'],1)

    def test_resource_center_uses_formal_weakness_and_reports_empty_reasons(self):
        seed_video(self.db, 'resource-center-video', published=True)
        payload = dict(video_title='正式视频', duration_ms=60000,
                       video_knowledge_point_ids=[self.pid], video_knowledge_points=['正式知识点'],
                       knowledge_point_source='formal', segments=[dict(segment_id='resource-clip',
                           title='片段', start_ms=0, end_ms=30000, duration_ms=30000, knowledge_points=['正式知识点'])])
        self.app.state.publication_service = NS(read_published=lambda _: payload)

        def recommendations(kind, keyword=''):
            return student_resources(NS(app=self.app), {'id': 'demo-student'}, kind=kind, mode='recommended',
                                     keyword=keyword, point='', maxMinutes=None, page=1, pageSize=12)

        self.assertEqual(recommendations('video')['recommendationState'], 'no_assessments')
        self.submit('resources-weak')
        video = recommendations('video')
        self.assertEqual(video['recommendationState'], 'ready')
        self.assertEqual(video['weakPointCount'], 1)
        self.assertEqual(video['items'][0]['videoId'], 'resource-center-video')
        self.assertEqual(recommendations('segment')['items'][0]['segmentId'], 'resource-clip')
        self.assertEqual(recommendations('video', 'missing')['recommendationState'], 'filtered_out')
        self.assertEqual(recommendations('document')['recommendationState'], 'no_matching_resources')
        self.submit('resources-strong', single=['choice-beta'])
        self.assertEqual(recommendations('video')['recommendationState'], 'no_weak_points')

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
