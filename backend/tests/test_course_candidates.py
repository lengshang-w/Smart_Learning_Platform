import json
import tempfile
import unittest
from pathlib import Path
from types import SimpleNamespace as NS
from fastapi.testclient import TestClient
from backend.app.core.config import Settings
from backend.app.core.auth import AuthService
from backend.app.core.database import Database
from backend.app.db import seed_demo
from backend.app.main import create_app
from backend.app.modules.teaching.service import TeachingService
from backend.app.modules.teaching.errors import TeachingError
from backend.app.modules.resources.analysis import AnalysisService, seed_test_candidates
from backend.app.modules.resources.category import TEST_CATEGORY_ID, assign_test_category_owner
from backend.app.modules.resources.uploads import UploadError
from test_analysis import FakeModel
from test_uploads import FakeStore
from test_teaching import seed_video

class CourseCandidatesTests(unittest.TestCase):
    def setUp(self):
        temp=tempfile.TemporaryDirectory();self.addCleanup(temp.cleanup)
        root=Path(temp.name);self.db=Database(Settings(root,root/'db.sqlite3'));self.db.initialize();seed_demo(self.db);seed_test_candidates(self.db)
        self.teaching=TeachingService(self.db)
        self.course=self.teaching.create_course(NS(name='线性代数与空间解析几何',teacher=None),'teacher')
        self.cid=self.course['courseId'];self.pool='category:'+TEST_CATEGORY_ID
        self.model=FakeModel();self.analysis=AnalysisService(self.db,FakeStore(),self.model)

    def test_append_unique_and_preserve_existing_ids(self):
        first=self.teaching.add_point(self.cid,'  矩阵的概念与分类  ')
        second=self.teaching.add_point(self.cid,'矩阵的加法与数乘')
        self.assertEqual(first['sortOrder'],1);self.assertEqual(second['sortOrder'],2)
        with self.assertRaises(TeachingError) as err:self.teaching.add_point(self.cid,'矩阵的概念与分类 ')
        self.assertEqual(err.exception.status,409)
        with self.assertRaises(TeachingError):self.teaching.add_point(self.cid,'   ')
        with self.assertRaises(TeachingError):self.teaching.add_point('missing','点')
        self.assertEqual(self.teaching.list_points(self.cid)['points'],[first,second])

    def link_category(self):
        AuthService(self.db).initialize()
        assign_test_category_owner(self.db)
        with self.db.transaction() as c:
            c.execute('UPDATE courses SET category_id=? WHERE course_id=?',(TEST_CATEGORY_ID,self.cid))
            return c.execute('SELECT owner_teacher_id FROM course_categories WHERE category_id=?',(TEST_CATEGORY_ID,)).fetchone()[0]

    def test_live_category_source_prompt_and_frozen_snapshot(self):
        owner=self.link_category()
        first=self.teaching.list_points(self.cid)['points'][0]
        pool=next(p for p in self.analysis.pools() if p['pool_id']==self.pool)
        self.assertEqual(pool['name'],'线性代数类知识点集');self.assertEqual(pool['source'],'category')
        self.assertEqual(pool['total'],92)
        task=self.analysis.create('demo-video-001','teacher','course-first',self.pool)
        def snapshot(t):
            with self.db.connection() as c:return json.loads(c.execute('SELECT input_snapshot_json FROM video_analysis_tasks WHERE task_id=?',(t['taskId'],)).fetchone()[0])
        snap=snapshot(task)
        self.assertEqual(snap['max_labels_per_field'],2)
        self.assertEqual(snap['knowledge_candidates'][0],{'candidate_id':first['pointId'],'name':first['name']})
        self.assertEqual(len(snap['knowledge_candidates']),92)
        self.assertEqual(snap['candidate_knowledge_revision'],1)
        self.assertEqual(snap['candidate_category_id'],TEST_CATEGORY_ID);self.assertEqual(snap['candidate_source'],'category')
        self.assertIn(first['name'],snap['prompt']);self.assertNotIn(first['pointId'],snap['prompt'])
        with self.assertRaises(TeachingError) as error:
            self.teaching.add_point(self.cid,'新的验证知识点','other-teacher')
        self.assertEqual(error.exception.status,403)
        self.teaching.add_point(self.cid,'新的验证知识点',owner)
        seed_video(self.db,'second-video')
        new=self.analysis.create('second-video','teacher','course-second',self.pool)
        self.assertEqual(len(snapshot(new)['knowledge_points']),93)
        self.assertEqual(snapshot(new)['candidate_knowledge_revision'],2)
        self.assertEqual(snapshot(task),snap)
        self.assertEqual(next(p for p in self.analysis.pools() if p['pool_id']==self.pool)['total'],93)
        self.assertEqual(self.model.calls,0)

    def test_api_add_and_config_roles(self):
        self.link_category()
        app=create_app(self.db.settings,resource_store=FakeStore(),analysis_client=self.model,start_worker=False)
        with TestClient(app) as client:
            path=f'/api/teacher/courses/{self.cid}/points'
            self.assertEqual(client.post(path,json={'name':'点'}).status_code,401)
            def login(role):
                self.assertEqual(client.post('/api/auth/login',json={'username':role,'password':role.capitalize()+'123!','role':role}).status_code,200)
            login('student');self.assertEqual(client.post(path,json={'name':'点'}).status_code,403)
            login('teacher')
            self.assertEqual(client.post(path,json={'name':'新的验证知识点'}).status_code,201)
            self.assertEqual(client.post(path,json={'name':' 新的验证知识点 '}).status_code,409)
            for name in ['   ','x'*129]:self.assertEqual(client.post(path,json={'name':name}).status_code,422)
            config=client.get('/api/resources/analysis-config').json()
            group=next(p for p in config['pools'] if p['poolId']==self.pool)
            self.assertEqual(group['name'],'线性代数类知识点集')
            self.assertEqual(group['source'],'category');self.assertEqual(group['total'],93)
            self.assertEqual(client.post('/api/teacher/courses/missing/points',json={'name':'点'}).status_code,404)

    def test_category_page_api_enforces_owner_and_knowledge_set_lifecycle(self):
        AuthService(self.db).initialize()
        with self.db.transaction() as c:
            c.execute("""INSERT INTO users
                (user_id,username,role,name,password_salt,password_hash,created_at_source,created_at,updated_at)
                SELECT 'other-teacher','other','teacher','其他教师',password_salt,password_hash,
                       created_at_source,created_at,updated_at FROM users WHERE username='teacher'""")
        app = create_app(self.db.settings, resource_store=FakeStore(), analysis_client=self.model, start_worker=False)
        categories = '/api/teacher/course-categories'
        with TestClient(app) as client:
            def login(username, role):
                password = 'Teacher123!' if role == 'teacher' else 'Student123!'
                self.assertEqual(client.post('/api/auth/login', json={
                    'username': username, 'password': password, 'role': role,
                }).status_code, 200)

            self.assertEqual(client.get(categories).status_code, 401)
            login('student', 'student')
            self.assertEqual(client.get(categories).status_code, 403)
            login('other', 'teacher')
            existing = client.get(categories).json()['items'][0]
            self.assertFalse(existing['canManage'])
            self.assertEqual(len(client.get(f"{categories}/{existing['categoryId']}").json()['knowledgeSet']['points']), 92)
            created = client.post(categories, json={'name': '概率论'})
            self.assertEqual(created.status_code, 201)
            self.assertTrue(created.json()['canManage'])
            self.assertIsNone(created.json()['knowledgeSetName'])
            self.assertEqual(client.post(categories, json={'name': ' 概率论 '}).status_code, 409)
            path = f"{categories}/{created.json()['categoryId']}/knowledge-set"
            self.assertEqual(client.post(path + '/points', json={'name': '条件概率'}).status_code, 409)
            login('teacher', 'teacher')
            self.assertEqual(client.post(path, json={'name': '概率论知识点集'}).status_code, 403)
            login('other', 'teacher')
            empty = client.post(path, json={'name': '概率论知识点集'})
            self.assertEqual(empty.status_code, 201)
            self.assertEqual(empty.json()['knowledgeSet']['revision'], 0)
            self.assertNotIn('概率论知识点集', [pool['name'] for pool in self.analysis.pools()])
            self.assertEqual(client.post(path, json={'name': '重复创建'}).status_code, 409)
            login('teacher', 'teacher')
            self.assertEqual(client.post(path + '/points', json={'name': '条件概率'}).status_code, 403)
            login('other', 'teacher')
            added = client.post(path + '/points', json={'name': '条件概率'})
            self.assertEqual(added.status_code, 201)
            knowledge_set = added.json()['knowledgeSet']
            self.assertEqual(knowledge_set['revision'], 1)
            self.assertEqual(set(knowledge_set['points'][0]), {'pointId', 'name', 'createdAt'})
            self.assertEqual(client.post(path + '/points', json={'name': ' 条件概率 '}).status_code, 409)
            self.assertIn('概率论知识点集', [pool['name'] for pool in self.analysis.pools()])
