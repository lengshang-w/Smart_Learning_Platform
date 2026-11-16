import unittest
import sqlite3
from fastapi.testclient import TestClient
from backend.tools.seed_assessment_demo import seed, PREFIX
from backend.app.modules.student.assessments import AssessmentGateway
from backend.app.modules.student.enrollment import EnrollmentService
import test_pathway as fixture
import test_student_enrollment as auth_fixture


class AssessmentTests(unittest.TestCase):
    def setUp(self):
        fixture.PathwayTests.setUp(self)
        self.demo=seed(self.db)
        self.gateway=AssessmentGateway(self.db)

    def report(self):
        return next(r for r in self.gateway.read('demo-student')['assessmentSummary'] if r['courseId']==self.demo)

    def insert(self,rid,quiz,attempt,score,maximum,point=None,source='official',status='final',cid=None):
        with self.db.transaction() as c:
            c.execute('INSERT INTO student_assessment_results VALUES (?,?,?,?,?,?,?,?,?,?,?)',
                (rid,'demo-student',cid or self.demo,quiz,quiz,attempt,score,maximum,status,source,'2026-11-12T00:00:00+00:00'))
            if point:
                c.execute('INSERT INTO student_assessment_point_scores VALUES (?,?,?,?)',(rid,point,score,maximum))

    def test_multiple_tests_latest_attempt_weighted_and_unmapped(self):
        report=self.report()
        self.assertEqual([p['percentage'] for p in report['points']],[30,50,85])
        self.assertEqual([p['status'] for p in report['points']],['failed','failed','passed'])
        self.assertEqual(len(report['tests']),3)
        self.assertEqual(len(report['unmappedQuizzes']),1)
        self.assertNotIn(PREFIX+'q1-1',[e['resultId'] for p in report['points'] for e in p['evidence']])
        plan=self.path.current('demo-student')
        tasks=[t for t in plan['tasks'] if t['courseId']==self.demo]
        self.assertEqual(len(tasks),2)
        self.assertTrue(all(t['kind']=='review' and not t.get('videoId') for t in tasks))
        self.assertIn('演示成绩',tasks[0]['reason'])

    def test_official_retake_overrides_demo_without_cross_course_leak(self):
        pid=self.report()['points'][0]['pointId']
        self.insert('real-1','real-q',1,20,100,pid)
        self.insert('real-2','real-q',2,4,5,pid)
        point=next(p for p in self.report()['points'] if p['pointId']==pid)
        self.assertEqual(point['percentage'],80)
        self.assertEqual(point['source'],'official')
        self.assertEqual(len(point['evidence']),1)
        self.assertEqual(self.gateway.read('demo-student')['courseAssessments'][self.demo][pid],'passed')
        self.assertEqual(self.gateway.read('demo-student')['courseAssessments'][self.cid],{})
        self.assertEqual(self.gateway.read('unknown-student')['assessmentSummary'],[])

    def test_no_grade_is_not_zero_draft_excluded_boundary_and_constraints(self):
        pid=self.report()['points'][0]['pointId']
        self.insert('draft','draft-q',1,0,100,pid,status='draft')
        self.assertEqual(self.report()['points'][0]['percentage'],30)
        self.insert('boundary','real-q',1,3,5,pid)
        point=next(p for p in self.report()['points'] if p['pointId']==pid)
        self.assertEqual(point['status'],'passed')
        for score,maximum in [(-1,100),(1,0),(101,100)]:
            with self.assertRaises(sqlite3.IntegrityError):self.insert('bad','bad',1,score,maximum)

    def test_seed_idempotent_and_membership_filter(self):
        seed(self.db)
        with self.db.connection() as c:
            self.assertEqual(c.execute('SELECT COUNT(*) FROM student_assessment_results').fetchone()[0],4)
        EnrollmentService(self.db,self.teaching).leave('demo-student',self.demo,1)
        self.assertNotIn(self.demo,self.gateway.read('demo-student')['courseAssessments'])

    def test_weak_point_recommends_matching_formal_video(self):
        pid=self.report()['points'][0]['pointId']
        self.teaching.unpublish_course(self.demo)
        section=self.teaching.get_course_tree(self.demo)['chapters'][0]['sections'][0]['sectionId']
        self.teaching.bind_videos(section,['demo-video-001'],['demo-video-001'])
        self.teaching.publish_course(self.demo,'demo-teacher')
        self.learning.formal_video=lambda video:{'video_knowledge_point_ids':[pid],
            'video_knowledge_points':['测试知识点'],'knowledge_point_source':'formal'}
        result=self.path.current('demo-student')
        video=next(v for v in result['videos'] if v['courseId']==self.demo)
        self.assertEqual(video['kind'],'review')
        self.assertEqual(video['assessmentEvidence'][0]['percentage'],30)
        other=next(v for v in result['videos'] if v['courseId']==self.cid)
        self.assertEqual(other['kind'],'course')

    def test_http_summary_is_student_scoped_and_labeled(self):
        with TestClient(self.app) as c:
            auth_fixture.EnrollmentTests.login(self,c,'student')
            response=c.get('/api/student/learning-path')
            self.assertEqual(response.status_code,200,response.text)
            report=next(r for r in response.json()['assessmentSummary'] if r['courseId']==self.demo)
            self.assertTrue(all(t['source']=='demo' for t in report['tests']))
