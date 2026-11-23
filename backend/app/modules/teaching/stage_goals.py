"""Course-owned stage requirements, projected to current members without copying goals."""
from datetime import date, datetime, timedelta
from typing import Literal
from fastapi import HTTPException
from pydantic import BaseModel, ConfigDict, Field, field_validator
from ...core.database import utc_now
from ..student.portrait_rules import TZ
from .tasks import owner


class CourseGoalInput(BaseModel):
    model_config = ConfigDict(extra='forbid')
    title: str = Field(min_length=1, max_length=150)
    chapterIds: list[str] = Field(min_length=1, max_length=500)
    dueDate: date
    revision: int = Field(ge=1, strict=True)
    status: Literal['active', 'cancelled'] = 'active'

    @field_validator('title')
    @classmethod
    def title_not_blank(cls, value):
        if not value.strip():
            raise ValueError('目标名称不能为空')
        return value.strip()


def present(c, row):
    return dict(goalId=row['goal_id'], courseId=row['course_id'], title=row['title'],
        dueDate=row['due_date'], status=row['status'], revision=row['revision'],
        completionRule=row['completion_rule'], updatedAt=row['updated_at'],
        chapterIds=[r[0] for r in c.execute('SELECT chapter_id FROM course_stage_goal_chapters WHERE goal_id=? ORDER BY chapter_id', (row['goal_id'],))])


class CourseGoalService:
    def __init__(self, db, now=None):
        self.db = db
        self.now = now or (lambda: datetime.now(TZ))

    def list(self, course, teacher):
        with self.db.connection() as c:
            c.execute('BEGIN')
            owner(c, course, teacher)
            return dict(items=[present(c, r) for r in c.execute(
                'SELECT * FROM course_stage_goals WHERE course_id=? ORDER BY due_date,goal_id', (course,))])

    def save(self, course, teacher, goal, data):
        if not goal.strip() or len(goal)>128:
            raise HTTPException(422, '阶段目标编号无效')
        chapters = sorted(set(data.chapterIds))
        with self.db.transaction() as c:
            owner(c, course, teacher)
            old = c.execute('SELECT * FROM course_stage_goals WHERE goal_id=?', (goal,)).fetchone()
            if old and old['course_id'] != course:
                raise HTTPException(409, '目标编号已使用')
            if old:
                existing = present(c, old)
                same = (existing['title'], existing['chapterIds'], existing['dueDate'], existing['status']) == (
                    data.title, chapters, data.dueDate.isoformat(), data.status)
                if old['revision'] == data.revision and same:
                    return existing
            if data.revision != (old['revision']+1 if old else 1):
                raise HTTPException(409, '目标版本已变化，请刷新后重试')
            if data.status=='cancelled' and not old:
                raise HTTPException(404, '阶段目标不存在')
            if data.status=='active':
                valid = {r[0] for r in c.execute('SELECT chapter_id FROM chapters WHERE course_id=?', (course,))}
                if not set(chapters) <= valid:
                    raise HTTPException(422, '目标章节必须属于当前课程')
                if not self.now().date() <= data.dueDate <= self.now().date()+timedelta(days=365):
                    raise HTTPException(422, '截止日期须在今天起365天内')
            c.execute('''INSERT INTO course_stage_goals(goal_id,course_id,title,due_date,status,revision,created_by,updated_at)
                VALUES (?,?,?,?,?,?,?,?) ON CONFLICT(goal_id) DO UPDATE SET title=excluded.title,
                due_date=excluded.due_date,status=excluded.status,revision=excluded.revision,updated_at=excluded.updated_at''',
                (goal, course, data.title, data.dueDate.isoformat(), data.status, data.revision, teacher, utc_now()))
            c.execute('DELETE FROM course_stage_goal_chapters WHERE goal_id=?', (goal,))
            c.executemany('INSERT INTO course_stage_goal_chapters VALUES (?,?)', [(goal, chapter) for chapter in chapters])
            return present(c, c.execute('SELECT * FROM course_stage_goals WHERE goal_id=?', (goal,)).fetchone())


def for_student(c, student):
    rows = c.execute('''SELECT g.*,co.name FROM course_stage_goals g JOIN courses co USING(course_id)
        JOIN course_memberships m USING(course_id) WHERE m.student_id=? AND m.status='active'
        AND co.status='published' AND g.status='active' ORDER BY g.due_date,g.goal_id''', (student,)).fetchall()
    return [{**present(c, row), 'goalId':'teacher:'+row['goal_id'], 'sourceRef':row['goal_id'],
             'source':'teacher', 'courseTitle':row['name']} for row in rows]
