"""Transactional member lifecycle. Learning facts never depend on deletable memberships."""
from fastapi import HTTPException
from ...core.database import utc_now


def require_course(c, course):
    row=c.execute('SELECT status FROM courses WHERE course_id=?',(course,)).fetchone()
    if not row:raise HTTPException(404,'课程不存在')
    return row


def require_student(c, student):
    if not c.execute("SELECT 1 FROM users WHERE user_id=? AND role='student' AND status='active'",(student,)).fetchone():
        raise HTTPException(422,'只能添加存在且启用的学生账号')


def touch(c, course, actor, now):
    c.execute('''INSERT INTO course_roster_settings VALUES (?,?,?) ON CONFLICT(course_id) DO UPDATE SET
        updated_at=excluded.updated_at,updated_by=excluded.updated_by''',(course,now,actor))


def activate(c, course, student, actor, source):
    require_course(c,course);require_student(c,student)
    old=c.execute('SELECT * FROM course_memberships WHERE course_id=? AND student_id=?',(course,student)).fetchone()
    if old and old['status']=='active':return dict(old)
    now=utc_now()
    c.execute('''INSERT INTO course_memberships VALUES (?,?,'active',?,?,NULL,?,?,1)
        ON CONFLICT(course_id,student_id) DO UPDATE SET status='active',join_source=excluded.join_source,
        joined_at=excluded.joined_at,left_at=NULL,updated_at=excluded.updated_at,operated_by=excluded.operated_by,
        revision=course_memberships.revision+1''',(course,student,source,now,now,actor))
    touch(c,course,actor,now)
    return dict(c.execute('SELECT * FROM course_memberships WHERE course_id=? AND student_id=?',(course,student)).fetchone())


def deactivate(c, course, student, actor, status, revision):
    require_course(c,course)
    row=c.execute('SELECT * FROM course_memberships WHERE course_id=? AND student_id=?',(course,student)).fetchone()
    if not row:raise HTTPException(404,'课程成员不存在')
    if row['status']==status and row['revision']==revision+1:return dict(row)
    if row['revision']!=revision or row['status']!='active':raise HTTPException(409,'成员关系已变化，请刷新后重试')
    now=utc_now()
    c.execute('UPDATE course_memberships SET status=?,left_at=?,updated_at=?,operated_by=?,revision=revision+1 WHERE course_id=? AND student_id=?',
              (status,now,now,actor,course,student))
    touch(c,course,actor,now)
    return dict(c.execute('SELECT * FROM course_memberships WHERE course_id=? AND student_id=?',(course,student)).fetchone())


def require_active(c, course, student, context=None):
    row=c.execute("SELECT revision FROM course_memberships WHERE course_id=? AND student_id=? AND status='active'",(course,student)).fetchone()
    if not row:raise HTTPException(403,'当前已不是课程成员，请重新申请加入',headers={'X-Learning-Error':'MEMBERSHIP_ENDED'})
    if context is not None and context.get('membershipRevision',1)!=row['revision']:
        raise HTTPException(409,'成员关系已更新，请重新打开视频建立新的学习会话',headers={'X-Learning-Error':'MEMBERSHIP_CHANGED'})
    return row['revision']
