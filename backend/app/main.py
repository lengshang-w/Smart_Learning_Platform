from contextlib import asynccontextmanager
import re
from pathlib import Path
import sqlite3
import os

from fastapi import FastAPI, HTTPException, Request
from fastapi.responses import FileResponse, JSONResponse
from fastapi.staticfiles import StaticFiles
from starlette.exceptions import HTTPException as StarletteHTTPException
from dotenv import load_dotenv
from filelock import Timeout

from .core.config import Settings
from .core.database import Database
from .core.config import REPOSITORY_ROOT
from .core.auth import AuthService
from .admin_routes import router as admin_router
from .auth_routes import router as auth_router
from .modules.resources.router import router as resource_router, playback_router
from .modules.resources.question_router import router as question_router
from .modules.resources.oss import OssStore
from .modules.resources.uploads import UploadService, UploadError
from .modules.resources.documents import DocumentService
from .modules.resources.document_store import DocumentStore
from .modules.resources.document_router import router as document_router
from .modules.resources.knowledge_update import KnowledgeUpdateService
from .modules.resources.limits import UploadLimitMiddleware
from .modules.resources.analysis import AnalysisService
from .modules.resources.qwen import QwenClient
from .modules.resources.publication import PublicationService
from .modules.resources.playback import PlaybackService
from .modules.resources.category import assign_test_category_owner
from .modules.student.router import router as student_router
from .modules.student.service import LearningService
from .modules.student.enrollment import EnrollmentService
from .modules.student.learning_plan import LearningPlanService
from .modules.student.pathway import PathwayService
from .modules.teaching.router import router as teaching_router
from .modules.teaching.service import TeachingService
from .modules.teaching.gateway import CourseTeachingGateway
from .modules.teaching.errors import TeachingError
from .modules.teaching.quizzes import QuizService
from .modules.assistant.router import router as assistant_router
from .modules.assistant.service import AssistantService


def create_app(settings: Settings | None = None, resource_store=None, analysis_client=None, start_worker=True, teaching_gateway=None, portrait_gateway=None, assistant_factory=None) -> FastAPI:
    frontend = (settings.repository_root if settings else REPOSITORY_ROOT) / 'web1028' / 'dist'

    @asynccontextmanager
    async def lifespan(app: FastAPI):
        load_dotenv(REPOSITORY_ROOT / 'backend' / '.env', override=False)
        runtime_settings = settings or Settings.from_environment()
        if not (Path.home() / '.mineru').is_dir():
            os.environ.setdefault('MINERU_HOME', str(runtime_settings.repository_root / '.runtime' / 'mineru'))
        database = Database(runtime_settings)
        database.initialize()
        app.state.database = database
        app.state.auth_service = AuthService(database, secure=os.getenv('AUTH_SECURE_COOKIE', 'false').lower() == 'true')
        app.state.auth_service.initialize()
        assign_test_category_owner(database)
        app.state.upload_service = UploadService(database, resource_store or OssStore())
        app.state.document_service = DocumentService(database, resource_store or DocumentStore(database))
        app.state.analysis_service = AnalysisService(database, app.state.upload_service.store, analysis_client or QwenClient())
        app.state.publication_service = PublicationService(database)
        app.state.playback_service = PlaybackService(database, app.state.publication_service, app.state.upload_service.store)
        target = os.getenv('STUDY_TARGET_MINUTES', '30').strip()
        target_minutes = float(target) if target else None
        if target_minutes is not None and not 0 < target_minutes <= 1440:
            raise ValueError('STUDY_TARGET_MINUTES must be positive and at most 1440, or blank')
        teaching_service = TeachingService(database)
        app.state.teaching_service = teaching_service
        app.state.quiz_service = QuizService(database)
        app.state.assistant_service = AssistantService(assistant_factory) if assistant_factory else AssistantService()
        app.state.knowledge_update_service = KnowledgeUpdateService(app.state.document_service, app.state.assistant_service)
        app.state.enrollment_service = EnrollmentService(database, teaching_service)
        app.state.learning_plan_service = LearningPlanService(database)
        gateway = teaching_gateway or CourseTeachingGateway(teaching_service)
        app.state.learning_service = LearningService(database, app.state.publication_service, gateway, target_minutes=target_minutes, portrait_gateway=portrait_gateway or app.state.learning_plan_service)
        app.state.pathway_service = PathwayService(database, app.state.learning_service)
        app.state.learning_plan_service.daily_refresh = app.state.pathway_service.refresh_due
        app.state.learning_plan_service.start()
        if start_worker:
            app.state.analysis_service.start()
        try:
            yield
        finally:
            app.state.knowledge_update_service.stop()
            app.state.learning_plan_service.stop()
            app.state.analysis_service.stop()

    app = FastAPI(title="Smart Learning Platform", lifespan=lifespan)
    app.add_middleware(UploadLimitMiddleware)
    app.include_router(admin_router)
    app.include_router(auth_router)
    app.include_router(resource_router)
    app.include_router(document_router)
    app.include_router(question_router)
    app.include_router(playback_router)
    app.include_router(student_router)
    app.include_router(teaching_router)
    app.include_router(assistant_router)

    @app.middleware('http')
    async def api_policy(request: Request, call_next):
        if request.url.path.startswith('/api/'):
            if request.method not in ('GET', 'HEAD', 'OPTIONS'):
                allowed = {str(request.base_url).rstrip('/')}
                allowed.update(origin.strip().rstrip('/') for origin in os.getenv(
                    'FRONTEND_ORIGIN', 'http://127.0.0.1:5188,http://localhost:5188').split(',') if origin.strip())
                origin = request.headers.get('origin')
                if (origin is not None and origin not in allowed) or request.headers.get('sec-fetch-site') == 'cross-site':
                    return JSONResponse(status_code=403, content={'message': '请求来源无效'}, headers={'Cache-Control': 'no-store'})
            response = await call_next(request)
            response.headers['Cache-Control'] = 'no-store'
            return response
        response = await call_next(request)
        response.headers['X-Content-Type-Options'] = 'nosniff'
        if request.url.path in ('/', '/index.html'):
            # The HTML entry must always refer to the currently deployed scripts.
            response.headers['Cache-Control'] = 'no-store'
        return response

    @app.exception_handler(StarletteHTTPException)
    async def http_error(request, error):
        # Keep the former login API's message contract, and FastAPI detail for business routes.
        key = 'message' if request.url.path.startswith('/api/auth/') else 'detail'
        return JSONResponse(status_code=error.status_code, content={key: error.detail}, headers=error.headers)

    @app.exception_handler(UploadError)
    async def upload_error(request, error):
        return JSONResponse(status_code=error.status, content={
            'code': error.code, 'message': error.message, **error.extra,
        })

    @app.exception_handler(TeachingError)
    async def teaching_error(request, error):
        return JSONResponse(status_code=error.status, content={
            'code': error.code, 'message': error.message,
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

    @app.get('/api/frontend-version', tags=['platform'])
    def frontend_version():
        # Read on every request: a running server can serve a newly built frontend.
        try:
            html = (frontend / 'index.html').read_text(encoding='utf-8')
        except OSError:
            return {'entry': None}
        entry = re.search(r'<script\b[^>]*\bsrc=[\"\']([^\"\']+)[\"\']', html, re.IGNORECASE)
        return {'entry': entry.group(1) if entry else None}

    @app.api_route('/api/{path:path}', methods=['GET', 'HEAD', 'POST', 'PUT', 'PATCH', 'DELETE', 'OPTIONS'], include_in_schema=False)
    def unknown_api(path: str):
        raise HTTPException(404, '接口不存在')

    if (frontend / 'index.html').is_file():
        @app.get('/', include_in_schema=False)
        @app.get('/index.html', include_in_schema=False)
        def frontend_entry():
            # Always return the entry bytes, even when an old tab supplies ETag
            # or Last-Modified validators from a previous server/build.
            return FileResponse(frontend / 'index.html', headers={
                'Cache-Control': 'no-store', 'Pragma': 'no-cache', 'Expires': '0',
            })

        app.mount('/', StaticFiles(directory=frontend, html=True), name='frontend')
    else:
        @app.get('/', include_in_schema=False)
        def missing_frontend():
            return JSONResponse(status_code=503, content={'message': '前端尚未构建：请在 web1028 执行 pnpm build，然后重启 Python 服务；开发时使用 5188 端口。'})

    return app


def get_database(request: Request) -> Database:
    """Future A/B/C routes can use Depends(get_database). No shared connection."""
    return request.app.state.database


app = create_app()
