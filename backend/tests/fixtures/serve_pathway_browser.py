"""Isolated real-HTTP fixture. No business database mutation."""
import sys
import shutil
from contextlib import asynccontextmanager
from pathlib import Path
import uvicorn
ROOT=Path(__file__).resolve().parents[3]
sys.path[:0]=[str(ROOT),str(ROOT/'backend/tests')]
from test_pathway import PathwayTests
from backend.app.main import create_app
from starlette.responses import FileResponse
from starlette.routing import Route
if __name__=='__main__':
    fixture=PathwayTests()
    fixture.setUp()
    try:
        if '--assessment-demo' in sys.argv:
            from backend.tools.seed_assessment_demo import seed
            seed(fixture.db)
        shutil.copytree(ROOT/'web1028/dist',fixture.db.settings.repository_root/'web1028/dist',dirs_exist_ok=True)
        app=create_app(fixture.db.settings,resource_store=fixture.store,analysis_client=fixture.model,start_worker=False)
        if '--weekly-plan' in sys.argv:
            fixture.bind_weekly_plan_video()
            actual_lifespan = app.router.lifespan_context

            @asynccontextmanager
            async def fixed_clock(app):
                async with actual_lifespan(app):
                    app.state.pathway_service.now = lambda: fixture.clock
                    yield

            app.router.lifespan_context = fixed_clock
        if '--execution' in sys.argv:
            fixture.store.sign=lambda bucket,key: dict(playUrl='http://127.0.0.1:8031/fixture-media.mp4',expiresAt='2030-01-01T00:00:00Z')
            async def media(request):
                return FileResponse(ROOT/'.runtime/qa/student-playback.mp4',media_type='video/mp4')
            app.router.routes.insert(0,Route('/fixture-media.mp4',media))
        uvicorn.run(app,host='127.0.0.1',port=8031)
    finally:
        fixture.doCleanups()
