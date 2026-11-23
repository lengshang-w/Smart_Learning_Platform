"""Isolated real HTTP quiz fixture; never changes the user's database."""
import shutil
import sys
import tempfile
from pathlib import Path
import uvicorn
ROOT=Path(__file__).resolve().parents[3]
sys.path[:0]=[str(ROOT),str(ROOT/'backend/tests')]
from test_student_quizzes import StudentQuizTests
from backend.app.main import create_app

if __name__=='__main__':
    tempfile.tempdir=str(ROOT/'.runtime/qa')
    fixture=StudentQuizTests()
    fixture.setUp()
    try:
        if '--locked' in sys.argv:
            from test_teaching import seed_video
            seed_video(fixture.db, 'locked-video', published=True)
            fixture.teaching.unpublish_course(fixture.cid)
            fixture.teaching.bind_videos(fixture.sid, ['locked-video'], ['locked-video'])
            fixture.teaching.publish_course(fixture.cid, fixture.teacher)
        # q2 has its own real canonical point so partial credit creates a 50% weakness.
        with fixture.db.transaction() as c:
            point=c.execute("SELECT point_id FROM knowledge_points WHERE category_id='linear-algebra-test' AND point_id NOT IN (SELECT point_id FROM question_knowledge_points) LIMIT 1").fetchone()[0]
            c.execute("INSERT INTO question_knowledge_points VALUES ('q2',?)",(point,))
        shutil.copytree(ROOT/'web1028/dist',fixture.db.settings.repository_root/'web1028/dist',dirs_exist_ok=True)
        app=create_app(fixture.db.settings,start_worker=False)
        uvicorn.run(app,host='127.0.0.1',port=8032)
    finally:
        fixture.doCleanups()
