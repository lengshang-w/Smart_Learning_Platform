from contextlib import asynccontextmanager
import sqlite3

from fastapi import FastAPI, HTTPException, Request
from fastapi.responses import JSONResponse
from dotenv import load_dotenv
from filelock import Timeout

from .core.config import Settings
from .core.database import Database
from .core.config import REPOSITORY_ROOT
from .modules.resources.router import router as resource_router, playback_router
from .modules.resources.oss import OssStore
from .modules.resources.uploads import UploadService, UploadError
from .modules.resources.limits import UploadLimitMiddleware
from .modules.resources.analysis import AnalysisService
from .modules.resources.qwen import QwenClient
from .modules.resources.publication import PublicationService
from .modules.resources.playback import PlaybackService


def create_app(settings: Settings | None = None, resource_store=None, analysis_client=None, start_worker=True) -> FastAPI:
    @asynccontextmanager
    async def lifespan(app: FastAPI):
        load_dotenv(REPOSITORY_ROOT / 'backend' / '.env', override=False)
        database = Database(settings or Settings.from_environment())
        database.initialize()
        app.state.database = database
        app.state.upload_service = UploadService(database, resource_store or OssStore())
        app.state.analysis_service = AnalysisService(database, app.state.upload_service.store, analysis_client or QwenClient())
        app.state.publication_service = PublicationService(database)
        app.state.playback_service = PlaybackService(database, app.state.publication_service, app.state.upload_service.store)
        if start_worker:
            app.state.analysis_service.start()
        try:
            yield
        finally:
            app.state.analysis_service.stop()

    app = FastAPI(title="Smart Learning Platform", lifespan=lifespan)
    app.add_middleware(UploadLimitMiddleware)
    app.include_router(resource_router)
    app.include_router(playback_router)

    @app.exception_handler(UploadError)
    async def upload_error(request, error):
        return JSONResponse(status_code=error.status, content={
            'code': error.code, 'message': error.message, **error.extra,
        })

    @app.exception_handler(sqlite3.Error)
    async def database_error(request, error):
        return JSONResponse(status_code=503, content={
            'code': 'DATABASE_UNAVAILABLE', 'message': '数据库暂不可用，请稍后重试；已存在的待登记记录可恢复。',
        })

    @app.exception_handler(Timeout)
    async def lock_error(request, error):
        return JSONResponse(status_code=409, content={'code': 'UPLOAD_BUSY', 'message': '相同文件正在处理，请稍后重试'})

    @app.get("/api/health", tags=["platform"])
    def health(request: Request):
        try:
            return request.app.state.database.health()
        except sqlite3.Error as error:
            raise HTTPException(503, "Database unavailable") from error

    return app


def get_database(request: Request) -> Database:
    """Future A/B/C routes can use Depends(get_database). No shared connection."""
    return request.app.state.database


app = create_app()
