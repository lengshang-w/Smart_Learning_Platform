"""Self-contained tests for the teaching module (no OSS/model imports)."""
import time
import tempfile
import unittest
from pathlib import Path

from fastapi import FastAPI
from fastapi.responses import JSONResponse
from fastapi.testclient import TestClient

from backend.app.core.auth import AuthService
from backend.app.core.config import Settings
from backend.app.core.database import Database, utc_now
from backend.app.modules.teaching.errors import TeachingError
from backend.app.modules.teaching.gateway import CourseTeachingGateway
from backend.app.modules.teaching.router import router as teaching_router
from backend.app.modules.teaching.service import TeachingService


def seed_video(db, video_id, title='正式视频', published=False, category_id=None):
    """Insert a videos row; optionally a fully trigger-compliant published result."""
    now = utc_now()
    with db.transaction() as c:
        if category_id is None:
            c.execute('INSERT INTO videos (video_id,title,course_id,oss_bucket,oss_object_key,file_sha256,size_bytes,duration_ms,media_info_json,uploaded_by,created_at,updated_at) VALUES (?,?,?,?,?,?,?,?,?,?,?,?)',
                      (video_id, title, None, 'bucket', f'videos/{video_id}.mp4', 'a' * 64, 1024, 60000, '{}', 'teacher-id', now, now))
        else:
            c.execute('INSERT INTO videos (video_id,title,course_id,category_id,oss_bucket,oss_object_key,file_sha256,size_bytes,duration_ms,media_info_json,uploaded_by,created_at,updated_at) VALUES (?,?,?,?,?,?,?,?,?,?,?,?,?)',
                      (video_id, title, None, category_id, 'bucket', f'videos/{video_id}.mp4', 'a' * 64, 1024, 60000, '{}', 'teacher-id', now, now))
        if published:
            task_id, call_id, result_id = f'{video_id}-task', f'{video_id}-call', f'{video_id}-result'
            c.execute('INSERT INTO video_analysis_tasks (task_id,video_id,request_key,requested_by,trigger_type,input_snapshot_json,status,created_at) VALUES (?,?,?,?,?,?,?,?)',
                      (task_id, video_id, f'{video_id}-rk', 'teacher-id', 'initial', '{}', 'queued', now))
            c.execute('INSERT INTO model_calls (call_id,task_id,call_no,model,prompt_version,request_snapshot_json,status,started_at) VALUES (?,?,?,?,?,?,?,?)',
                      (call_id, task_id, 1, 'fake', 'v1', '{}', 'succeeded', now))
            c.execute('INSERT INTO video_understandings (result_id,video_id,source_task_id,source_call_id,schema_version,content_json,revision,review_status,updated_by,created_at,updated_at) VALUES (?,?,?,?,?,?,?,?,?,?,?)',
                (result_id, video_id, task_id, call_id, 1, '{}', 1, 'draft', 'teacher-id', now, now))
            c.execute("UPDATE video_analysis_tasks SET status='succeeded',finished_at=? WHERE task_id=?", (now, task_id))
            c.execute("UPDATE video_understandings SET review_status='publishing',publish_error=NULL WHERE result_id=?", (result_id,))
            c.execute("UPDATE video_understandings SET review_status='published',published_json_path=?,published_sha256=?,published_revision=?,published_by=?,published_at=?,publish_error=NULL WHERE result_id=?",
                      (f'.runtime/resources/published/{result_id}.json', 'b' * 64, 1, 'teacher-id', now, result_id))


def build_app(db):
    app = FastAPI()
    app.include_router(teaching_router)

    @app.exception_handler(TeachingError)
    async def handle(request, error):
        return JSONResponse(status_code=error.status, content={'code': error.code, 'message': error.message})

    auth = AuthService(db); auth.initialize()
    app.state.database = db
    app.state.auth_service = auth
    app.state.teaching_service = TeachingService(db)
    return app


class TeachingTests(unittest.TestCase):
    def setUp(self):
        temporary = tempfile.TemporaryDirectory(); self.addCleanup(temporary.cleanup)
        root = Path(temporary.name)
        self.db = Database(Settings(root, root / 'platform.sqlite3'))
        self.db.initialize()
        self.service = TeachingService(self.db)
        self.gateway = CourseTeachingGateway(self.service)

    def create_course(self, name='机器学习'):
        return self.service.create_course(type('C', (), {'name': name, 'teacher': '王老师'})(), 'teacher-id')

    def test_course_week_section_tree(self):
        course = self.create_course()
        w1 = self.service.create_chapter(course['courseId'], type('W', (), {'title': '第 1 周', 'sort_order': 1})())
        w2 = self.service.create_chapter(course['courseId'], type('W', (), {'title': '第 2 周', 'sort_order': 2})())
        s1 = self.service.create_section(course['courseId'], type('S', (), {'chapter_id': w1['chapterId'], 'title': '小节 A', 'sort_order': 1})())
        s2 = self.service.create_section(course['courseId'], type('S', (), {'chapter_id': w1['chapterId'], 'title': '小节 B', 'sort_order': 2})())
        tree = self.service.get_course_tree(course['courseId'])
        self.assertEqual(tree['courseId'], course['courseId'])
        self.assertEqual([w['title'] for w in tree['chapters']], ['第 1 周', '第 2 周'])
        self.assertEqual([s['sectionId'] for s in tree['chapters'][0]['sections']], [s1['sectionId'], s2['sectionId']])

    def test_sort_order_conflict(self):
        course = self.create_course()
        self.service.create_chapter(course['courseId'], type('W', (), {'title': '周', 'sort_order': 1})())
        with self.assertRaises(TeachingError) as error:
            self.service.create_chapter(course['courseId'], type('W', (), {'title': '重复顺序', 'sort_order': 1})())
        self.assertEqual(error.exception.code, 'SORT_ORDER_CONFLICT')

    def test_missing_course_and_week(self):
        with self.assertRaises(TeachingError) as error:
            self.service.get_course_tree('nope')
        self.assertEqual(error.exception.code, 'COURSE_NOT_FOUND')
        course = self.create_course()
        with self.assertRaises(TeachingError) as error:
            self.service.create_section(course['courseId'], type('S', (), {'chapter_id': 'nope', 'title': 'x', 'sort_order': 1})())
        self.assertEqual(error.exception.code, 'CHAPTER_NOT_FOUND')

    def test_bind_rejects_unknown_unpublished_duplicate_and_required(self):
        course = self.create_course()
        week = self.service.create_chapter(course['courseId'], type('W', (), {'title': '周', 'sort_order': 1})())
        section = self.service.create_section(course['courseId'], type('S', (), {'chapter_id': week['chapterId'], 'title': '小节', 'sort_order': 1})())
        with self.assertRaises(TeachingError) as error:
            self.service.bind_videos(section['sectionId'], ['unknown'], [])
        self.assertEqual(error.exception.code, 'RESOURCE_NOT_FOUND')
        seed_video(self.db, 'v-unpublished')
        with self.assertRaises(TeachingError) as error:
            self.service.bind_videos(section['sectionId'], ['v-unpublished'], [])
        self.assertEqual(error.exception.code, 'RESOURCE_NOT_PUBLISHED')
        seed_video(self.db, 'v-1', published=True); seed_video(self.db, 'v-2', published=True)
        with self.assertRaises(TeachingError) as error:
            self.service.bind_videos(section['sectionId'], ['v-1', 'v-1'], [])
        self.assertEqual(error.exception.code, 'DUPLICATE_RESOURCE_IN_SECTION')
        with self.assertRaises(TeachingError) as error:
            self.service.bind_videos(section['sectionId'], ['v-1'], ['v-2'])
        self.assertEqual(error.exception.code, 'REQUIRED_ITEM_NOT_BOUND')

    def test_bind_publish_binding_and_tree(self):
        course = self.create_course()
        week = self.service.create_chapter(course['courseId'], type('W', (), {'title': '第 1 周', 'sort_order': 1})())
        section = self.service.create_section(course['courseId'], type('S', (), {'chapter_id': week['chapterId'], 'title': '小节', 'sort_order': 1})())
        seed_video(self.db, 'v-1', published=True)
        bound = self.service.bind_videos(section['sectionId'], ['v-1'], ['v-1'])
        self.assertEqual(bound['videoIds'], ['v-1'])
        self.assertIsNone(self.gateway.get_binding(course['courseId'], week['chapterId'], section['sectionId'], 'v-1'))
        receipt = self.service.publish(section['sectionId'], 'teacher-id')
        self.assertEqual(receipt['publishedVersion'], 1)
        self.assertEqual(receipt['videoCount'], 1)
        binding = self.gateway.get_binding(course['courseId'], week['chapterId'], section['sectionId'], 'v-1')
        self.assertEqual(binding['course_id'], course['courseId'])
        self.assertEqual(binding['chapter_id'], week['chapterId'])
        self.assertEqual(binding['section_id'], section['sectionId'])
        tree = self.service.published_tree(course['courseId'])
        self.assertEqual(tree['chapters'][0]['sections'][0]['videoIds'], ['v-1'])
        # republish is idempotent
        self.assertEqual(self.service.publish(section['sectionId'], 'teacher-id')['publishedVersion'], 1)

    def test_edit_published_bumps_version_and_unpublish_hides(self):
        course = self.create_course()
        week = self.service.create_chapter(course['courseId'], type('W', (), {'title': '周', 'sort_order': 1})())
        section = self.service.create_section(course['courseId'], type('S', (), {'chapter_id': week['chapterId'], 'title': '小节', 'sort_order': 1})())
        seed_video(self.db, 'v-1', published=True); seed_video(self.db, 'v-2', published=True)
        self.service.bind_videos(section['sectionId'], ['v-1'], [])
        self.service.publish(section['sectionId'], 'teacher-id')
        self.service.unpublish(section['sectionId'])
        edited = self.service.bind_videos(section['sectionId'], ['v-1', 'v-2'], [])
        self.assertEqual(edited['publishedVersion'], 2)
        self.service.publish(section['sectionId'], 'teacher-id')
        self.service.unpublish(section['sectionId'])
        self.assertIsNone(self.gateway.get_binding(course['courseId'], week['chapterId'], section['sectionId'], 'v-1'))

    def test_roster_none_empty_and_list(self):
        course = self.create_course()
        self.assertIsNone(self.gateway.get_roster(course['courseId']))
        self.service.set_roster(course['courseId'], [], 'teacher-id')
        self.assertEqual(self.gateway.get_roster(course['courseId']), [])
        AuthService(self.db).initialize()
        with self.db.transaction() as c:
            for sid in ('s1','s2'):c.execute("INSERT INTO users SELECT ?,?,?,role,status,password_hash,password_salt,created_at_source,created_at,updated_at FROM users WHERE user_id='demo-student'",(sid,sid,sid))
        self.service.set_roster(course['courseId'], ['s1', 's2'], 'teacher-id')
        self.assertEqual(self.gateway.get_roster(course['courseId']), ['s1', 's2'])

    def test_required_items_only_from_published_sections(self):
        course = self.create_course()
        week = self.service.create_chapter(course['courseId'], type('W', (), {'title': '周', 'sort_order': 1})())
        section = self.service.create_section(course['courseId'], type('S', (), {'chapter_id': week['chapterId'], 'title': '小节', 'sort_order': 1})())
        seed_video(self.db, 'v-1', published=True)
        self.service.bind_videos(section['sectionId'], ['v-1'], ['v-1'])
        self.assertEqual(self.gateway.get_required_items(course['courseId']), [])
        self.service.publish(section['sectionId'], 'teacher-id')
        self.assertEqual(self.gateway.get_required_items(course['courseId']), [{'kind': 'video', 'video_id': 'v-1', 'section_id': section['sectionId']}])

    def test_points_and_video_mapping(self):
        course = self.create_course()
        self.service.set_points(course['courseId'], [type('P', (), {'name': '梯度下降', 'sort_order': 1})(), type('P', (), {'name': '逆矩阵', 'sort_order': 2})()])
        points = self.service.list_points(course['courseId'])['points']
        self.assertEqual([p['name'] for p in points], ['梯度下降', '逆矩阵'])
        seed_video(self.db, 'v-1', published=True)
        self.service.set_video_points('v-1', [points[0]['pointId']], course['courseId'])
        self.assertEqual(self.gateway.get_points('v-1'), [{'id': points[0]['pointId'], 'name': '梯度下降'}])
        self.assertEqual(self.gateway.get_points('unknown'), [])

    def test_http_auth_and_error_shape(self):
        app = build_app(self.db)
        auth = app.state.auth_service
        auth.sessions['token'] = ('demo-teacher', time.monotonic() + 3600)
        with TestClient(app) as client:
            self.assertEqual(client.get('/api/teacher/courses').status_code, 401)
            client.cookies.set('zhixue_session', 'token')
            created = client.post('/api/teacher/courses', json={'name': '机器学习', 'teacher': '王老师'})
            self.assertEqual(created.status_code, 201, created.text)
            course_id = created.json()['courseId']
            tree = client.get(f'/api/teacher/courses/{course_id}/tree')
            self.assertEqual(tree.status_code, 200)
            missing = client.get('/api/teacher/courses/nope/tree')
            self.assertEqual(missing.status_code, 404)
            self.assertEqual(missing.json(), {'code': 'COURSE_NOT_FOUND', 'message': '课程不存在'})
            # non-teacher roles are forbidden
            auth.sessions['student-token'] = ('demo-student', time.monotonic() + 3600)
            client.cookies.set('zhixue_session', 'student-token')
            self.assertEqual(client.get('/api/teacher/courses').status_code, 403)


if __name__ == '__main__':
    unittest.main()
