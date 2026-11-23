"""Read saved learning evidence; playhead movement and checkboxes never add time."""
from datetime import datetime, timedelta

from .portrait_rules import TZ
from .service import union_duration
from .quiz_time import intervals as quiz_intervals


class PathExecution:
    def __init__(self, connection, student, day):
        self.day = day
        midnight = datetime.fromisoformat(day).replace(tzinfo=TZ)
        start, end = (int(t.timestamp() * 1000) for t in (midnight, midnight + timedelta(days=1)))
        rows = connection.execute('''SELECT i.start_ms,i.end_ms,s.course_id,s.section_id,s.video_id
            FROM learning_intervals i JOIN learning_events e USING(event_id)
            JOIN learning_sessions s USING(session_id)
            WHERE s.student_id=? AND i.end_ms>? AND i.start_ms<?''', (student, start, end)).fetchall()
        grouped = {}
        for r in rows:
            grouped.setdefault((r['course_id'], r['section_id'], r['video_id']), []).append((r['start_ms'], r['end_ms']))
        self.durations = {key: union_duration(ranges, start, end) for key, ranges in grouped.items()}
        quiz_rows = quiz_intervals(connection, student)
        self.quiz_durations = {qid: union_duration([(r['start_ms'], r['end_ms']) for r in quiz_rows if r['quiz_id']==qid], start, end)
                               for qid in {r['quiz_id'] for r in quiz_rows}}
        self.total = union_duration([(r['start_ms'], r['end_ms']) for r in list(rows)+quiz_rows], start, end)
        # The existing player shares a saved position across usages of the same video.
        # Time credit, unlike the position, remains scoped to course + section + video.
        self.positions = dict(connection.execute('SELECT video_id,position_ms FROM video_progress WHERE student_id=?', (student,)))

    def spent(self, item):
        if item.get('quizId'):
            return self.quiz_durations.get(item['quizId'], 0)
        return self.durations.get((item.get('courseId'), item.get('sectionId'), item.get('videoId')), 0)

    def schedule(self, item, minutes, previous=None):
        video = item.get('videoId')
        duration = item.get('durationMs', 0)
        same = (previous and previous.get('scheduleDay') == self.day
                and previous.get('memberRevision') == item.get('memberRevision')
                and previous.get('durationMs') == duration)
        start = previous['plannedStartMs'] if same and video else min(self.positions.get(video, 0), duration)
        # A completed playhead is not mastery. A review can still be done from the start.
        if video and start >= duration:
            start = 0
        target = (previous['plannedEndMs'] + round((minutes-previous['plannedMinutes'])*60000)
                  if same and video else start + max(0, round(minutes*60000)-self.spent(item)))
        return dict(scheduleDay=self.day, plannedMinutes=minutes,
                    plannedStartMs=start if video else None,
                    plannedEndMs=max(start, min(duration, target)) if video else None)

    def present(self, plan):
        tasks = []
        for task in plan['tasks']:
            item = dict(task)
            tracked = bool(item.get('videoId') or item.get('quizId'))
            today = item.get('scheduleDay') == self.day
            actual = self.spent(item) if tracked else 0
            target = round(item['plannedMinutes'] * 60000)
            reached = tracked and today and actual >= target
            item['execution'] = dict(trackingAvailable=tracked, dayKey=self.day,
                effectiveMs=actual if tracked else None,
                remainingMs=max(0, target-actual) if tracked and today else None,
                budgetReached=reached,
                positionMs=min(self.positions.get(item.get('videoId'), 0), item.get('durationMs', 0)) if tracked else None,
                state='checked' if item['checked'] else 'awaiting-confirmation' if reached else 'in-progress' if actual else 'pending')
            tasks.append(item)
        today_tasks = [t for t in tasks if t.get('scheduleDay') == self.day or t.get('checkedDay') == self.day]
        return {**plan, 'tasks': tasks, 'today': dict(
            effectiveMs=self.total, remainingMs=max(0, plan['budgetMinutes']*60000-self.total),
            scheduledMinutes=round(sum(t['plannedMinutes'] for t in today_tasks), 2),
            pendingCount=sum(not t['checked'] for t in today_tasks),
            checkedCount=sum(t['checked'] for t in today_tasks))}
