"""Student goals and shared goal references for teacher/student requirements."""
import json
from datetime import date, timedelta
from math import ceil
from fastapi import HTTPException
from pydantic import BaseModel, ConfigDict, Field
from ...core.database import utc_now


class StageGoalInput(BaseModel):
    model_config = ConfigDict(extra='forbid')
    courseId: str = Field(min_length=1, max_length=128)
    chapterIds: list[str] = Field(min_length=1, max_length=500)
    dueDate: date
    revision: int = Field(ge=1, strict=True)
    selected: bool = True


def save(connection, student, goal_id, data, now):
    if goal_id.startswith('teacher:'):
        raise HTTPException(403, '教师阶段目标只能由教师修改')
    old = connection.execute('SELECT * FROM student_stage_goals WHERE student_id=? AND goal_id=?',
                             (student, goal_id)).fetchone()
    if old and old['source'] != 'student':
        raise HTTPException(403, '教师布置的阶段目标只能由来源方修改')
    chapters = sorted(set(data.chapterIds))
    status = 'active' if data.selected else 'cancelled'
    if old and data.courseId != old['course_id']:
        raise HTTPException(422, '已有目标不能更换课程，请新建目标')
    payload = ((old['course_id'], old['chapter_ids_json'], old['due_date'], status) if old and not data.selected
               else (data.courseId, json.dumps(chapters), data.dueDate.isoformat(), status))
    if old and old['revision'] == data.revision and (
            old['course_id'], old['chapter_ids_json'], old['due_date'], old['status']) == payload:
        return
    if data.revision != (old['revision'] + 1 if old else 1):
        raise HTTPException(409, '阶段目标版本已变化，请刷新后重试')
    if not data.selected:
        if not old:
            raise HTTPException(404, '阶段目标不存在')
        connection.execute("UPDATE student_stage_goals SET status='cancelled',revision=?,updated_at=? WHERE student_id=? AND goal_id=?",
                           (data.revision, utc_now(), student, goal_id))
        record_history(connection, student, goal_id)
        return
    course = connection.execute("""SELECT co.name FROM courses co JOIN course_memberships m USING(course_id)
        WHERE m.student_id=? AND co.course_id=? AND m.status='active' AND co.status='published'""",
        (student, data.courseId)).fetchone()
    if not course:
        raise HTTPException(404, '请选择已加入、已发布的课程')
    valid = {row[0] for row in connection.execute('SELECT chapter_id FROM chapters WHERE course_id=?', (data.courseId,))}
    if not set(chapters) <= valid:
        raise HTTPException(422, '选择的章节不属于该课程')
    if data.dueDate < now.date():
        raise HTTPException(422, '截止日期须为今天或之后')
    if data.dueDate > now.date() + timedelta(days=365):
        raise HTTPException(422, '阶段目标目前支持未来365天内的截止日期')
    for row in connection.execute("""SELECT chapter_ids_json FROM student_stage_goals
        WHERE student_id=? AND course_id=? AND status='active' AND goal_id<>?""", (student, data.courseId, goal_id)):
        if set(chapters) & set(json.loads(row[0])):
            raise HTTPException(409, '这些章节已属于另一个阶段目标，请修改已有目标或选择其他章节')
    connection.execute('''INSERT INTO student_stage_goals
        (student_id,goal_id,course_id,course_title,chapter_ids_json,due_date,status,revision,updated_at)
        VALUES (?,?,?,?,?,?,?,?,?) ON CONFLICT(student_id,goal_id) DO UPDATE SET
        course_id=excluded.course_id,course_title=excluded.course_title,chapter_ids_json=excluded.chapter_ids_json,
        due_date=excluded.due_date,status=excluded.status,revision=excluded.revision,updated_at=excluded.updated_at''',
        (student, goal_id, data.courseId, course[0], payload[1], payload[2], status, data.revision, utc_now()))
    record_history(connection, student, goal_id)
    week = (now.date() - timedelta(days=now.weekday())).isoformat()
    connection.execute('DELETE FROM student_weekly_goals WHERE student_id=? AND week_key=? AND course_id=?',
                       (student, week, data.courseId))


def read(connection, student):
    rows = connection.execute("SELECT * FROM student_stage_goals WHERE student_id=? AND status='active' ORDER BY due_date,goal_id", (student,))
    return [dict(goalId=row['goal_id'], courseId=row['course_id'], courseTitle=row['course_title'],
                 chapterIds=json.loads(row['chapter_ids_json']), dueDate=row['due_date'],
                 source=row['source'], revision=row['revision'], history=history(connection, student, row['goal_id'])) for row in rows]


def contains(goal, item):
    return item['courseId'] == goal['courseId'] and (
        goal.get('chapterIds') is None or item.get('chapterId') in goal['chapterIds'])


def references(goals, item):
    return [dict(goalId=g.get('goalId'), source=g['source'], dueDate=g['dueDate'],
                 title=g.get('title') or g['courseTitle'], courseId=g['courseId'])
            for g in goals['items'] if g['available'] and contains(g, item)]


def attach(item, refs):
    if refs:
        first = min(refs, key=lambda r: (r['dueDate'], r['source'], r['goalId'] or ''))
        item.update(weeklyGoal=True, goalRefs=refs, goalId=first['goalId'], goalDueDate=first['dueDate'])


def annotate(goals, candidates):
    for item in candidates:
        if item.get('chapterId') and (item.get('quizId') or (item.get('videoId') and not item['courseCompleted'])):
            attach(item, references(goals, item))


def progress(goals, schedule, now):
    for goal in goals['items']:
        matches = [item for day in schedule['days'] for item in day['items'] if contains(goal, item)
                   and item.get('weeklyGoal') and not item.get('checked')]
        late = sum(item['plannedMinutes'] for item in matches if item['scheduleDay'] > goal['dueDate'])
        remaining = [item for item in schedule['unscheduled'] if item.get('weeklyGoal') and any(r['goalId']==goal.get('goalId') and r['source']==goal['source'] for r in item.get('goalRefs', []))
                     and item.get('courseId') == goal['courseId']]
        deficit = late + sum(item['remainingMinutes'] for item in remaining)
        total = sum(item['plannedMinutes'] for item in matches) + sum(item['remainingMinutes'] for item in remaining)
        days = max(0, (date.fromisoformat(goal['dueDate']) - now.date()).days + 1)
        finished = goal['videoCount'] + goal['quizCount'] > 0 and goal['videoCount']==goal['completedVideos'] and goal['quizCount']==goal['completedQuizzes']
        blocked = not goal['available'] or bool(goal['unavailableItems']) or not goal['videoCount'] + goal['quizCount']
        state = ('blocked' if blocked else 'completed' if finished else
                 'overdue' if goal['dueDate'] < now.date().isoformat() else 'at_risk' if deficit > .01 else 'on_track')
        goal.update(status=state, remainingMinutes=ceil(total), shortfallMinutes=ceil(deficit),
                    requiredDailyMinutes=ceil(total/days) if days else None,
                    estimatedFinishDate=max((item['scheduleDay'] for item in matches), default=None)
                        if not remaining and not blocked else None)


def record_history(c, student, goal):
    row = c.execute('SELECT * FROM student_stage_goals WHERE student_id=? AND goal_id=?', (student, goal)).fetchone()
    snapshot = dict(courseId=row['course_id'], chapterIds=json.loads(row['chapter_ids_json']),
                    dueDate=row['due_date'], status=row['status'], revision=row['revision'], baseline=False)
    c.execute('INSERT INTO student_stage_goal_history VALUES (?,?,?,?,?)',
              (student, goal, row['revision'], json.dumps(snapshot, ensure_ascii=False), row['updated_at']))


def history(c, student, goal):
    return [dict(**json.loads(r['snapshot_json']), changedAt=r['changed_at']) for r in c.execute(
        'SELECT * FROM student_stage_goal_history WHERE student_id=? AND goal_id=? ORDER BY revision DESC LIMIT 20',
        (student, goal))]
