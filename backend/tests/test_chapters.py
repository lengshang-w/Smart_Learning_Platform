"""Chapter contracts, normalized bindings and C -> A frozen evidence."""
import json
import shutil
import sqlite3
import tempfile
import unittest
from pathlib import Path
from types import SimpleNamespace as NS
from fastapi import HTTPException
from fastapi.testclient import TestClient
from backend.app.core.config import Settings
from backend.app.core.database import Database, MIGRATIONS_PATH
from backend.app.core.auth import AuthService
from backend.app.auth_routes import router as auth_router
from backend.app.modules.teaching.models import SectionInput
from backend.app.modules.teaching.service import TeachingService
from backend.app.modules.teaching.gateway import CourseTeachingGateway
from backend.app.modules.student.models import SessionInput
from backend.app.modules.student.service import LearningService
from backend.app.modules.resources.formal_points import formal_points
from backend.app.modules.resources.uploads import UploadError
from backend.app.modules.resources.publication import PublicationService
from backend.tools.migrate_a import audit, verify
from test_teaching import build_app, seed_video
import test_course_candidates as candidate_fixtures
from test_analysis import reply


class ChapterMigrationTests(unittest.TestCase):
    def setUp(self):
        temp=tempfile.TemporaryDirectory();self.addCleanup(temp.cleanup)
        root=Path(temp.name);legacy=root/'migrations';legacy.mkdir()
        for path in MIGRATIONS_PATH.glob('*.sql'):
            if path.name<'0009':shutil.copyfile(path,legacy/path.name)
        self.db=Database(Settings(root,root/'db.sqlite3'));self.db.initialize(legacy)
        seed_video(self.db,'v1');seed_video(self.db,'v2')
        with self.db.transaction() as c:
            c.execute("INSERT INTO courses(course_id,name,created_at,updated_at) VALUES ('c','Course','now','now')")
            c.execute("INSERT INTO weeks VALUES ('w','c','Chapter',1,'now','now')")
            c.execute("INSERT INTO sections VALUES ('s','c','w','Section',1,'[\"v2\",\"v1\"]','[\"v1\"]','draft',0,'now','now')")

    def test_migration_preserves_order_flags_ids_and_old_logical_data(self):
        before=audit(self.db.settings.database_path)
        self.db.initialize();verify(before,audit(self.db.settings.database_path))
        with self.db.connection() as c:
            self.assertEqual([tuple(r) for r in c.execute('SELECT * FROM section_videos ORDER BY sort_order')],[('s','v2',1,0),('s','v1',2,1)])
            self.assertEqual(c.execute('SELECT chapter_id FROM chapters').fetchone()[0],'w')
            self.assertNotIn('video_ids_json',{r['name'] for r in c.execute('PRAGMA table_info(sections)')})
        self.assertTrue(self.db.last_backup.is_file())

    def test_invalid_required_reference_rolls_back_without_losing_legacy_data(self):
        with self.db.transaction() as c:c.execute("UPDATE sections SET required_video_ids_json='[\"missing\"]'")
        with self.assertRaises(sqlite3.IntegrityError):self.db.initialize()
        with self.db.connection() as c:
            self.assertEqual(c.execute('SELECT count(*) FROM schema_migrations').fetchone()[0],8)
            self.assertEqual(c.execute('SELECT week_id FROM weeks').fetchone()[0],'w')
            self.assertEqual(c.execute('SELECT required_video_ids_json FROM sections').fetchone()[0],'["missing"]')

    def test_required_flags_ignore_input_order_but_binding_order_is_preserved(self):
        self.db.initialize();service=TeachingService(self.db)
        AuthService(self.db).initialize()
        with self.db.transaction() as c:
            c.execute("UPDATE courses SET teacher_id='demo-teacher' WHERE course_id='c'")
        seed_video(self.db,'formal-1',published=True);seed_video(self.db,'formal-2',published=True)
        service.bind_videos('s',['formal-1','formal-2'],['formal-2','formal-1'])
        service.publish('s','demo-teacher');service.unpublish('s')
        before=service.get_course_tree('c')['chapters'][0]['sections'][0]['publishedVersion']
        service.bind_videos('s',['formal-1','formal-2'],['formal-2','formal-1'])
        service.set_required_items('s',['formal-2','formal-1'])
        section=service.get_course_tree('c')['chapters'][0]['sections'][0]
        self.assertEqual(section['publishedVersion'],before)
        self.assertEqual(section['videoIds'],['formal-1','formal-2'])

    def test_chapter_api_and_player_validate_actual_relationship(self):
        self.db.initialize();app=build_app(self.db);app.include_router(auth_router)
        service=app.state.teaching_service
        with TestClient(app) as client:
            client.post('/api/auth/login',json=dict(username='teacher',password='Teacher123!',role='teacher'))
            self.assertEqual(client.get('/api/teacher/courses/c/tree').status_code, 403)
            with self.db.transaction() as c:
                c.execute("UPDATE courses SET teacher_id='demo-teacher' WHERE course_id='c'")
            response=client.post('/api/teacher/courses/c/chapters',json=dict(title='Chapter 2',sortOrder=2))
            self.assertEqual(response.status_code,201)
            chapter=response.json()['chapterId']
            response=client.post('/api/teacher/courses/c/sections',json=dict(title='Section 2',sortOrder=1,chapterId=chapter))
            self.assertEqual(response.status_code,201)
            self.assertEqual(response.json()['chapterId'],chapter)
            self.assertEqual(client.post('/api/teacher/courses/c/sections',json=dict(title='Bad',sortOrder=2,chapterId=chapter,weekId='w')).status_code,422)
        # Published fixture is independent from the unbound draft videos above.
        seed_video(self.db,'formal',published=True)
        service.bind_videos('s',['formal'],['formal']);service.publish('s','demo-teacher')
        with self.db.transaction() as c:c.execute("UPDATE courses SET status='published' WHERE course_id='c'")
        publication=NS(read_published=lambda _:dict(video_title='Formal',duration_ms=60000,segments=[]))
        learning=LearningService(self.db,publication,CourseTeachingGateway(service))
        data=SessionInput(requestKey='new',videoId='formal',source='course',courseId='c',chapterId='w',sectionId='s')
        service.set_roster('c',['demo-student'],'demo-teacher')
        session=learning.start('demo-student',data)
        self.assertEqual(session['context']['chapter_id'],'w')
        self.assertEqual(learning.start('demo-student',data)['sessionId'],session['sessionId'])
        with self.assertRaises(HTTPException):learning.start('demo-student',data.model_copy(update={'request_key':'bad','chapter_id':chapter}))
        tree=service.student_tree('c')
        self.assertEqual(tree['chapters'][0]['sections'][0]['videoIds'],['formal'])
        self.assertNotIn('weeks', tree)


class FormalPointTests(unittest.TestCase):
    def test_missing_fixture_and_invalid_ids_are_not_guessed(self):
        self.assertEqual(formal_points({'video_knowledge_points':['Legacy']}),[])
        self.assertEqual(formal_points(dict(video_knowledge_points=['Fake'],video_knowledge_point_ids=['id'],knowledge_point_source='test_fixture')),[])
        for ids,names in [(['a'],[]),(['a','a'],['A','B']),([''],['A']),(['a','b','c','d'],['A','B','C','D'])]:
            with self.subTest(ids=ids),self.assertRaises(UploadError):formal_points(dict(video_knowledge_point_ids=ids,video_knowledge_points=names))

    def test_c_publication_uses_frozen_candidates_and_a_freezes_formal_revision(self):
        candidate_fixtures.CourseCandidatesTests.setUp(self)
        owner=candidate_fixtures.CourseCandidatesTests.link_category(self)
        point=next(p for p in self.teaching.list_points(self.cid)['points'] if p['name']=='逆矩阵的定义与性质')
        raw=reply();content=json.loads(raw['answer_text']);content['video_knowledge_points']=[point['name']]
        content['segments'][0]['knowledge_points']=[point['name']]
        raw['answer_text']=json.dumps(content,ensure_ascii=False);self.model.replies=[raw]
        task=self.analysis.create('demo-video-001','teacher','formal-points',self.pool)
        self.analysis.process_one()
        # Later additions cannot rewrite the task's selected names or IDs.
        self.teaching.add_point(self.cid,'后来追加的知识点',owner)
        publication=PublicationService(self.db)
        result=self.analysis.task(task['taskId'])['resultId'];publication.publish(result,'teacher',1)
        self.assertEqual(formal_points(publication.read_published(result)),[dict(id=point['pointId'],name=point['name'])])
        self.assertEqual(self.teaching.video_points('demo-video-001', self.cid, 'teacher')['points'],
                         [dict(id=point['pointId'], name=point['name'])])
        AuthService(self.db).initialize()
        learning=LearningService(self.db,publication,CourseTeachingGateway(self.teaching))
        session=learning.start('demo-student',SessionInput(requestKey='formal',videoId='demo-video-001'))
        with self.db.connection() as c:
            row=c.execute('SELECT points_json,understanding_revision FROM learning_sessions WHERE session_id=?',(session['sessionId'],)).fetchone()
        self.assertEqual(json.loads(row['points_json']),[dict(id=point['pointId'],name=point['name'])])
        self.assertEqual(row['understanding_revision'],1)
