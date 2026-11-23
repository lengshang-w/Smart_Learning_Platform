"""Stage goal catalog and completion counts, with legacy weekly-goal compatibility."""
from datetime import date, timedelta
import hashlib
import json

from fastapi import HTTPException
from .stage_goals import read as read_stages, contains, attach, references
from .quiz_unlock import active_attempt
from ..teaching.stage_goals import for_student


def weekly_goals(connection, student, week, videos, update=None):
    courses = {row['courseId']: dict(row) for row in connection.execute(
        '''SELECT co.course_id AS courseId, co.name AS courseTitle
           FROM course_memberships m JOIN courses co USING(course_id)
           WHERE m.student_id=? AND m.status='active' AND co.status='published'
           ORDER BY co.name, co.course_id''', (student,),
    )}
    if update is not None:
        if update.selected:
            course = courses.get(update.courseId)
            if course is None:
                raise HTTPException(404, '请从当前已加入、已发布的课程选择目标')
            connection.execute(
                '''INSERT INTO student_weekly_goals VALUES (?,?,?,?)
                   ON CONFLICT(student_id, week_key, course_id) DO NOTHING''',
                (student, week, update.courseId, course['courseTitle']),
            )
        else:
            connection.execute(
                'DELETE FROM student_weekly_goals WHERE student_id=? AND week_key=? AND course_id=?',
                (student, week, update.courseId),
            )
    selected = [dict(row) for row in connection.execute(
        '''SELECT course_id AS courseId, course_title AS courseTitle FROM student_weekly_goals
           WHERE student_id=? AND week_key=? ORDER BY course_title, course_id''', (student, week),
    )]
    week_end = date.fromisoformat(week) + timedelta(days=6)
    for goal in selected:
        goal.update(dueDate=week_end.isoformat(), source='student', chapterIds=None)
    stages = read_stages(connection, student)
    selected = [goal for goal in selected if goal['courseId'] not in {s['courseId'] for s in stages}] + stages
    selected += for_student(connection, student)
    for course in courses.values():
        course['chapters'] = [dict(row) for row in connection.execute(
            'SELECT chapter_id AS chapterId,title FROM chapters WHERE course_id=? ORDER BY sort_order,chapter_id',
            (course['courseId'],))]
    active_ids = {goal['courseId'] for goal in selected} & courses.keys()
    quizzes = []
    if courses:
        # Empty quizzes remain visible as missing assessment evidence, but do not block the course queue.
        quizzes = [dict(row) for row in connection.execute(
            '''SELECT q.quiz_id AS quizId, q.title, s.section_id AS sectionId, s.title AS sectionTitle,
                      s.chapter_id AS chapterId, ch.sort_order AS chapterOrder, s.sort_order AS sectionOrder,
                      s.course_id AS courseId, co.name AS courseTitle,
                      (SELECT count(*) FROM quiz_items i WHERE i.quiz_id=q.quiz_id) AS questionCount,
                      EXISTS(SELECT 1 FROM quiz_attempts a WHERE a.quiz_id=q.quiz_id
                             AND a.student_id=? AND a.status='submitted' AND a.validity='valid') AS completed
               FROM quizzes q JOIN sections s USING(section_id) JOIN courses co USING(course_id)
               JOIN chapters ch ON ch.chapter_id=s.chapter_id
               JOIN course_memberships m ON m.course_id=co.course_id
               WHERE m.student_id=? AND m.status='active' AND co.status='published'
               ORDER BY s.course_id, ch.sort_order, s.sort_order, q.quiz_id''', (student, student),
        )]
    for quiz in quizzes:
        opened = active_attempt(connection, student, quiz['quizId'])
        quiz['resumable'] = opened is not None
        if opened:
            paper = json.loads(opened['paper_snapshot_json'])
            quiz.update(questionCount=len(paper['items']), attemptId=opened['attempt_id'], completed=False)
            quiz['durationBasis'] = 'frozen_attempt'
        else:
            quiz['durationBasis'] = 'current_quiz'
    for goal in selected:
        cid = goal['courseId']
        goal.update(available=cid in active_ids)
        if cid in active_ids:
            goal.update(courses[cid])
        video_items = [item for item in videos.values() if contains(goal, item)]
        quiz_items = [item for item in quizzes if contains(goal, item)]
        existing_chapters = {row[0] for row in connection.execute('SELECT chapter_id FROM chapters WHERE course_id=?', (cid,))}
        scope = sorted([('video', v['sectionId'], v['videoId'], v['durationMs']) for v in video_items] +
                       [('quiz', q['sectionId'], q['quizId'], q['questionCount']) for q in quiz_items])
        goal['scopeRevision'] = hashlib.sha256(json.dumps(scope).encode()).hexdigest()
        goal.update(
            videoCount=len(video_items), completedVideos=sum(item['completed'] for item in video_items),
            quizCount=len(quiz_items), completedQuizzes=sum(bool(item['completed']) for item in quiz_items),
            unavailableItems=[
                {'title': item['title'], 'reason': '视频暂不可播放或前置条件尚未满足'}
                for item in video_items if not item['available'] and not item['completed']
            ] + [
                {'title': item['title'], 'reason': '教师尚未配置题目'}
                for item in quiz_items if not item['questionCount'] and not item['completed']
            ] + ([{'title': '目标章节', 'reason': '部分章节已删除，请重新选择范围'}]
                 if goal.get('chapterIds') and not set(goal['chapterIds']) <= existing_chapters else []),
        )
    week_end = date.fromisoformat(week) + timedelta(days=6)
    goals = {'weekKey': week, 'weekEnd': week_end.isoformat(), 'items': selected}
    goals['planEnd'] = max([week_end.isoformat()] + [goal['dueDate'] for goal in selected])
    return goals, list(courses.values()), quizzes


def course_work(goals, videos, quizzes):
    """Expand once per section/video or quiz, retaining every associated goal."""
    queues = {}
    for item in list(videos.values()) + quizzes:
        if item['completed'] or (item.get('quizId') and not item['questionCount']):
            continue
        refs = references(goals, item)
        targeted = any(g.get('goalId') and g['courseId']==item['courseId'] and g.get('available') for g in goals['items'])
        if targeted and not refs and not item.get('resumable'):
            continue
        work = dict(item)
        if refs:
            attach(work, refs)
        work['courseSequence'] = True
        queues.setdefault(item['courseId'], []).append(work)
    for pending in queues.values():
        pending.sort(key=lambda item: (not item.get('resumable', False), item['chapterOrder'], item['chapterId'], item['sectionOrder'], item['sectionId'], -1 if item.get('resumable') else bool(item.get('quizId'))))
    return queues
