"""Explicit local demo: python -m backend.tools.seed_assessment_demo.

Never called at application startup. Repeated execution does not overwrite grades.
"""
from types import SimpleNamespace as NS
from datetime import datetime,timedelta,timezone
from backend.app.core.config import Settings
from backend.app.core.database import Database
from backend.app.modules.teaching.service import TeachingService
from backend.app.modules.student.enrollment import EnrollmentService

TITLE='【演示成绩】线性代数学习路径'
PREFIX='a-assessment-demo-v1-'


def seed(db):
    service=TeachingService(db)
    with db.connection() as c:
        user=c.execute("SELECT user_id FROM users WHERE user_id='demo-student' AND role='student'").fetchone()
        teacher=c.execute("SELECT user_id FROM users WHERE user_id='demo-teacher' AND role='teacher'").fetchone()
        if not user or not teacher: raise RuntimeError('Demo student and teacher accounts must already exist')
        points=[dict(r) for r in c.execute("SELECT point_id,name FROM knowledge_points WHERE category_id='linear-algebra-test' ORDER BY sort_order LIMIT 3")]
        if len(points)!=3: raise RuntimeError('Expected category vocabulary is unavailable')
        old=c.execute('SELECT course_id FROM courses WHERE name=? AND teacher_id=? AND category_id=?',(TITLE,teacher[0],'linear-algebra-test')).fetchone()
    if old:
        cid=old[0]
    else:
        cid=service.create_course(NS(name=TITLE,category_id='linear-algebra-test'),teacher[0])['courseId']
        chapter=service.create_chapter(cid,NS(title='测验成绩演示',sort_order=1))['chapterId']
        service.create_section(cid,NS(chapter_id=chapter,title='知识点复习资料待补充',sort_order=1))
        service.publish_course(cid,teacher[0])
        EnrollmentService(db,service).add(cid,user[0],teacher[0])
    # quiz1 latest attempt replaces its first attempt; quiz2 provides another observation.
    examples=[('q1',1,[(points[0],8,40),(points[1],12,40),(points[2],18,20)]),
              ('q1',2,[(points[0],12,40),(points[1],20,40),(points[2],18,20)]),
              ('q2',1,[(points[0],6,20),(points[1],30,60),(points[2],16,20)]),
              ('q3',1,[])]
    with db.transaction() as c:
        for index,(quiz,attempt,parts) in enumerate(examples):
            rid=PREFIX+quiz+'-'+str(attempt)
            # Reject foreign ownership of reserved IDs instead of overwriting.
            existing=c.execute('SELECT student_id,course_id,source FROM student_assessment_results WHERE result_id=?',(rid,)).fetchone()
            if existing:
                if tuple(existing)!=(user[0],cid,'demo'): raise RuntimeError('Demo result ID collision')
                continue
            score=sum(x[1] for x in parts) if parts else 45
            maximum=sum(x[2] for x in parts) if parts else 100
            stamp=(datetime.now(timezone.utc)-timedelta(days=4-index)).isoformat()
            c.execute('INSERT INTO student_assessment_results VALUES (?,?,?,?,?,?,?,?,?,?,?)',
                (rid,user[0],cid,quiz,'演示测验 '+quiz,attempt,score,maximum,'final','demo',stamp))
            c.executemany('INSERT INTO student_assessment_point_scores VALUES (?,?,?,?)',
                [(rid,point['point_id'],value,maximum) for point,value,maximum in parts])
    return cid


if __name__=='__main__':
    db=Database(Settings.from_environment())
    db.initialize()
    backup=db.backup()
    cid=seed(db)
    from backend.app.modules.student.assessments import AssessmentGateway
    report=next(r for r in AssessmentGateway(db).read('demo-student')['assessmentSummary'] if r['courseId']==cid)
    print('Demo course:',cid)
    print('Normalized point scores:',[p['percentage'] for p in report['points']])
    print('Latest tests:',len(report['tests']),'Unmapped tests:',len(report['unmappedQuizzes']))
    print('Backup:',backup)
