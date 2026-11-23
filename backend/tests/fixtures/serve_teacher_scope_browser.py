"""Isolated two-teacher fixture for profile scope browser verification."""
import sys
import shutil
from pathlib import Path
import uvicorn
ROOT = Path(__file__).resolve().parents[3]
sys.path[:0] = [str(ROOT), str(ROOT / 'backend/tests')]
from test_teacher_student_scope import TeacherStudentScopeTests
from backend.app.main import create_app

if __name__ == '__main__':
    fixture = TeacherStudentScopeTests()
    fixture.setUp()
    try:
        fixture.enrollment.add(fixture.cid, 'demo-student', 'demo-teacher')
        shutil.copytree(ROOT / 'web1028/dist', fixture.db.settings.repository_root / 'web1028/dist', dirs_exist_ok=True)
        app = create_app(fixture.db.settings, resource_store=fixture.store, analysis_client=fixture.model, start_worker=False)
        uvicorn.run(app, host='127.0.0.1', port=8033)
    finally:
        fixture.doCleanups()
