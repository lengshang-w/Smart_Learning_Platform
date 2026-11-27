from pathlib import Path
import tempfile
import unittest

from fastapi.testclient import TestClient

from backend.app.core.config import Settings
from backend.app.main import create_app


class ApplicationTests(unittest.TestCase):
    def test_frontend_entry_revalidates_after_a_rebuild(self):
        with tempfile.TemporaryDirectory() as directory:
            root = Path(directory)
            frontend = root / 'web1028' / 'dist'
            frontend.mkdir(parents=True)
            (frontend / 'index.html').write_text('<html>智学</html>', encoding='utf-8')
            app = create_app(Settings(root, root / 'db.sqlite3'), start_worker=False)
            with TestClient(app) as client:
                for path in ('/', '/index.html'):
                    response = client.get(path)
                    self.assertEqual(response.status_code, 200)
                    self.assertEqual(response.headers['cache-control'], 'no-store')
                    self.assertIn('智学', response.text)
                    cached = client.get(path + '?launch=next', headers={
                        'If-None-Match': response.headers['etag'],
                        'If-Modified-Since': response.headers['last-modified'],
                    })
                    self.assertEqual(cached.status_code, 200)
                    self.assertIn('智学', cached.text)

    def test_frontend_version_tracks_rebuilds_without_restarting_server(self):
        with tempfile.TemporaryDirectory() as directory:
            root = Path(directory)
            frontend = root / 'web1028' / 'dist'
            frontend.mkdir(parents=True)
            index = frontend / 'index.html'
            index.write_text('<script type="module" src="/assets/index-old.js"></script>', encoding='utf-8')
            app = create_app(Settings(root, root / 'db.sqlite3'), start_worker=False)
            with TestClient(app) as client:
                response = client.get('/api/frontend-version')
                self.assertEqual(response.json(), {'entry': '/assets/index-old.js'})
                self.assertEqual(response.headers['cache-control'], 'no-store')
                index.write_text('<script type="module" crossorigin src="/assets/index-new.js"></script>', encoding='utf-8')
                self.assertEqual(client.get('/api/frontend-version').json(), {'entry': '/assets/index-new.js'})
                index.unlink()
                self.assertEqual(client.get('/api/frontend-version').json(), {'entry': None})

    def test_lifespan_initializes_database_without_seeding(self):
        with tempfile.TemporaryDirectory() as directory:
            root = Path(directory)
            settings = Settings(root, root / "data/platform.sqlite3")
            for _ in range(2):
                app = create_app(settings)
                with TestClient(app) as client:
                    response = client.get("/api/health")
                    self.assertEqual(response.status_code, 200)
                    self.assertEqual(response.json(), {
                        "status": "ok", "database": "sqlite", "migrations": ["0001_resources", "0002_test_knowledge_candidates", "0003_auth_users", "0004_student_learning", "0005_teaching", "0006_knowledge_revision", "0007_student_enrollment", "0008_a_target_tables", "0009_chapters_section_videos", "0010_course_memberships", "0011_c_video_understandings", "0012_b_category_knowledge", "0013_category_knowledge_set_lifecycle", "0014_b_unified_model", "0015_c_questions", "0015_section_quizzes", "0015_student_learning_paths", "0016_student_assessment_evidence", "0017_student_quiz_attempts", "0018_course_tasks", "0019_pending_section_video", "0019_student_weekly_goals", "0020_student_inquiry_scores", "0021_student_inquiry_submissions", "0022_student_stage_goals", "0023_course_stage_goals", "0024_quiz_learning_time", "0025_student_goal_history", "0026_documents", "0027_model_call_snapshot", "0028_student_video_notes"],
                    })
                    self.assertNotIn(str(root), response.text)
                    with app.state.database.connection() as connection:
                        self.assertEqual(connection.execute("SELECT count(*) FROM videos").fetchone()[0], 0)

    def test_database_failure_is_reported_without_local_paths(self):
        with tempfile.TemporaryDirectory() as directory:
            root = Path(directory)
            app = create_app(Settings(root, root / "db.sqlite3"))
            with TestClient(app) as client:
                with app.state.database.transaction() as connection:
                    connection.execute("DROP TABLE schema_migrations")
                response = client.get("/api/health")
                self.assertEqual(response.status_code, 503)
                self.assertEqual(response.json(), {"detail": "Database unavailable"})
