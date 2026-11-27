"""Explainable recommendations; no completion mark is treated as mastery."""
from copy import deepcopy
import hashlib
import json
from datetime import datetime, timedelta
from fastapi import HTTPException
from .portrait_rules import TZ
from ..resources.formal_points import formal_points
from ..resources.uploads import UploadError
from .assessments import AssessmentGateway
from .path_execution import PathExecution
from .habit_budget import daily_budget
from .deadlines import student_tasks
from .weekly_goals import course_work, weekly_goals
from .course_sequence import describe_sequence
from .stage_goals import annotate, save as save_stage, progress as stage_progress
from .week_schedule import deadline_at, forecast_week, rank
from ...core.database import utc_now


def encode(value):
    return json.dumps(value, ensure_ascii=False, sort_keys=True, separators=(',', ':'))


def digest(value):
    return hashlib.sha256(encode(value).encode()).hexdigest()


class KnowledgePathGateway:
    """Server-side adapter. IDs must belong to C's formal knowledge-point namespace.

    assessments: {pointId: "passed"|"failed"}, latest finalized assessment only.
    Legacy successors is ignored: this release follows the course directory order.
    None means source unavailable, not an empty set of failures or prerequisites.
    """
    def read(self, student):
        return dict(assessments=None, successors=None, revision=None)


class PathwayService:
    def __init__(self, db, learning, gateway=None, now=None):
        self.db, self.learning = db, learning
        self.gateway = gateway or AssessmentGateway(db)
        self.now = now or (lambda: datetime.now(TZ))

    def refresh_due(self):
        day=self.now().astimezone(TZ).date().isoformat()
        with self.db.connection() as c:
            students=[r[0] for r in c.execute('SELECT student_id FROM student_learning_paths WHERE day_key<>?',(day,))]
        for student in students:
            self.current(student)

    def inputs(self, c, student, today, now, week, goal_update=None):
        budget = daily_budget(c,student,today)
        rows = c.execute("""SELECT co.course_id,co.name,s.section_id,s.title AS section_title,s.chapter_id,v.video_id,v.title,
            ch.sort_order AS chapter_order,s.sort_order AS section_order,v.duration_ms,sv.is_required,m.revision AS member_revision,r.review_status
            FROM course_memberships m JOIN courses co USING(course_id)
            JOIN chapters ch USING(course_id) JOIN sections s ON s.chapter_id=ch.chapter_id
            JOIN section_videos sv USING(section_id) JOIN videos v USING(video_id)
            LEFT JOIN video_understandings r USING(video_id)
            WHERE m.student_id=? AND m.status='active' AND co.status='published'
            ORDER BY co.course_id,ch.sort_order,ch.chapter_id,s.sort_order,s.section_id,sv.sort_order,v.video_id""",(student,)).fetchall()
        completed = {(r[0],r[1]) for r in c.execute(
            'SELECT video_id,scope_key FROM learning_completions WHERE student_id=?',(student,))}

        def is_completed(course_id, section_id, video_id):
            return (video_id, encode([course_id, section_id])) in completed

        scheduled = [json.loads(r[0]) for r in c.execute(
            'SELECT content_json FROM student_path_tasks WHERE student_id=?', (student,))]
        today_scopes = {(t.get('courseId'), t.get('sectionId'), t.get('videoId'))
                        for t in scheduled if t.get('scheduleDay') == today}
        knowledge = self.gateway.read(student)
        assessments = knowledge.get('assessments')
        assessments = assessments if isinstance(assessments, dict) else None
        candidates, courses, unavailable = [], {}, 0
        goal_catalog = {}
        cache = {}
        for row in rows:
            r = dict(row)
            done = is_completed(r['course_id'], r['section_id'], r['video_id'])
            catalog_item = dict(courseId=r['course_id'], courseTitle=r['name'], title=r['title'],
                chapterId=r['chapter_id'], chapterOrder=r['chapter_order'], sectionOrder=r['section_order'], durationMs=r['duration_ms'],
                sectionId=r['section_id'], videoId=r['video_id'], completed=done, available=False)
            goal_catalog[(r['section_id'], r['video_id'])] = catalog_item
            if r['review_status'] != 'published':
                continue
            course_scores=knowledge.get('courseAssessments',{}).get(r['course_id'],assessments or {})
            failed={k for k,v in course_scores.items() if v=='failed'}
            courses.setdefault(r['course_id'],dict(courseId=r['course_id'],title=r['name'],reason='已加入且已发布的课程'))
            if r['video_id'] not in cache:
                try: cache[r['video_id']] = self.learning.formal_video(r['video_id'])
                except (HTTPException, UploadError) as exc:
                    status = exc.status_code if isinstance(exc, HTTPException) else exc.status
                    if status not in (404,409,503): raise
                    cache[r['video_id']] = None
            formal = cache[r['video_id']]
            if formal is None:
                unavailable += 1
                continue
            points = formal_points(formal)
            catalog_item['points'] = points
            ids = {p['id'] for p in points}
            weak = sorted(ids & failed)
            if done and not weak and (r['course_id'],r['section_id'],r['video_id']) not in today_scopes: continue
            kind = 'review' if weak else 'course'
            reason = '最近测验未通过，优先复习；低分不阻断后续课程' if weak else '按课程目录顺序推进；课程顺序不代表知识点依赖或已掌握'
            catalog_item['available'] = True
            item = dict(courseId=r['course_id'],chapterId=r['chapter_id'],sectionId=r['section_id'],
                videoId=r['video_id'],title=r['title'],courseTitle=r['name'],sectionTitle=r['section_title'],kind=kind,reason=reason,
                points=points,focusPointIds=weak,durationMinutes=max(1,round(r['duration_ms']/60000)),
                durationMs=r['duration_ms'],courseCompleted=done,memberRevision=r['member_revision'])
            item['activityKey']=digest([item['courseId'],item['sectionId'],item['videoId'],kind,item['focusPointIds']])
            # Checking a daily slice must not suppress the remaining long video for a whole week.
            item['taskKey']=digest([item['activityKey'],today])
            item['priority']=0 if weak else 2 if r['is_required'] else 3
            catalog_item['taskKey'] = item['taskKey']
            candidates.append(item)
        reports=knowledge.get('assessmentSummary',[])
        for report in reports:
            for point in report['points']:
                matches=[item for item in candidates if item['courseId']==report['courseId'] and point['pointId'] in item['focusPointIds'] and item['kind']=='review']
                point['matchedVideoCount']=len(matches)
                if point['status']!='failed': continue
                reason=f"{point['name']}：测验得分 {point['percentage']}%，低于 {report['threshold']}%"+('（演示成绩）' if point['source']=='demo' else '')
                for item in matches:
                    item.setdefault('assessmentEvidence',[]).append(point)
                    item['reason']='；'.join(f"{p['name']} {p['percentage']}%"+('（演示）' if p['source']=='demo' else '') for p in item['assessmentEvidence'])+'，优先复习'
                if not matches:
                    item=dict(courseId=report['courseId'],courseTitle=report['courseTitle'],title='复习：'+point['name'],
                        kind='review',reason=reason+'；暂无匹配的正式视频，可先查看课程资料',
                        points=[dict(id=point['pointId'],name=point['name'])],focusPointIds=[point['pointId']],
                        durationMinutes=10,durationEstimated=True,priority=0,assessmentEvidence=[point])
                    item['taskKey']=digest([item['courseId'],point['pointId'],'knowledge-review'])
                    candidates.append(item)
        deadlines=student_tasks(c,student,now)
        for task in deadlines:
            if task['completed']:continue
            urgent=task['urgency'] in ('overdue','soon')
            candidates.append(dict(taskKey='teacher-task:'+task['taskId'],teacherTaskId=task['taskId'],
                taskRevision=task['revision'],courseId=task['courseId'],courseTitle=task['courseTitle'],title=task['title'],
                kind='teacher-task',reason=('已逾期，请尽快处理' if task['urgency']=='overdue' else '48 小时内截止，优先处理' if urgent else '教师布置的课程任务')+'；'+task['instructions'],
                dueAt=task['dueAt'],urgency=task['urgency'],durationMinutes=task['estimatedMinutes'],durationEstimated=True,
                priority=-2 if task['urgency']=='overdue' else -1 if urgent else 1,points=[],focusPointIds=[]))
            courses.setdefault(task['courseId'],dict(courseId=task['courseId'],title=task['courseTitle'],reason='有教师布置的课程任务'))
        goals, goal_options, quizzes = weekly_goals(c, student, week, goal_catalog, goal_update)
        for quiz in quizzes:
            quiz['taskKey'] = 'weekly-quiz:' + quiz['quizId']
            quiz['durationMinutes'] = 2 * quiz['questionCount']
            if not quiz['completed'] and quiz['questionCount']:
                candidates.append({
                    **quiz, 'kind': 'quiz', 'durationEstimated': True,
                    'priority': 2, 'points': [],
                    'reason': '本小节视频已完成后，优先提交测验',
                })
        annotate(goals, candidates)
        targeted_courses = {goal['courseId'] for goal in goals['items'] if goal.get('goalId') and goal['available']}
        candidates = [item for item in candidates if item['courseId'] not in targeted_courses
                      or not item.get('videoId') or item.get('weeklyGoal') or item['kind']=='review'
                      or (item.get('courseCompleted') and (item['courseId'],item['sectionId'],item['videoId']) in today_scopes)]
        queues = course_work(goals, goal_catalog, quizzes)
        queued = {item.get('taskKey') for queue in queues.values() for item in queue}
        candidates = [item for item in candidates if not item.get('quizId') or item['taskKey'] in queued]
        for item in candidates:
            item['courseSequence'] = item['taskKey'] in queued
        candidates.sort(key=lambda item: rank(item, now))
        for report in reports:
            if report['tests']:
                courses.setdefault(report['courseId'],dict(courseId=report['courseId'],title=report['courseTitle'],reason='结合课程测验结果安排复习'))
        return dict(**budget,
                    courses=list(courses.values()),candidates=candidates,
                    knowledge=knowledge,unavailableVideos=unavailable,deadlines=deadlines,
                    missing=[label for label,value in [('测验欠缺依据',assessments if assessments is not None else ({} if any(r['points'] for r in reports) else None))] if value is None],
                    weeklyGoals=goals, courseWork=queues,
                    courseSequence=describe_sequence(c, goal_options, goal_catalog, quizzes, queues),
                    completedQuizzes=[quiz['quizId'] for quiz in quizzes if quiz['completed']]), goal_options

    def current(self, student, force=False, toggle=None, goal_update=None, stage_update=None, preview=False):
        now=self.now().astimezone(TZ)
        day=now.date().isoformat()
        week=(now.date()-timedelta(days=now.weekday())).isoformat()
        if goal_update is not None and goal_update.weekKey != week:
            raise HTTPException(409, '本周已切换，请重新读取学习目标')
        with self.db.transaction() as c:
            before_goal = None
            if preview and stage_update:
                row = c.execute('SELECT * FROM student_stage_goals WHERE student_id=? AND goal_id=?', (student, stage_update[0])).fetchone()
                if row:
                    before_goal = dict(courseId=row['course_id'], chapterIds=json.loads(row['chapter_ids_json']), dueDate=row['due_date'], revision=row['revision'])
            if stage_update:
                save_stage(c, student, stage_update[0], stage_update[1], now)
            inputs, goal_options = self.inputs(c, student, day, now, week, goal_update)
            fingerprint=digest({'executionVersion':3, **inputs})
            execution=PathExecution(c,student,day)
            old=c.execute('SELECT * FROM student_learning_paths WHERE student_id=?',(student,)).fetchone()
            old_tasks=[dict(r) for r in c.execute('SELECT * FROM student_path_tasks WHERE student_id=?',(student,))]
            changed=preview or force or not old or old['day_key']!=day or old['input_hash']!=fingerprint
            if toggle is not None:
                if not old or toggle.revision!=old['revision']:
                    raise HTTPException(409,'路径版本已变化，请刷新后重新勾选')
                if old['week_key']!=week:
                    raise HTTPException(409,'已进入新的一周，请刷新路径')
                match=next((t for t in old_tasks if t['task_key']==toggle.taskKey),None)
                if not match: raise HTTPException(404,'待办不存在')
                valid={i['taskKey'] for i in inputs['candidates']}
                if toggle.taskKey not in valid and not match['checked']:
                    raise HTTPException(409,'推荐依据已变化，请先刷新')
                match['checked']=int(toggle.checked)
                content=json.loads(match['content_json'])
                if content.get('quizId') or content.get('confirmedCompletion'):
                    raise HTTPException(409, '该任务的状态由正式学习记录更新')
                if content.get('teacherTaskId'):
                    current=next((t for t in inputs['deadlines'] if t['taskId']==content['teacherTaskId']),None)
                    if not current or current['revision']!=content['taskRevision']:
                        raise HTTPException(409,'教师任务已修改或撤销，请刷新')
                    c.execute('INSERT OR REPLACE INTO student_task_receipts VALUES (?,?,?,?)',
                        (current['taskId'],student,int(toggle.checked),utc_now()))
                    inputs, goal_options = self.inputs(c, student, day, now, week)
                    fingerprint=digest({'executionVersion':3, **inputs})
                content['checkedDay']=day if toggle.checked else None
                match['content_json']=encode(content)
                changed=True
            if not changed:
                return {**execution.present(json.loads(old['content_json'])), 'weeklyGoalOptions': goal_options}
            same_week=old and old['week_key']==week
            checked={t['task_key']:json.loads(t['content_json']) for t in old_tasks if t['checked'] and same_week}
            active_quizzes = {i['quizId'] for i in inputs['candidates'] if i.get('resumable')}
            checked = {key: item for key, item in checked.items() if item.get('quizId') not in active_quizzes}
            previous={t['task_key']:json.loads(t['content_json']) for t in old_tasks}
            completed_work = {item['taskKey'] for item in inputs['candidates'] if item.get('courseCompleted')}
            completed_work.update('weekly-quiz:' + quiz for quiz in inputs['completedQuizzes'])
            for key, prior in previous.items():
                if key in completed_work and (prior.get('weeklyGoal') or prior.get('quizId')) and prior.get('scheduleDay') == day:
                    checked[key] = {**checked.get(key, prior), **({'courseCompleted': True} if prior.get('videoId') else {}), 'checkedDay': day, 'confirmedCompletion': True}

            def today_slot(item, room, left):
                prior=previous.get(item['taskKey'])
                if (prior and prior.get('scheduleDay') == day
                        and prior.get('memberRevision') == item.get('memberRevision')
                        and prior.get('taskRevision') == item.get('taskRevision')
                        and prior.get('questionCount') == item.get('questionCount')):
                    needed=prior['plannedMinutes']
                    if item.get('weeklyGoal') and item.get('videoId'):
                        needed = max(needed, (item['durationMs'] - prior['plannedStartMs']) / 60000)
                elif item.get('videoId'):
                    needed=left + execution.spent(item)/60000
                else:
                    needed=left
                allocation=min(needed,room)
                if allocation <= 0 or (item.get('quizId') and allocation < needed):
                    return None
                return execution.schedule(item,allocation,prior)

            goal_courses = {goal['courseId'] for goal in inputs['weeklyGoals']['items'] if goal['available']}
            checked_tasks = [
                {**item, 'checked': True, 'weeklyGoal': bool(
                    (item.get('videoId') or item.get('quizId')) and item['courseId'] in goal_courses),
                 'deadlineAt': deadline_at(item,item['scheduleDay'])}
                for item in checked.values()
            ]
            prior_plan = json.loads(old['content_json']) if old else {}
            prior_schedule = prior_plan.get('weekSchedule', {})
            # Replanning replaces today's allocations. Only an earlier saved day's closing
            # balance can become a new opening balance; speculative future days never accrue credit.
            balance = 'competitionStart' if prior_plan.get('dayKey') == day else 'competitionEnd'
            competition_start = prior_schedule.get(balance, {})
            week_schedule = forecast_week(now, max(day, inputs['weeklyGoals']['planEnd']), inputs['budgetMinutes'],
                checked_tasks, inputs['candidates'], inputs['courseWork'], execution, today_slot,
                self.prior_course_minutes(c, student, week, day), competition_start)
            previous_goals = prior_plan.get('weeklyGoals', {}).get('items', [])
            for goal in inputs['weeklyGoals']['items']:
                prior = next((g for g in previous_goals if (g.get('goalId'), g['courseId'], g.get('source', 'student')) ==
                              (goal.get('goalId'), goal['courseId'], goal['source'])), None)
                goal['contentChanged'] = bool(prior and prior.get('revision') == goal.get('revision') and
                    (prior.get('contentChanged') or prior.get('scopeRevision') not in (None, goal['scopeRevision'])))
            stage_progress(inputs['weeklyGoals'], week_schedule, now)
            # Additional forecast estimates a recovery date; original deadlines never change.
            if any(g['status'] in ('at_risk', 'overdue') for g in inputs['weeklyGoals']['items']):
                recovery_end = (datetime.fromisoformat(max(day, inputs['weeklyGoals']['planEnd'])).date()+timedelta(days=30)).isoformat()
                recovery = forecast_week(now, recovery_end, inputs['budgetMinutes'], checked_tasks,
                    inputs['candidates'], inputs['courseWork'], execution, today_slot,
                    self.prior_course_minutes(c, student, week, day), competition_start)
                extended = deepcopy(inputs['weeklyGoals'])
                stage_progress(extended, recovery, now)
                for goal, future in zip(inputs['weeklyGoals']['items'], extended['items']):
                    if goal['status'] in ('at_risk', 'overdue'):
                        goal['estimatedFinishDate'] = future['estimatedFinishDate']
                        goal['recoveryForecastEnd'] = recovery_end
            for goal in inputs['weeklyGoals']['items']:
                goal['remainingVideos'] = goal['videoCount'] - goal['completedVideos']
                goal['remainingQuizzes'] = goal['quizCount'] - goal['completedQuizzes']
                goal['teacherConstraints'] = [dict(goalId=g['goalId'], title=g.get('title') or g['courseTitle'], dueDate=g['dueDate'])
                    for g in inputs['weeklyGoals']['items'] if g['source']=='teacher' and g['courseId']==goal['courseId']
                    and (not goal.get('chapterIds') or not g.get('chapterIds') or set(goal['chapterIds']) & set(g['chapterIds']))]

            selected = [item for item in week_schedule['days'][0]['items']
                        if not item['checked'] and not item.get('previewOnly')]
            tasks=checked_tasks+selected
            course_heads = {queue[0].get('taskKey') for queue in inputs['courseWork'].values() if queue}
            result=dict(revision=(old['revision']+1 if old else 1),generatedAt=now.isoformat(),
                dayKey=day,weekKey=week,budgetMinutes=inputs['budgetMinutes'],budgetSource=inputs['budgetSource'],
                budgetEvidence=inputs['budgetEvidence'],
                deadlines=inputs['deadlines'],
                weeklyGoals=inputs['weeklyGoals'],
                weekSchedule=week_schedule,
                courseSequence=inputs['courseSequence'],
                tasks=tasks,courses=inputs['courses'],videos=[
                    item for item in inputs['candidates'] if item.get('videoId')
                    and (not item.get('courseSequence') or item['taskKey'] in course_heads)
                ][:20],
                assessmentSummary=inputs['knowledge'].get('assessmentSummary',[]),
                missing=inputs['missing'],unavailableVideos=inputs['unavailableVideos'],strategy='course-sequence-v1')
            c.execute('DELETE FROM student_path_tasks WHERE student_id=?',(student,))
            c.executemany('INSERT INTO student_path_tasks VALUES (?,?,?,?)',
                          [(student,t['taskKey'],encode(t),int(t['checked'])) for t in tasks])
            c.execute('''INSERT INTO student_learning_paths
                      (student_id,revision,day_key,week_key,input_hash,content_json) VALUES (?,?,?,?,?,?)
                      ON CONFLICT(student_id) DO UPDATE SET revision=excluded.revision,
                      day_key=excluded.day_key, week_key=excluded.week_key,
                      input_hash=excluded.input_hash, content_json=excluded.content_json''',
                      (student,result['revision'],day,week,fingerprint,encode(result)))
            c.execute('INSERT INTO student_path_history VALUES (?,?,?)',(student,result['revision'],encode(result)))
            if preview:
                result['adjustmentPreview'] = dict(before=before_goal,
                    after=next((g for g in result['weeklyGoals']['items'] if g.get('goalId')==stage_update[0]), None),
                    cancelled=not stage_update[1].selected,
                    teacherGoals=[g for g in result['weeklyGoals']['items'] if g['source']=='teacher'],
                    inputHash=fingerprint)
                c.rollback()  # Roll back goal, history and plan together; preview has no durable side effects.

        return {**execution.present(result), 'weeklyGoalOptions': goal_options}

    def history(self, student, before):
        page_size = 10
        query = 'SELECT revision,content_json FROM student_path_history WHERE student_id=?'
        params = [student]
        if before is not None:
            query += ' AND revision<?'
            params.append(before)
        with self.db.connection() as connection:
            rows = connection.execute(query + ' ORDER BY revision DESC LIMIT ?',
                                      (*params, page_size + 1)).fetchall()
        items = []
        for revision, content in rows[:page_size]:
            plan = json.loads(content)
            tasks = [{key: task.get(key) for key in ('taskKey', 'title', 'courseTitle', 'scheduleDay', 'checked')}
                     for task in plan.get('tasks', [])]
            items.append(dict(revision=revision, dayKey=plan.get('dayKey'), generatedAt=plan.get('generatedAt'),
                              budgetMinutes=plan.get('budgetMinutes'), tasks=tasks))
        return dict(items=items, nextBefore=items[-1]['revision'] if len(rows) > page_size else None)

    @staticmethod
    def prior_course_minutes(connection, student, week, today):
        """Use only the final saved plan for each elapsed day of the current week."""
        rows = connection.execute("""SELECT content_json FROM student_path_history
            WHERE student_id=? AND revision IN (
                SELECT max(revision) FROM student_path_history WHERE student_id=?
                AND json_extract(content_json, '$.dayKey') BETWEEN ? AND ?
                AND json_extract(content_json, '$.dayKey') != ?
                GROUP BY json_extract(content_json, '$.dayKey'))""", (student, student, week, today, today))
        minutes = {}
        for (content,) in rows:
            plan = json.loads(content)
            for item in plan['tasks']:
                if item.get('courseSequence', item.get('weeklyGoal')) and item['scheduleDay'] == plan['dayKey']:
                    course = item['courseId']
                    minutes[course] = minutes.get(course, 0) + item['plannedMinutes']
        return minutes
