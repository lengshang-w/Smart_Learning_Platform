from pathlib import Path
import tempfile
import unittest

from fastapi.testclient import TestClient

from backend.app.core.config import Settings
from backend.app.main import create_app


class ApplicationTests(unittest.TestCase):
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
                        "status": "ok", "database": "sqlite", "migrations": ["0001_resources", "0002_test_knowledge_candidates", "0003_auth_users", "0004_student_learning", "0005_teaching", "0006_knowledge_revision", "0007_student_enrollment", "0008_a_target_tables", "0009_chapters_section_videos", "0010_course_memberships", "0011_c_video_understandings", "0012_b_category_knowledge", "0013_category_knowledge_set_lifecycle", "0014_b_unified_model", "0015_quiz"],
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
