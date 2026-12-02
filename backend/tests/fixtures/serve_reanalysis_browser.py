"""Isolated reanalysis UI fixture: temporary database and fake model/OSS."""
from contextlib import asynccontextmanager
import json
from pathlib import Path
import shutil
import sys
import tempfile

ROOT = Path(__file__).resolve().parents[3]
sys.path[:0] = [str(ROOT), str(ROOT / 'backend/tests')]
import uvicorn
from starlette.responses import JSONResponse
from starlette.routing import Route
from backend.app.main import create_app
from backend.app.core.config import Settings
from backend.app.db import seed_demo
from test_analysis import FakeModel, reply
from test_uploads import FakeStore

if __name__ == '__main__':
    with tempfile.TemporaryDirectory() as directory:
        root = Path(directory)
        shutil.copytree(ROOT / 'web1028/dist', root / 'web1028/dist')
        model = FakeModel()
        app = create_app(Settings(root, root / 'fixture.sqlite3'), resource_store=FakeStore(), analysis_client=model, start_worker=False)
        original = app.router.lifespan_context
        info = {}

        @asynccontextmanager
        async def lifespan(app):
            async with original(app):
                seed_demo(app.state.database)
                with app.state.database.connection() as c:
                    category = c.execute("SELECT category_id FROM videos WHERE video_id='demo-video-001'").fetchone()[0]
                    points = [dict(row) for row in c.execute('SELECT point_id,name FROM knowledge_points WHERE category_id=? ORDER BY sort_order,point_id', (category,))]
                raw = reply()
                answer = json.loads(raw['answer_text'])
                answer['segments'][0]['knowledge_points'] = [points[0]['name']]
                raw['answer_text'] = json.dumps(answer)
                model.replies = [raw]
                task = app.state.analysis_service.create('demo-video-001', 'demo-teacher', 'fixture-initial', 'category:' + category)
                app.state.analysis_service.process_one()
                assert app.state.analysis_service.task(task['taskId'])['status'] == 'succeeded'
                with app.state.database.transaction() as c:
                    video = dict(c.execute("SELECT * FROM videos WHERE video_id='demo-video-001'").fetchone())
                    video.update(video_id='fixture-initial-video', title='首次理解测试视频', oss_object_key='videos/fixture-initial.mp4')
                    c.execute(f"INSERT INTO videos ({','.join(video)}) VALUES ({','.join('?' for _ in video)})", tuple(video.values()))
                info.update(categoryId=category, videoId='demo-video-001', initialVideoId='fixture-initial-video', points=points)
                yield

        app.router.lifespan_context = lifespan

        async def fixture_info(request):
            return JSONResponse(info)

        async def fixture_revision(request):
            with app.state.database.transaction() as c:
                c.execute('UPDATE course_categories SET knowledge_revision=knowledge_revision+1 WHERE category_id=?', (info['categoryId'],))
            return JSONResponse({'ok': True})

        async def fixture_snapshot(request):
            with app.state.database.connection() as c:
                row = c.execute("SELECT input_snapshot_json FROM video_analysis_tasks WHERE status='queued' AND video_id=?",
                                (request.query_params.get('videoId', info['videoId']),)).fetchone()
            return JSONResponse(json.loads(row[0]) if row else {})

        async def fixture_stop(request):
            server.should_exit = True
            return JSONResponse({'ok': True})

        app.router.routes[:0] = [Route('/fixture-info', fixture_info), Route('/fixture-revision', fixture_revision, methods=['POST']),
                                Route('/fixture-snapshot', fixture_snapshot), Route('/fixture-stop', fixture_stop, methods=['POST'])]
        server = uvicorn.Server(uvicorn.Config(app, host='127.0.0.1', port=8038, log_level='warning'))
        server.run()
