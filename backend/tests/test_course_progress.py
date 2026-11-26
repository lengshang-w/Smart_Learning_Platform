import unittest
from unittest.mock import patch
from types import SimpleNamespace as NS
import test_playback as fixtures
from backend.app.core.auth import AuthService
from backend.app.modules.teaching.service import TeachingService
from backend.app.modules.teaching.gateway import CourseTeachingGateway
from backend.app.modules.student.service import LearningService
from backend.app.modules.student.models import SessionInput,EvidenceInput
from watch_fixture import seed_watch


class CourseProgressTests(unittest.TestCase):
    def setUp(self):
        fixtures.PlaybackTests.setUp(self)
        AuthService(self.db).initialize()
        with self.db.transaction() as c:
            for student in ('s2','s3','s4'):
                c.execute("INSERT INTO users SELECT ?,?,?,role,status,password_hash,password_salt,created_at_source,created_at,updated_at FROM users WHERE user_id='demo-student'",(student,student,student))
        self.teaching=TeachingService(self.db)
        self.cid=self.teaching.create_course(NS(name='进度课程',teacher='演示教师'),'demo-teacher')['courseId']
        self.wid=self.teaching.create_chapter(self.cid,NS(title='第一周',sort_order=1))['chapterId']
        self.sids=[]
        for i in (1,2):
            sid=self.teaching.create_section(self.cid,NS(chapter_id=self.wid,title=f'小节{i}',sort_order=i))['sectionId']
            self.sids.append(sid)
            self.teaching.bind_videos(sid,['demo-video-001'],['demo-video-001'])
        self.teaching.publish_course(self.cid,'demo-teacher')
        self.teaching.set_roster(self.cid,['demo-student','s2','s3','s4'],'demo-teacher')
        self.learning=LearningService(self.db,self.publication,CourseTeachingGateway(self.teaching))

    def complete(self, student, sid, key='done'):
        session=self.learning.start(student,SessionInput(requestKey=f'{key}-{sid}',videoId='demo-video-001',source='course',courseId=self.cid,chapterId=self.wid,sectionId=sid))
        seq=seed_watch(self.db,session,f'watch-{student}-{sid}-{key}')
        event=EvidenceInput(eventId=f'{student}-{sid}-{key}',sessionId=session['sessionId'],sequence=seq,kind='complete',positionMs=0,offsetMs=0,activeRanges=[])
        self.learning.record(student,event)
        self.learning.record(student,event)

    def test_recent_duration_clips_intervals_and_ignores_session_open_time(self):
        now = 1800000000000
        cutoff = now - 7 * 86400000
        self.learning.now = lambda: now
        def interval(start, end, student='demo-student', section=None):
            return dict(student_id=student, section_id=section or self.sids[0],
                        opened_at='2000-01-01T00:00:00.000Z', start_ms=start, end_ms=end)
        rows = [
            interval(cutoff - 10000, cutoff + 10000),
            interval(cutoff + 5000, cutoff + 15000),
            interval(cutoff - 20000, cutoff),
            interval(now - 5000, now + 10000),
            interval(now + 10000, now + 20000),
            interval(cutoff, cutoff + 1000, student='s2'),
            interval(cutoff, cutoff + 2000, section=self.sids[1]),
        ]
        with patch('backend.app.modules.student.service.quiz_intervals', return_value=rows):
            value = self.learning.course_progress(self.cid)
        section = value['sections'][0]
        student = next(row for row in section['students'] if row['studentId'] == 'demo-student')
        self.assertEqual(student['recent7DurationMs'], 20000)
        other = next(row for row in section['students'] if row['studentId'] == 's2')
        self.assertEqual(other['recent7DurationMs'], 1000)
        self.assertEqual(value['sections'][1]['students'][0]['recent7DurationMs'], 2000)

    def test_mean_includes_zero_and_differs_from_fully_completed_rate(self):
        for student in ('demo-student','s2'):
            for sid in self.sids:self.complete(student,sid)
        self.complete('s3',self.sids[0])
        value=self.learning.course_progress(self.cid)
        self.assertEqual(value['averageProgress']['value'],.625)
        self.assertEqual(value['fullyCompletedRate']['value'],.5)
        self.assertEqual(value['fullyCompletedCount'],2)
        self.assertEqual([r['completion']['value'] for r in value['items']],[1,1,.5,0])
        own=self.learning.course_progress(self.cid,'s3')['items'][0]
        self.assertEqual(own['pendingItems'][0]['sectionId'],self.sids[1])
        self.assertEqual(own['requiredItemCount'],2)
        self.assertEqual(self.learning.home('demo-student')['courses'][0]['completion']['value'],1)

    def test_chapter_section_aggregates_and_average_duration(self):
        for student in ('demo-student','s2'):
            for sid in self.sids:self.complete(student,sid)
        self.complete('s3',self.sids[0])
        value=self.learning.course_progress(self.cid)
        self.assertTrue(value['averageDurationMs']['ready'])
        # Two watched sections for two students, one section for s3: (100000+100000+50000+0)/4.
        self.assertEqual(value['averageDurationMs']['value'],62500)
        self.assertEqual(len(value['chapters']),1)
        chapter=value['chapters'][0]
        self.assertEqual(chapter['chapterId'],self.wid)
        self.assertEqual(chapter['requiredItemCount'],2)
        self.assertEqual(chapter['participation']['value'],.75)
        self.assertEqual(chapter['completion']['value'],.625)
        self.assertEqual(len(value['sections']),2)
        first=value['sections'][0]
        self.assertEqual(first['sectionId'],self.sids[0])
        self.assertEqual(first['requiredItemCount'],1)
        self.assertEqual(first['completion']['value'],.75)

    def test_membership_change_preserves_facts_and_filters_invalid_ids(self):
        self.complete('demo-student',self.sids[0])
        from fastapi import HTTPException
        with self.assertRaises(HTTPException):self.teaching.set_roster(self.cid,['s2','nonexistent','demo-teacher'],'demo-teacher')
        self.teaching.set_roster(self.cid,['s2','s2'],'demo-teacher')
        value=self.learning.course_progress(self.cid)
        self.assertEqual(value['studentCount'],1)
        self.assertEqual(value['averageProgress']['value'],0)
        self.teaching.set_roster(self.cid,['demo-student'],'demo-teacher')
        self.assertEqual(self.learning.course_progress(self.cid)['averageProgress']['value'],.5)

    def test_unpublished_and_zero_denominator_are_missing_not_complete(self):
        self.teaching.unpublish_course(self.cid)
        self.assertIsNone(self.learning.course_progress(self.cid)['averageProgress']['value'])
        for sid in self.sids:self.teaching.set_required_items(sid,[])
        self.teaching.publish_course(self.cid,'demo-teacher')
        result=self.learning.course_progress(self.cid)
        self.assertEqual(result['requiredItemCount'],0)
        self.assertIsNone(result['fullyCompletedRate']['value'])
        self.teaching.set_roster(self.cid,[],'demo-teacher')
        self.assertIsNone(self.learning.course_progress(self.cid)['averageProgress']['value'])

    def test_unpublished_resource_reference_adjusts_both_counts_and_keeps_facts(self):
        self.complete('demo-student',self.sids[0])
        before=self.learning.course_progress(self.cid,'demo-student')
        from test_teaching import seed_video
        seed_video(self.db,'not-published')
        # Simulate a legacy/inconsistent binding; current C forbids unpublishing a formal result.
        with self.db.transaction() as c:
            c.execute('UPDATE section_videos SET video_id=? WHERE section_id IN (SELECT s.section_id FROM sections s JOIN chapters ch USING(chapter_id) WHERE ch.course_id=?)',('not-published',self.cid))
        unavailable=self.learning.course_progress(self.cid,'demo-student')
        self.assertEqual(unavailable['excludedRequiredCount'],2)
        self.assertEqual(unavailable['requiredItemCount'],0)
        self.assertIsNone(unavailable['items'][0]['completion']['value'])
        self.assertNotEqual(before['scopeRevision'],unavailable['scopeRevision'])
        with self.db.connection() as c:
            self.assertEqual(c.execute('SELECT count(*) FROM learning_completions').fetchone()[0],1)
        with self.db.transaction() as c:
            c.execute('UPDATE section_videos SET video_id=? WHERE section_id IN (SELECT s.section_id FROM sections s JOIN chapters ch USING(chapter_id) WHERE ch.course_id=?)',('demo-video-001',self.cid))
        self.assertEqual(self.learning.course_progress(self.cid,'demo-student')['items'][0]['completion']['value'],.5)

    def test_removed_required_and_duplicate_binding_and_optional_completion(self):
        self.complete('demo-student',self.sids[0])
        self.teaching.unpublish_course(self.cid)
        self.teaching.set_required_items(self.sids[0],[])
        self.teaching.publish_course(self.cid,'demo-teacher')
        value=self.learning.course_progress(self.cid,'demo-student')['items'][0]
        self.assertEqual(value['requiredItemCount'],1)
        self.assertEqual(value['completion']['value'],0)
        with self.db.transaction() as c:
            import sqlite3
            with self.assertRaises(sqlite3.IntegrityError):
                c.execute('INSERT INTO section_videos VALUES (?,?,2,1)',(self.sids[1],'demo-video-001'))
        self.assertEqual(self.learning.course_progress(self.cid)['requiredItemCount'],1)
