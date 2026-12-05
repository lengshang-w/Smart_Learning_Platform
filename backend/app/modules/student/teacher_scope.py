"""A teacher may read a student profile while an owned course has active membership."""
from fastapi import HTTPException

# EXISTS keeps a student unique across multiple courses and filters before pagination.
VISIBLE_STUDENT = """u.role='student' AND EXISTS (
    SELECT 1 FROM course_memberships m JOIN courses co USING(course_id)
    WHERE m.student_id=u.user_id AND m.status='active' AND co.teacher_id=?)"""


def require_student(db, teacher, student):
    with db.connection() as c:
        allowed = c.execute(f'SELECT u.name FROM users u WHERE u.user_id=? AND {VISIBLE_STUDENT}',
                            (student, teacher)).fetchone()
    if not allowed:
        raise HTTPException(404, '学生不存在或已不在您有权查看的课程成员中')
    return allowed[0]
