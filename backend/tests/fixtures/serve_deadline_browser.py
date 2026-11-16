"""Isolated teacher-data fixture, without invoking or changing teacher routes."""
import sys,shutil,tempfile
from pathlib import Path
from datetime import datetime
import uvicorn
ROOT=Path(__file__).resolve().parents[3]
sys.path[:0]=[str(ROOT),str(ROOT/'backend/tests')]
from test_student_deadlines import StudentDeadlineTests
from backend.app.main import create_app
from backend.app.modules.student.portrait_rules import TZ
if __name__=='__main__':
    tempfile.tempdir=str(ROOT/'.runtime/qa')
    fixture=StudentDeadlineTests();fixture.setUp()
    try:
        fixture.clock=datetime.now(TZ)
        fixture.task('expired',-1,'逾期课程任务')
        fixture.task('soon',2,'临近截止任务')
        fixture.task('later',100,'下周课程任务')
        with fixture.db.transaction() as c:
            c.execute("INSERT INTO student_learning_targets VALUES ('deadline-budget','demo-student','2026-01-01',1,'now')")
        shutil.copytree(ROOT/'web1028/dist',fixture.db.settings.repository_root/'web1028/dist',dirs_exist_ok=True)
        uvicorn.run(create_app(fixture.db.settings,resource_store=fixture.store,analysis_client=fixture.model,start_worker=False),host='127.0.0.1',port=8034)
    finally:fixture.doCleanups()
