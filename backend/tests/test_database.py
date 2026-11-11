import os
from pathlib import Path
import sqlite3
import tempfile
import unittest
from unittest.mock import patch

from backend.app.core.config import Settings
from backend.app.core.database import Database, utc_now
from backend.app.db import seed_demo


class DatabaseTests(unittest.TestCase):
    def setUp(self):
        self.temp = tempfile.TemporaryDirectory()
        self.addCleanup(self.temp.cleanup)
        self.root = Path(self.temp.name).resolve()
        self.settings = Settings(self.root, self.root / ".runtime/platform.sqlite3")
        self.db = Database(self.settings)
        self.db.initialize()
        seed_demo(self.db)

    def task(self, connection, task="t1", video="demo-video-001", key=None):
        connection.execute("""INSERT INTO video_analysis_tasks
            (task_id, video_id, request_key, requested_by, trigger_type,
             input_snapshot_json, created_at) VALUES (?, ?, ?, 'teacher', 'initial', '{}', ?)""",
            (task, video, key or task, utc_now()))

    def call(self, connection, call="c1", task="t1", number=1):
        connection.execute("""INSERT INTO model_calls
            (call_id, task_id, call_no, model, prompt_version, request_snapshot_json,
             status, started_at) VALUES (?, ?, ?, 'test-model', 'v1', '{}', 'succeeded', ?)""",
            (call, task, number, utc_now()))

    def result(self, connection, result="r1", task="t1", call="c1", video="demo-video-001"):
        now = utc_now()
        connection.execute("""INSERT INTO video_understandings
            (result_id, video_id, source_task_id, source_call_id, content_json, updated_by,
             created_at, updated_at) VALUES (?, ?, ?, ?, '{"segments": []}', 'teacher', ?, ?)""",
            (result, video, task, call, now, now))

    def completed_draft(self, connection):
        self.task(connection)
        self.call(connection)
        self.result(connection)
        connection.execute("UPDATE video_analysis_tasks SET status='succeeded' WHERE task_id='t1'")

    def publish(self, connection):
        connection.execute("UPDATE video_understandings SET review_status='publishing' WHERE result_id='r1'")
        connection.execute("""UPDATE video_understandings SET review_status='published',
            published_json_path='.runtime/resources/published/demo/r1.json',
            published_sha256=?, published_revision=revision, published_by='teacher',
            published_at=? WHERE result_id='r1'""", ("a" * 64, utc_now()))

    def test_paths_do_not_depend_on_working_directory(self):
        with patch.dict(os.environ, {}, clear=True):
            previous = Path.cwd()
            try:
                os.chdir(self.root)
                settings = Settings.from_environment()
            finally:
                os.chdir(previous)
            from backend.app.core.config import REPOSITORY_ROOT
            self.assertEqual(settings.database_path, REPOSITORY_ROOT / ".runtime/platform.sqlite3")
        for value, expected in (("custom/db.sqlite3", self.root / "custom/db.sqlite3"),
                                (str(self.root / "absolute.sqlite3"), self.root / "absolute.sqlite3")):
            with patch.dict(os.environ, {"DATABASE_PATH": value}):
                settings = Settings.from_environment(self.root)
                self.assertEqual(settings.database_path, expected)
                self.assertEqual(settings.resources_path, self.root / ".runtime/resources")
        with self.assertRaises(ValueError):
            self.settings.relative_resource_path(self.root / "outside.json")

    def test_repeated_initialization_and_seed_preserve_user_data(self):
        with self.db.transaction() as connection:
            connection.execute("UPDATE videos SET title='user edit'")
        self.db.initialize()
        seed_demo(self.db)
        with self.db.connection() as connection:
            self.assertEqual(connection.execute("SELECT count(*) FROM videos").fetchone()[0], 1)
            self.assertEqual(connection.execute("SELECT title FROM videos").fetchone()[0], "user edit")
            self.assertEqual(connection.execute("SELECT course_id FROM videos").fetchone()[0], None)
            self.assertEqual(connection.execute("SELECT count(*) FROM schema_migrations").fetchone()[0], 12)
        for directory in ("raw", "published", "logs"):
            self.assertTrue((self.settings.resources_path / directory).is_dir())

    def test_connection_pragmas_and_transaction_rollback(self):
        for _ in range(2):
            with self.db.connection() as connection:
                self.assertEqual(connection.execute("PRAGMA foreign_keys").fetchone()[0], 1)
                self.assertEqual(connection.execute("PRAGMA journal_mode").fetchone()[0], "wal")
                self.assertEqual(connection.execute("PRAGMA busy_timeout").fetchone()[0], 5000)
        with self.assertRaises(RuntimeError):
            with self.db.transaction() as connection:
                connection.execute("UPDATE videos SET title='rollback'")
                raise RuntimeError("fail")
        with self.db.connection() as connection:
            self.assertNotEqual(connection.execute("SELECT title FROM videos").fetchone()[0], "rollback")

    def test_migration_failure_rolls_back_ddl_and_version(self):
        migrations = self.root / "migrations"
        migrations.mkdir()
        # Include existing applied migration, then a failing new one.
        from backend.app.core.database import MIGRATIONS_PATH
        first = MIGRATIONS_PATH / "0001_resources.sql"
        for source in MIGRATIONS_PATH.glob('*.sql'):
            (migrations / source.name).write_text(source.read_text(encoding='utf-8'), encoding='utf-8')
        new = migrations / "0004_bad.sql"
        new.write_text("CREATE TABLE should_rollback (id INTEGER);\nBAD SQL;\n", encoding="utf-8")
        with self.assertRaises(sqlite3.Error):
            self.db.initialize(migrations)
        with self.db.connection() as connection:
            self.assertIsNone(connection.execute("SELECT name FROM sqlite_master WHERE name='should_rollback'").fetchone())
            self.assertEqual(connection.execute("SELECT count(*) FROM schema_migrations").fetchone()[0], 12)
        new.unlink()
        (migrations / first.name).write_text(first.read_text(encoding="utf-8") + "\n-- changed\n", encoding="utf-8")
        with self.assertRaisesRegex(RuntimeError, "Applied migration changed"):
            self.db.initialize(migrations)

    def test_retries_and_reanalysis_have_distinct_records(self):
        with self.db.transaction() as connection:
            self.task(connection)
            self.call(connection)
            self.call(connection, "c2", number=2)
            self.result(connection, call="c2")
            connection.execute("UPDATE video_analysis_tasks SET status='succeeded' WHERE task_id='t1'")
            self.task(connection, "t2")
            connection.execute("UPDATE video_analysis_tasks SET trigger_type='reanalyze' WHERE task_id='t2'")
            self.assertIsNone(connection.execute("SELECT previous_task_id FROM video_analysis_tasks WHERE task_id='t2'").fetchone()[0])
            self.assertEqual(connection.execute("SELECT count(*) FROM model_calls").fetchone()[0], 2)
            self.assertEqual(connection.execute("SELECT count(*) FROM video_understandings").fetchone()[0], 1)
            with self.assertRaises(sqlite3.IntegrityError):
                self.task(connection, "t3")
            with self.assertRaises(sqlite3.IntegrityError):
                self.task(connection, "duplicate", key="t1")
            with self.assertRaises(sqlite3.IntegrityError):
                self.call(connection, "c3", number=2)

    def test_invalid_types_states_json_and_foreign_keys_are_rejected(self):
        with self.db.transaction() as connection:
            self.task(connection)
            for column, value in (("duration_ms", -1), ("duration_ms", 1.5),
                                  ("media_info_json", "invalid"), ("media_info_json", "[]")):
                with self.assertRaises(sqlite3.IntegrityError):
                    connection.execute(f"UPDATE videos SET {column}=?", (value,))
            with self.assertRaises(sqlite3.IntegrityError):
                connection.execute("UPDATE video_analysis_tasks SET status='unknown'")
            with self.assertRaises(sqlite3.IntegrityError):
                connection.execute("UPDATE video_analysis_tasks SET status='succeeded'")
            with self.assertRaises(sqlite3.IntegrityError):
                self.call(connection, task="missing")

    def test_result_chain_cannot_reference_another_task(self):
        with self.db.transaction() as connection:
            self.completed_draft(connection)
            self.task(connection, "t2")
            self.call(connection, "c2", "t2")
            with self.assertRaises(sqlite3.IntegrityError):
                self.result(connection, "r2", "t2", "c1")
            with self.assertRaises(sqlite3.IntegrityError):
                self.result(connection, "r3", "t2", "c2", video="missing")
            with self.assertRaises(sqlite3.IntegrityError):
                connection.execute("UPDATE video_understandings SET source_call_id='c2'")

    def test_publication_freezes_content_and_requires_complete_metadata(self):
        with self.db.transaction() as connection:
            self.completed_draft(connection)
            with self.assertRaises(sqlite3.IntegrityError):
                connection.execute("UPDATE video_understandings SET content_json='{}'")
            connection.execute("UPDATE video_understandings SET content_json='{}', revision=2")
            connection.execute("UPDATE video_understandings SET review_status='publishing'")
            with self.assertRaises(sqlite3.IntegrityError):
                connection.execute("UPDATE video_understandings SET content_json='{\"changed\":true}', revision=3")
            with self.assertRaises(sqlite3.IntegrityError):
                connection.execute("UPDATE video_understandings SET review_status='published'")
            self.publish(connection)
            self.assertEqual(connection.execute("SELECT published_revision=revision FROM video_understandings").fetchone()[0], 1)
            for statement in ("UPDATE video_understandings SET revision=3", "DELETE FROM video_understandings",
                              "UPDATE videos SET title='changed'", "UPDATE video_analysis_tasks SET status='queued'"):
                with self.assertRaises(sqlite3.IntegrityError):
                    connection.execute(statement)
            with self.assertRaises(sqlite3.IntegrityError):
                self.task(connection, "reanalysis")

    def test_publication_cannot_race_with_new_analysis(self):
        with self.db.transaction() as connection:
            self.completed_draft(connection)
            self.task(connection, "t2")
            with self.assertRaises(sqlite3.IntegrityError):
                connection.execute("UPDATE video_understandings SET review_status='publishing'")


if __name__ == "__main__":
    unittest.main()
