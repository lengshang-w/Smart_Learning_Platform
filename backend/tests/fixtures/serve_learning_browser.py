"""Isolated browser fixture: real auth/SQLite/publication/learning, fake C model and local media.
Run from repo root after frontend build. Never seeds the user's platform database.
"""
import sys
import shutil
import tempfile
from pathlib import Path
import uvicorn
from starlette.responses import FileResponse
from starlette.routing import Route

ROOT = Path(__file__).resolve().parents[3]
sys.path.insert(0, str(ROOT))
sys.path.insert(0, str(ROOT / 'backend/tests'))
from test_analysis import FakeModel
from test_uploads import FakeStore
from backend.app.core.config import Settings
from backend.app.core.database import Database
from backend.app.db import seed_demo
from backend.app.main import create_app
from backend.app.modules.resources.analysis import AnalysisService, seed_test_candidates
from backend.app.modules.resources.publication import PublicationService


class LocalStore(FakeStore):
    def sign(self, bucket, key):
        return {'playUrl': 'http://127.0.0.1:8001/fixture-media.mp4', 'expiresAt': '2030-01-01T00:00:00Z'}


if __name__ == '__main__':
    with tempfile.TemporaryDirectory(prefix='learning-browser-') as directory:
        root = Path(directory)
        shutil.copytree(ROOT / 'web1028/dist', root / 'web1028/dist')
        db = Database(Settings(root, root / 'test.sqlite3'))
        db.initialize(); seed_demo(db); seed_test_candidates(db)
        store, model = LocalStore(), FakeModel()
        analysis = AnalysisService(db, store, model)
        task = analysis.create('demo-video-001', 'fixture-teacher', 'fixture', 'inverse-matrix-test-v1')
        analysis.process_one()
        PublicationService(db).publish(analysis.task(task['taskId'])['resultId'], 'fixture-teacher', 1)
        app = create_app(db.settings, resource_store=store, analysis_client=model, start_worker=False)
        async def media(request):
            return FileResponse(ROOT / '.runtime/qa/student-playback.mp4', media_type='video/mp4')
        app.router.routes.insert(0, Route('/fixture-media.mp4', media))
        uvicorn.run(app, host='127.0.0.1', port=8001, proxy_headers=False)
