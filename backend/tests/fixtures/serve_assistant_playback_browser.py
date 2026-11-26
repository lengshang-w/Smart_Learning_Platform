"""Temporary auth/publication/player fixture; no cloud model or user DB writes."""
from pathlib import Path
import json
import shutil
import sys
import tempfile

ROOT = Path(__file__).resolve().parents[3]
sys.path[:0] = [str(ROOT), str(ROOT / 'backend/tests')]
import uvicorn
from starlette.responses import FileResponse, JSONResponse
from starlette.routing import Route
from backend.app.main import create_app
from backend.app.core.config import Settings
from backend.app.core.database import Database
from backend.app.db import seed_demo
from backend.app.modules.resources.analysis import AnalysisService, seed_test_candidates
from backend.app.modules.resources.publication import PublicationService
from test_analysis import FakeModel, reply
from test_uploads import FakeStore


class LocalStore(FakeStore):
    def sign(self, bucket, key):
        return {'playUrl': 'http://127.0.0.1:8041/fixture-media.mp4', 'expiresAt': '2030-01-01T00:00:00Z'}


if __name__ == '__main__':
    with tempfile.TemporaryDirectory(prefix='assistant-playback-') as directory:
        root = Path(directory)
        shutil.copytree(ROOT / 'web1028/dist', root / 'web1028/dist')
        settings = Settings(root, root / 'fixture.sqlite3')
        db = Database(settings)
        db.initialize(); seed_demo(db); seed_test_candidates(db)
        raw = reply(); answer = json.loads(raw['answer_text'])
        answer['segments'][0].update(start_time='00:00:02', end_time='00:00:04')
        raw['answer_text'] = json.dumps(answer)
        model, store = FakeModel([raw]), LocalStore()
        analysis = AnalysisService(db, store, model)
        task = analysis.create('demo-video-001', 'demo-teacher', 'fixture', 'inverse-matrix-test-v1')
        analysis.process_one()
        publication = PublicationService(db)
        result_id = analysis.task(task['taskId'])['resultId']
        publication.publish(result_id, 'demo-teacher', 1)
        resource = publication.read_published(result_id)['segments'][0]
        app = create_app(settings, resource_store=store, start_worker=False)

        async def info(request):
            return JSONResponse({'resource': resource})

        async def media(request):
            return FileResponse(ROOT / '.runtime/qa/student-playback.mp4', media_type='video/mp4')

        async def stop(request):
            server.should_exit = True
            return JSONResponse({'ok': True})

        app.router.routes[:0] = [Route('/fixture-info', info), Route('/fixture-media.mp4', media),
                                Route('/fixture-stop', stop, methods=['POST'])]
        server = uvicorn.Server(uvicorn.Config(app, host='127.0.0.1', port=8041, log_level='warning'))
        server.run()
