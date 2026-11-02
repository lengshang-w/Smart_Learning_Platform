import json
import tempfile
import unittest
from pathlib import Path
from types import SimpleNamespace as NS
from fastapi.testclient import TestClient
from backend.app.core.config import Settings
from backend.app.core.database import Database
from backend.app.db import seed_demo
from backend.app.main import create_app
from backend.app.modules.teaching.service import TeachingService
from backend.app.modules.teaching.errors import TeachingError
from backend.app.modules.resources.analysis import AnalysisService, seed_test_candidates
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
        self.cid=self.course['courseId'];self.pool='course:'+self.cid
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

    def test_live_course_source_prompt_and_frozen_snapshot(self):
        first=self.teaching.add_point(self.cid,'矩阵的概念与分类')
        pool=next(p for p in self.analysis.pools() if p['pool_id']==self.pool)
        self.assertEqual(pool['name'],'线性代数与空间解析几何课程知识点');self.assertEqual(pool['source'],'course')
        task=self.analysis.create('demo-video-001','teacher','course-first',self.pool)
        def snapshot(t):
            with self.db.connection() as c:return json.loads(c.execute('SELECT input_snapshot_json FROM analysis_tasks WHERE task_id=?',(t['taskId'],)).fetchone()[0])
        snap=snapshot(task)
        self.assertEqual(snap['max_labels_per_field'],2)
        self.assertEqual(snap['knowledge_candidates'],[{'candidate_id':first['pointId'],'name':first['name']}])
        self.assertEqual(snap['candidate_knowledge_revision'],1)
        self.assertEqual(snap['candidate_course_id'],self.cid);self.assertEqual(snap['candidate_source'],'course')
        self.assertIn(first['name'],snap['prompt']);self.assertNotIn(first['pointId'],snap['prompt'])
        self.teaching.add_point(self.cid,'矩阵的加法与数乘')
        seed_video(self.db,'second-video')
        new=self.analysis.create('second-video','teacher','course-second',self.pool)
        self.assertEqual(len(snapshot(new)['knowledge_points']),2)
        self.assertEqual(snapshot(task),snap)
        self.assertEqual(next(p for p in self.analysis.pools() if p['pool_id']==self.pool)['total'],2)
        self.assertEqual(self.model.calls,0)

    def test_api_add_and_config_roles(self):
        app=create_app(self.db.settings,resource_store=FakeStore(),analysis_client=self.model,start_worker=False)
        with TestClient(app) as client:
            path=f'/api/teacher/courses/{self.cid}/points'
            self.assertEqual(client.post(path,json={'name':'点'}).status_code,401)
            def login(role):
                self.assertEqual(client.post('/api/auth/login',json={'username':role,'password':role.capitalize()+'123!','role':role}).status_code,200)
            login('student');self.assertEqual(client.post(path,json={'name':'点'}).status_code,403)
            login('teacher')
            self.assertEqual(client.post(path,json={'name':'矩阵的概念与分类'}).status_code,201)
            self.assertEqual(client.post(path,json={'name':' 矩阵的概念与分类 '}).status_code,409)
            for name in ['   ','x'*129]:self.assertEqual(client.post(path,json={'name':name}).status_code,422)
            config=client.get('/api/resources/analysis-config').json()
            group=next(p for p in config['pools'] if p['poolId']==self.pool)
            self.assertEqual(group['name'],'线性代数与空间解析几何课程知识点')
            self.assertEqual(group['source'],'course');self.assertEqual(group['total'],1)
            self.assertEqual(client.post('/api/teacher/courses/missing/points',json={'name':'点'}).status_code,404)
