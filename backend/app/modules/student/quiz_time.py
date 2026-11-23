"""Server-timed activity intervals, never wall time between opening and submitting."""
import time

from fastapi import HTTPException
from pydantic import BaseModel, ConfigDict, Field

from .quizzes import StudentQuizService
from .portrait_rules import duration_union


class ActivityInput(BaseModel):
    model_config = ConfigDict(extra='forbid')
    sessionId: str = Field(min_length=1, max_length=128)
    sequence: int = Field(ge=1, strict=True)
    active: bool = Field(strict=True)


def intervals(c, student=None, course=None):
    return [dict(r) for r in c.execute('''SELECT i.start_ms,i.end_ms,
        'quiz:' || i.session_id || ':' || i.sequence AS event_id,
        a.student_id,a.attempt_id,a.quiz_id,a.started_at AS opened_at,
        json_extract(a.paper_snapshot_json,'$.courseId') AS course_id,
        json_extract(a.paper_snapshot_json,'$.sectionId') AS section_id
        FROM quiz_learning_intervals i JOIN quiz_activity_sessions s USING(session_id)
        JOIN quiz_attempts a USING(attempt_id)
        WHERE (? IS NULL OR a.student_id=?)
        AND (? IS NULL OR json_extract(a.paper_snapshot_json,'$.courseId')=?)''',
        (student, student, course, course))]


def record(db, student, attempt, data, now=None):
    stamp = int(time.time()*1000) if now is None else now
    service = StudentQuizService(db)
    with db.transaction() as c:
        row = service.owned(c, student, attempt)
        service.writable(c, student, row)
        if row['status'] != 'in_progress':
            raise HTTPException(409, '测验已提交，停止记录作答时长')
        prior = c.execute('SELECT * FROM quiz_activity_sessions WHERE session_id=?', (data.sessionId,)).fetchone()
        if prior and prior['attempt_id'] != attempt:
            raise HTTPException(409, '活动会话已用于其他作答')
        credited = 0
        if prior and data.sequence <= prior['sequence']:
            return dict(recordedMs=0, duplicate=True)
        if prior:
            elapsed = stamp - prior['last_seen_ms']
            # Both ends must be active; missing/out-of-order heartbeats never fill gaps.
            if data.sequence == prior['sequence']+1 and prior['active'] and data.active and 0 < elapsed <= 30000:
                c.execute('INSERT INTO quiz_learning_intervals VALUES (?,?,?,?)',
                          (data.sessionId, data.sequence, prior['last_seen_ms'], stamp))
                credited = elapsed
            c.execute('UPDATE quiz_activity_sessions SET sequence=?,last_seen_ms=?,active=? WHERE session_id=?',
                      (data.sequence, max(stamp, prior['last_seen_ms']), int(data.active), data.sessionId))
        else:
            c.execute('INSERT INTO quiz_activity_sessions VALUES (?,?,?,?,?)',
                      (data.sessionId, attempt, data.sequence, stamp, int(data.active)))
        return dict(recordedMs=credited, duplicate=False)


def evidence(rows, now):
    grouped = {}
    for row in rows:
        grouped.setdefault(row['attempt_id'], []).append(row)
    return [dict(attemptId=attempt, quizId=items[0]['quiz_id'], courseId=items[0]['course_id'],
                 intervalCount=len(items), effectiveMs=duration_union(
                     [(i['start_ms'], i['end_ms']) for i in items], 0, now),
                 lastObservedMs=max(i['end_ms'] for i in items))
            for attempt, items in sorted(grouped.items(), key=lambda pair: max(i['end_ms'] for i in pair[1]), reverse=True)]
