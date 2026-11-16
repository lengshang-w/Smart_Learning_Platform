import json
import unittest
from types import SimpleNamespace as NS
from fastapi.testclient import TestClient
from backend.app.modules.teaching.models import PointSpec
from backend.app.modules.teaching.errors import TeachingError
from backend.app.modules.teaching.gateway import CourseTeachingGateway
from backend.app.modules.student.models import SessionInput
from backend.app.modules.student.service import LearningService
from backend.app.auth_routes import router as auth_router
from backend.app.core.auth import AuthService
import test_course_publication as fixtures
from test_teaching import build_app

class KnowledgeMappingTests(unittest.TestCase):
    setUp=fixtures.CoursePublicationTests.setUp

    def test_vocabulary_revision_only_on_actual_changes(self):
        self.assertEqual(self.service.list_points(self.cid)['knowledgeRevision'],0)
        a=self.service.add_point(self.cid,'知识甲')
        self.assertEqual(self.service.list_points(self.cid)['knowledgeRevision'],1)
        with self.assertRaises(TeachingError):self.service.add_point(self.cid,'知识甲')
        self.service.set_points(self.cid,[PointSpec(name='知识甲',sortOrder=1)])
        self.assertEqual(self.service.list_points(self.cid)['knowledgeRevision'],1)
        b=self.service.add_point(self.cid,'知识乙')
        result=self.service.set_points(self.cid,[PointSpec(name='知识甲',sortOrder=2),PointSpec(name='知识乙',sortOrder=1)])
        self.assertEqual(result['knowledgeRevision'],3)
        self.assertEqual([p['pointId'] for p in result['points']],[b['pointId'],a['pointId']])
        self.service.publish_course(self.cid,'demo-teacher')
        self.service.add_point(self.cid,'即时新增')
        self.assertEqual(self.service.list_points(self.cid)['knowledgeRevision'],4)

    def test_scoped_mapping_versions_clear_and_published_lock(self):
        other=self.service.create_course(NS(name='另一课程',teacher=None),'teacher')['courseId']
        a=self.service.add_point(self.cid,'知识甲');b=self.service.add_point(other,'知识乙')
        self.service.set_video_points('formal',[b['pointId']],other)
        self.service.publish_course(self.cid,'demo-teacher');self.service.unpublish_course(self.cid)
        before=self.service.get_course_tree(self.cid)['chapters'][0]['sections'][0]['publishedVersion']
        self.service.set_video_points('formal',[a['pointId']],self.cid)
        def version():return self.service.get_course_tree(self.cid)['chapters'][0]['sections'][0]['publishedVersion']
        self.assertEqual(version(),before+1)
        self.service.set_video_points('formal',[a['pointId']],self.cid)
        self.assertEqual(version(),before+1)
        self.assertEqual(self.service.list_points(self.cid)['knowledgeRevision'],1)
        self.assertEqual(self.service.video_points('formal',self.cid)['points'],[{'id':a['pointId'],'name':'知识甲'}])
        self.assertEqual(CourseTeachingGateway(self.service).get_points('formal',other),[{'id':b['pointId'],'name':'知识乙'}])
        with self.assertRaises(TeachingError):self.service.set_video_points('formal',[b['pointId']],self.cid)
        self.service.set_video_points('formal',[],self.cid)
        self.assertEqual(version(),before+2)
        self.assertEqual(len(self.service.points_for_video('formal',other)),1)
        self.service.publish_course(self.cid,'demo-teacher')
        with self.assertRaises(TeachingError):self.service.set_video_points('formal',[a['pointId']],self.cid)

    def test_course_learning_uses_formal_points_not_teacher_mapping(self):
        a=self.service.add_point(self.cid,'知识甲')
        other=self.service.create_course(NS(name='另一课',teacher=None),'teacher')['courseId']
        b=self.service.add_point(other,'其他课知识')
        self.service.set_video_points('formal',[a['pointId']],self.cid)
        self.service.set_video_points('formal',[b['pointId']],other)
        self.service.publish_course(self.cid,'demo-teacher')
        class Publication:
            def read_published(self,result_id):return {'video_title':'视频','duration_ms':60000,'segments':[], 'video_knowledge_points':['C正式知识点'], 'video_knowledge_point_ids':['formal-point']}
        learning=LearningService(self.db,Publication(),CourseTeachingGateway(self.service))
        data=SessionInput(requestKey='scope-test',videoId='formal',source='course',courseId=self.cid,chapterId=self.week['chapterId'],sectionId=self.section['sectionId'])
        AuthService(self.db).initialize()
        self.service.set_roster(self.cid,['demo-student'],'demo-teacher')
        session=learning.start('demo-student',data)
        with self.db.connection() as c:
            points=json.loads(c.execute('SELECT points_json FROM learning_sessions WHERE session_id=?',(session['sessionId'],)).fetchone()[0])
        self.assertEqual(points,[{'id':'formal-point','name':'C正式知识点'}])
        self.service.unpublish_course(self.cid);self.service.set_video_points('formal',[],self.cid)
        with self.db.connection() as c:
            self.assertEqual(json.loads(c.execute('SELECT points_json FROM learning_sessions WHERE session_id=?',(session['sessionId'],)).fetchone()[0]),points)

    def test_mapping_get_put_roles_and_scope_required(self):
        app=build_app(self.db);app.include_router(auth_router)
        point=self.service.add_point(self.cid,'知识甲')
        with TestClient(app) as client:
            url='/api/teacher/videos/formal/points'
            self.assertEqual(client.get(url,params={'courseId':self.cid}).status_code,401)
            for role in ['student','teacher']:
                client.post('/api/auth/login',json={'username':role,'password':role.capitalize()+'123!','role':role})
                response=client.get(url,params={'courseId':self.cid})
                self.assertEqual(response.status_code,403 if role=='student' else 200)
            self.assertEqual(client.put(url,json={'pointIds':[]}).status_code,422)
            self.assertEqual(client.put(url,json={'courseId':self.cid,'pointIds':[point['pointId']]}).status_code,200)
            self.assertEqual(client.get(url,params={'courseId':self.cid}).json()['points'][0]['id'],point['pointId'])

    def test_existing_vocabulary_gets_initial_revision_without_changing_ids(self):
        import tempfile
        from pathlib import Path
        from backend.app.core.database import Database, MIGRATIONS_PATH
        from backend.app.core.config import Settings
        with tempfile.TemporaryDirectory() as temp:
            root=Path(temp);migrations=root/'migrations';migrations.mkdir()
            for source in sorted(MIGRATIONS_PATH.glob('*.sql')):
                if not source.name < '0006':continue
                (migrations/source.name).write_bytes(source.read_bytes())
            db=Database(Settings(root,root/'old.sqlite3'));db.initialize(migrations)
            with db.transaction() as c:
                c.execute("INSERT INTO courses (course_id,name,created_at,updated_at) VALUES ('c','课程','now','now')")
                c.execute("INSERT INTO knowledge_points (point_id,course_id,name,sort_order,created_at,updated_at) VALUES ('stable-id','c','原知识点',1,'now','now')")
            db.initialize()
            with db.connection() as c:
                self.assertEqual(c.execute("SELECT knowledge_revision FROM course_categories WHERE category_id='linear-algebra-test'").fetchone()[0],1)
                self.assertEqual(c.execute("SELECT point_id FROM knowledge_points WHERE course_id='c'").fetchone()[0],'stable-id')
