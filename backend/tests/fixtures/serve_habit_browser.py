"""Isolated real learning events for habitual daily budgets."""
import sys,shutil,tempfile
from pathlib import Path
from datetime import datetime,timedelta
import uvicorn
ROOT=Path(__file__).resolve().parents[3]
sys.path[:0]=[str(ROOT),str(ROOT/'backend/tests')]
from test_habit_budget import HabitBudgetTests
from backend.app.main import create_app
from backend.app.modules.student.portrait_rules import TZ

if __name__=='__main__':
    tempfile.tempdir=str(ROOT/'.runtime/qa')
    fixture=HabitBudgetTests()
    fixture.setUp()
    try:
        today=datetime.now(TZ).replace(hour=12,minute=0,second=0,microsecond=0)
        for days in [1,2,3]:
            fixture.clock=today-timedelta(days=days)
            session=fixture.start('habit-'+str(days))
            fixture.clock+=timedelta(minutes=1)
            fixture.record(session,'habit-'+str(days),offset=60000,position=60000,seconds=60)
        shutil.copytree(ROOT/'web1028/dist',fixture.db.settings.repository_root/'web1028/dist',dirs_exist_ok=True)
        app=create_app(fixture.db.settings,resource_store=fixture.store,analysis_client=fixture.model,start_worker=False)
        uvicorn.run(app,host='127.0.0.1',port=8033)
    finally:fixture.doCleanups()
