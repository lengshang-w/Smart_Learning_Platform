from contextlib import closing
import json
from pathlib import Path
import shutil
import sqlite3
import tempfile
import unittest

from backend.app.core.config import Settings
from backend.app.core.database import Database
from backend.app.modules.resources.publication import PublicationService
from backend.app.modules.resources.playback import PlaybackService
from test_uploads import FakeStore
from backend.tools.import_linear_algebra_demo import import_demo
from backend.tools.import_published_video import PACKAGE, import_video


class PublishedVideoImportTests(unittest.TestCase):
    def setUp(self):
        temporary = tempfile.TemporaryDirectory()
        self.addCleanup(temporary.cleanup)
        self.root = Path(temporary.name)
        self.settings = Settings(self.root, self.root / 'target.sqlite3')
        self.data = json.loads((PACKAGE / 'data.json').read_text(encoding='utf-8'))
        self.video = self.data['videos'][0]
        self.result = self.data['video_understandings'][0]

    def test_fresh_import_preserves_publication_and_repeat_import_adds_zero(self):
        summary = import_video(self.settings)
        self.assertEqual(summary['insertedRows'], 4)
        self.assertTrue(Path(summary['databaseBackup']).is_file())
        db = Database(self.settings)
        formal = PublicationService(db).read_published(self.result['result_id'])
        self.assertEqual(formal['video_id'], self.video['video_id'])
        self.assertEqual(len(formal['segments']), 7)
        segment = formal['segments'][0]
        playback = PlaybackService(db, PublicationService(db), FakeStore()).get(segment_id=segment['segment_id'])
        self.assertEqual(playback['videoId'], self.video['video_id'])
        self.assertEqual(playback['startMs'], segment['start_ms'])
        self.assertEqual(playback['endMs'], segment['end_ms'])
        self.assertEqual(import_video(self.settings)['insertedRows'], 0)
        with db.connection() as c:
            self.assertEqual(c.execute('SELECT review_status FROM video_understandings').fetchone()[0], 'published')
            self.assertIsNone(c.execute('SELECT raw_response_path FROM model_calls').fetchone()[0])
            self.assertEqual(c.execute('PRAGMA foreign_key_check').fetchall(), [])

    def test_import_after_previous_course_package_retains_all_old_videos(self):
        self.assertGreater(import_demo(self.settings), 0)
        db = Database(self.settings)
        with db.connection() as c:
            before = {row[0] for row in c.execute('SELECT video_id FROM videos')}
        self.assertEqual(import_video(self.settings)['insertedRows'], 4)
        with db.connection() as c:
            after = {row[0] for row in c.execute('SELECT video_id FROM videos')}
        self.assertEqual(after, before | {self.video['video_id']})
        self.assertEqual(import_video(self.settings)['insertedRows'], 0)

    def test_existing_different_video_is_not_overwritten(self):
        db = Database(self.settings)
        db.initialize()
        video = {**self.video, 'title': '组员已有的不同记录'}
        with db.transaction() as c:
            c.execute(f"INSERT INTO videos ({','.join(video)}) VALUES ({','.join('?' for _ in video)})", tuple(video.values()))
        with self.assertRaisesRegex(ValueError, '已有不同记录'):
            import_video(self.settings)
        with db.connection() as c:
            self.assertEqual(c.execute('SELECT title FROM videos').fetchone()[0], video['title'])
            self.assertEqual(c.execute('SELECT count(*) FROM video_analysis_tasks').fetchone()[0], 0)

    def test_existing_different_publication_rolls_back_import(self):
        db = Database(self.settings)
        db.initialize()
        path = self.settings.resources_path / 'published' / (self.result['result_id'] + '.json')
        path.write_bytes(b'existing different file')
        with self.assertRaisesRegex(ValueError, '已有不同的正式文件'):
            import_video(self.settings)
        self.assertEqual(path.read_bytes(), b'existing different file')
        with db.connection() as c:
            self.assertEqual(c.execute('SELECT count(*) FROM videos').fetchone()[0], 0)
            self.assertEqual(c.execute('SELECT count(*) FROM model_calls').fetchone()[0], 0)

    def test_corrupt_publication_is_rejected_before_database_created(self):
        copy = self.root / 'package'
        shutil.copytree(PACKAGE, copy)
        (copy / 'published' / (self.result['result_id'] + '.json')).write_bytes(b'corrupt')
        with self.assertRaisesRegex(ValueError, '正式 JSON 哈希不匹配'):
            import_video(self.settings, copy)
        self.assertFalse(self.settings.database_path.exists())

    def test_missing_point_dependency_does_not_import_video(self):
        copy = self.root / 'package'
        shutil.copytree(PACKAGE, copy)
        path = copy / 'manifest.json'
        manifest = json.loads(path.read_text(encoding='utf-8'))
        manifest['required_points'].append({'point_id': 'not-present', 'name': '尚未同步的知识点'})
        path.write_text(json.dumps(manifest), encoding='utf-8')
        with self.assertRaisesRegex(ValueError, '知识点缺失或身份冲突'):
            import_video(self.settings, copy)
        with closing(sqlite3.connect(self.settings.database_path)) as c:
            self.assertEqual(c.execute('SELECT count(*) FROM videos').fetchone()[0], 0)


if __name__ == '__main__':
    unittest.main()
