"""Student-side read adapter for teacher-owned course task data."""
from datetime import datetime,timedelta,timezone


def student_tasks(c,student,now):
    tables={r[0] for r in c.execute("SELECT name FROM sqlite_master WHERE type='table'")}
    if not {'course_tasks','student_task_receipts'}<=tables:
        return []  # Upstream not installed: no invented dates or tasks.
    rows=c.execute('''SELECT t.*,co.name,coalesce(r.completed,0) AS completed
        FROM course_tasks t JOIN courses co USING(course_id) JOIN course_memberships m USING(course_id)
        LEFT JOIN student_task_receipts r ON r.task_id=t.task_id AND r.student_id=m.student_id
        WHERE m.student_id=? AND m.status='active' AND co.status='published' AND t.status='active' ''',(student,)).fetchall()
    result=[]
    for r in rows:
        try:
            due=datetime.fromisoformat(r['due_at'].replace('Z','+00:00'))
            if due.tzinfo is None: raise ValueError('Timezone required')
            due=due.astimezone(timezone.utc)
        except (ValueError,TypeError,AttributeError):
            due=None
        urgency=('overdue' if due<=now else 'soon' if due<=now+timedelta(hours=48) else 'upcoming') if due else 'unknown'
        result.append(dict(taskId=r['task_id'],courseId=r['course_id'],courseTitle=r['name'],title=r['title'],
            instructions=r['instructions'],dueAt=due.isoformat(timespec='milliseconds').replace('+00:00','Z') if due else None,
            estimatedMinutes=r['estimated_minutes'],status=r['status'],revision=r['revision'],
            completed=bool(r['completed']),urgency=urgency))
    return sorted(result,key=lambda t:(t['completed'],{'overdue':0,'soon':1,'upcoming':2,'unknown':3}[t['urgency']],t['dueAt'] or '',t['taskId']))
