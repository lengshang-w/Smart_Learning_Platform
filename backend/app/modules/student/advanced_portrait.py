"""PPT course-project parameters; confirmed evidence and explicit missing data."""
import json
from collections import defaultdict

from fastapi import HTTPException

from ..resources.formal_points import formal_points
from ..resources.uploads import UploadError

WEIGHTS = {'question': .25, 'plan': .25, 'evidence': .30, 'reflection': .20}


def axis(value, reason, refs, start, end):
    return dict(value=value, ready=value is not None, status='ready' if value is not None else 'insufficient',
                reason=reason, windowDays=90, windowStart=start, windowEnd=end, evidenceRefs=refs,
                evidenceCount=len(refs), source='code', unit='score', parametersStatus='course_project')


def calculate(service, student, start, end):
    with service.db.connection() as c:
        c.execute('BEGIN')
        videos = list(c.execute("""SELECT DISTINCT co.course_id, sv.video_id FROM course_memberships m
            JOIN courses co USING(course_id) JOIN chapters ch USING(course_id)
            JOIN sections s ON s.chapter_id=ch.chapter_id JOIN section_videos sv USING(section_id)
            WHERE m.student_id=? AND m.status='active' AND co.status='published'""", (student,)))
        attempts = [dict(row) for row in c.execute("""SELECT * FROM quiz_attempts
            WHERE student_id=? AND status='submitted' AND validity='valid'
            ORDER BY submitted_at, submission_order""", (student,))]
        inquiry = [dict(row) for row in c.execute("""SELECT * FROM student_inquiry_submissions
            WHERE student_id=? ORDER BY submitted_at, task_id, revision""", (student,))]
    scope, missing = {}, []
    for course, video in videos:
        try:
            points = formal_points(service.formal_video(video))
        except HTTPException as exc:
            if exc.status_code not in (404, 409, 503):
                raise
            points = []
        except UploadError as exc:
            if exc.status not in (404, 409, 503):
                raise
            points = []
        if not points:
            missing.append(dict(courseId=course, videoId=video))
        for point in points:
            scope[(course, point['id'])] = point['name']
    # Latest valid result per independent question; retries update, never multiply evidence.
    distinct = {}
    for attempt in attempts:
        if not start < attempt['submitted_at'] <= end:
            continue
        paper = json.loads(attempt['paper_snapshot_json'])
        answers = {answer['question_id']: answer for answer in json.loads(attempt['answers_json'])}
        for question in paper['items']:
            point_ids = dict.fromkeys(point['pointId'] for point in question['knowledgePoints'])
            if not point_ids:
                continue
            # The whole-question score is evidence for each linked point.
            evidence = dict(attemptId=attempt['attempt_id'], quizId=attempt['quiz_id'],
                questionId=question['questionId'], title=question['stem'], submittedAt=attempt['submitted_at'],
                score=answers[question['questionId']]['score'], maxScore=question['maxScore'],
                knowledgePointCount=len(point_ids))
            for point_id in point_ids:
                key = (paper['courseId'], point_id, question['questionId'])
                distinct[key] = evidence
    grouped = defaultdict(list)
    for (course, point, _), evidence in distinct.items():
        if start < evidence['submittedAt'] <= end:
            grouped[(course, point)].append(evidence)
    details = []
    for key, name in sorted(scope.items()):
        evidence = sorted(grouped[key], key=lambda e: e['submittedAt'], reverse=True)[:3]
        ready = len(evidence) == 3 and len({e['attemptId'] for e in evidence}) >= 2
        details.append(dict(courseId=key[0], pointId=key[1], name=name, ready=ready,
            mastery=sum(e['score']/e['maxScore'] for e in evidence)/3 if ready else None,
            evidence=evidence, evidenceCount=len(evidence),
            reason='最近3道不同题目的最新有效结果，来自至少2次评估' if ready else '需3条独立题目证据且来自至少2次评估'))
    valid = [point for point in details if point['ready']]
    coverage = len(valid)/len(scope) if scope else None
    ready = not missing and len(valid) >= 3 and coverage >= .6
    value = round(100*sum(point['mastery'] for point in valid)/len(valid), 2) if ready else None
    refs = list(dict.fromkeys(e['attemptId'] for point in details for e in point['evidence']))
    knowledge = dict(points=details, coverage=coverage, scopeCount=len(scope), readyPointCount=len(valid),
        missingScope=missing, scopeLabel='当前已加入、已发布课程中全部绑定视频的正式知识点（按课程区分）',
        axis=axis(value, '满足独立证据与覆盖门槛' if ready else
            '正式应学知识点范围不完整' if missing or not scope else '需至少3个有效知识点，且覆盖应学范围的60%', refs, start, end))
    latest = {}
    for row in inquiry:
        if row['submitted_at'] <= end:
            latest[(row['course_id'], row['task_id'])] = row
    selected = sorted((r for r in latest.values() if start < r['submitted_at'] <= end),
                      key=lambda r: (r['submitted_at'], r['course_id'], r['task_id']), reverse=True)[:3]
    tasks = []
    for row in selected:
        scores = json.loads(row['scores_json'])
        tasks.append(dict(courseId=row['course_id'], taskId=row['task_id'], title=row['title'],
            revision=row['revision'], submittedAt=row['submitted_at'], source='student_rules',
            responses=json.loads(row['responses_json']), scores=scores,
            value=round(sum(scores[key]*weight for key, weight in WEIGHTS.items())/4*100, 2)))
    inquiry_value = round(sum(task['value'] for task in tasks)/len(tasks), 2) if len(tasks) >= 2 else None
    inquiry_summary = dict(tasks=tasks, weights=WEIGHTS, axis=axis(inquiry_value,
        '最近3个不同任务的过程证据完整度评分等权平均' if len(tasks) >= 2 else '近90天需至少2个不同探究任务的提交',
        [f"{task['courseId']}/{task['taskId']}/{task['revision']}" for task in tasks], start, end))
    return knowledge, inquiry_summary
