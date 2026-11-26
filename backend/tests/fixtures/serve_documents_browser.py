"""Isolated browser fixture: real HTTP and SQLite, fake OSS, no model calls."""
import argparse
from contextlib import asynccontextmanager
import io
import os
from pathlib import Path
import shutil
import sys
import tempfile

ROOT=Path(__file__).resolve().parents[3]
sys.path[:0]=[str(ROOT),str(ROOT/'backend/tests')]
import uvicorn
from starlette.responses import JSONResponse, Response
from starlette.routing import Route
from backend.app.main import create_app
from backend.app.core.config import Settings
from test_documents import PdfStore, pdf_bytes, setup_course


if __name__=='__main__':
    parser=argparse.ArgumentParser(); parser.add_argument('--port',type=int,default=8037); args=parser.parse_args()
    # Isolate layout tests from paid model requests; full pipeline has separate tests.
    with tempfile.TemporaryDirectory() as directory:
        root=Path(directory)
        shutil.copytree(ROOT/'web1028/dist',root/'web1028/dist')
        app=create_app(Settings(root,root/'test.sqlite3'),resource_store=PdfStore(),start_worker=False)
        original=app.router.lifespan_context
        info={}
        @asynccontextmanager
        async def lifespan(app):
            async with original(app):
                app.state.knowledge_update_service.updater=lambda root: {'built':1,'skipped':2,'paragraphs':1,'knowledge_points':1}
                db=app.state.database
                teaching,course,section=setup_course(db)
                teaching.set_roster(course,['demo-student'],'demo-teacher')
                with db.transaction() as c:
                    user=dict(c.execute("SELECT * FROM users WHERE user_id='demo-teacher'").fetchone())
                    user.update(user_id='document-other-teacher',username='document-teacher2',name='资料教师')
                    c.execute(f"INSERT INTO users ({','.join(user)}) VALUES ({','.join('?' for _ in user)})",tuple(user.values()))
                docs=app.state.document_service
                first=docs.upload(io.BytesIO(pdf_bytes()),'讲义.pdf','参考资料 A','demo-teacher','linear-algebra-test')
                second=docs.upload(io.BytesIO(pdf_bytes()),'讲义.pdf','参考资料 B','document-other-teacher','linear-algebra-test')
                info.update(courseId=course,sectionId=section,categoryId='linear-algebra-test',
                            firstId=first['documentId'],secondId=second['documentId'])
                yield
        app.router.lifespan_context=lifespan
        async def fixture_info(request):return JSONResponse(info)
        async def fixture_pdf(request):return Response(pdf_bytes(),media_type='application/pdf')
        async def fixture_stop(request):
            server.should_exit=True
            return JSONResponse({'stopping':True})
        app.router.routes[:0]=[Route('/fixture-info',fixture_info),Route('/fixture-pdf',fixture_pdf),Route('/fixture-stop',fixture_stop,methods=['POST'])]
        server=uvicorn.Server(uvicorn.Config(app,host='127.0.0.1',port=args.port,log_level='warning'))
        server.run()
