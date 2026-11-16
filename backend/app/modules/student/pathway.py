"""Explainable recommendations; no completion mark is treated as mastery."""
import hashlib
import json
from datetime import datetime, timedelta
from fastapi import HTTPException
from .portrait_rules import TZ
from ..resources.formal_points import formal_points
from .assessments import AssessmentGateway
from .path_execution import PathExecution
from .habit_budget import daily_budget
from .deadlines import student_tasks
from ...core.database import utc_now


def encode(value):
    return json.dumps(value, ensure_ascii=False, sort_keys=True, separators=(',', ':'))


def digest(value):
    return hashlib.sha256(encode(value).encode()).hexdigest()


class KnowledgePathGateway:
    """Server-side adapter. IDs must belong to C's formal knowledge-point namespace.

    assessments: {pointId: "passed"|"failed"}, latest finalized assessment only.
    successors: {pointId: [successorId]}, complete prerequisite graph for supplied IDs.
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

    def inputs(self, c, student, today, now=None):
        budget = daily_budget(c,student,today)
        rows = c.execute("""SELECT co.course_id,co.name,s.section_id,s.chapter_id,v.video_id,v.title,
            v.duration_ms,sv.is_required,m.revision AS member_revision
            FROM course_memberships m JOIN courses co USING(course_id)
            JOIN chapters ch USING(course_id) JOIN sections s ON s.chapter_id=ch.chapter_id
            JOIN section_videos sv USING(section_id) JOIN videos v USING(video_id)
            JOIN video_understandings r USING(video_id)
            WHERE m.student_id=? AND m.status='active' AND co.status='published'
            AND r.review_status='published'
            ORDER BY co.course_id,ch.sort_order,s.sort_order,sv.sort_order,v.video_id""",(student,)).fetchall()
        completed = {(r[0],r[1]) for r in c.execute(
            'SELECT video_id,scope_key FROM learning_completions WHERE student_id=?',(student,))}
        scheduled = [json.loads(r[0]) for r in c.execute(
            'SELECT content_json FROM student_path_tasks WHERE student_id=?', (student,))]
        today_scopes = {(t.get('courseId'), t.get('sectionId'), t.get('videoId'))
                        for t in scheduled if t.get('scheduleDay') == today}
        knowledge = self.gateway.read(student)
        assessments, graph = knowledge.get('assessments'), knowledge.get('successors')
        assessments = assessments if isinstance(assessments,dict) else None
        graph = graph if isinstance(graph,dict) else None
        failed = {k for k,v in (assessments or {}).items() if v=='failed'}
        passed = {k for k,v in (assessments or {}).items() if v=='passed'}
        predecessors = {}
        for parent, children in (graph or {}).items():
            for child in children: predecessors.setdefault(child,set()).add(parent)
        unlocked = {child for child, parents in predecessors.items() if parents <= passed and child not in passed and child not in failed}
        candidates, courses, unavailable = [], {}, 0
        cache = {}
        for row in rows:
            r = dict(row)
            course_scores=knowledge.get('courseAssessments',{}).get(r['course_id'],assessments or {})
            failed={k for k,v in course_scores.items() if v=='failed'}
            passed={k for k,v in course_scores.items() if v=='passed'}
            unlocked={child for child,parents in predecessors.items() if parents<=passed and child not in passed and child not in failed}
            courses.setdefault(r['course_id'],dict(courseId=r['course_id'],title=r['name'],reason='已加入且已发布的课程'))
            if r['video_id'] not in cache:
                try: cache[r['video_id']] = self.learning.formal_video(r['video_id'])
                except HTTPException as exc:
                    if exc.status_code not in (404,409,503): raise
                    cache[r['video_id']] = None
            formal = cache[r['video_id']]
            if formal is None:
                unavailable += 1
                continue
            points = formal_points(formal)
            ids = {p['id'] for p in points}
            weak = sorted(ids & failed)
            next_points = sorted(ids & unlocked)
            done = (r['video_id'],encode([r['course_id'],r['section_id']])) in completed
            if done and not weak and not next_points and (r['course_id'],r['section_id'],r['video_id']) not in today_scopes: continue
            kind = 'review' if weak else 'successor' if next_points else 'course'
            reason = '最近测验未通过，优先复习' if weak else '前置知识点测验已通过，建议学习后继' if next_points else '按课程目录继续学习；掌握情况待评估'
            # A failed prerequisite blocks recommending its successor as ordinary course study.
            blocked = any(predecessors.get(pid,set()) - passed for pid in ids if pid in predecessors)
            if blocked and not weak: continue
            item = dict(courseId=r['course_id'],chapterId=r['chapter_id'],sectionId=r['section_id'],
                videoId=r['video_id'],title=r['title'],courseTitle=r['name'],kind=kind,reason=reason,
                points=points,focusPointIds=weak or next_points,durationMinutes=max(1,round(r['duration_ms']/60000)),
                durationMs=r['duration_ms'],courseCompleted=done,memberRevision=r['member_revision'])
            item['activityKey']=digest([item['courseId'],item['sectionId'],item['videoId'],kind,item['focusPointIds']])
            # Checking a daily slice must not suppress the remaining long video for a whole week.
            item['taskKey']=digest([item['activityKey'],today])
            item['priority']=0 if weak else 1 if next_points else 2 if r['is_required'] else 3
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
        deadlines=student_tasks(c,student,now or self.now())
        for task in deadlines:
            if task['completed']:continue
            urgent=task['urgency'] in ('overdue','soon')
            candidates.append(dict(taskKey='teacher-task:'+task['taskId'],teacherTaskId=task['taskId'],
                taskRevision=task['revision'],courseId=task['courseId'],courseTitle=task['courseTitle'],title=task['title'],
                kind='teacher-task',reason=('已逾期，请尽快处理' if task['urgency']=='overdue' else '48 小时内截止，优先处理' if urgent else '教师布置的课程任务')+'；'+task['instructions'],
                dueAt=task['dueAt'],urgency=task['urgency'],durationMinutes=task['estimatedMinutes'],durationEstimated=True,
                priority=-2 if task['urgency']=='overdue' else -1 if urgent else 1,points=[],focusPointIds=[]))
            courses.setdefault(task['courseId'],dict(courseId=task['courseId'],title=task['courseTitle'],reason='有教师布置的课程任务'))
        candidates.sort(key=lambda item:(item['priority'],item.get('dueAt') or '',min((p['percentage'] for p in item.get('assessmentEvidence',[])),default=100)))
        for report in reports:
            if report['tests']:
                courses.setdefault(report['courseId'],dict(courseId=report['courseId'],title=report['courseTitle'],reason='结合课程测验结果安排复习'))
        return dict(**budget,
                    courses=list(courses.values()),candidates=candidates,
                    knowledge=knowledge,unavailableVideos=unavailable,deadlines=deadlines,
                    missing=[label for label,value in [('测验欠缺依据',assessments if assessments is not None else ({} if any(r['points'] for r in reports) else None)),('知识点后继关系',graph)] if value is None])

    def current(self, student, force=False, toggle=None):
        now=self.now().astimezone(TZ)
        day=now.date().isoformat()
        week=(now.date()-timedelta(days=now.weekday())).isoformat()
        with self.db.transaction() as c:
            inputs=self.inputs(c,student,day,now)
            fingerprint=digest({'executionVersion':1, **inputs})
            execution=PathExecution(c,student,day)
            old=c.execute('SELECT * FROM student_learning_paths WHERE student_id=?',(student,)).fetchone()
            old_tasks=[dict(r) for r in c.execute('SELECT * FROM student_path_tasks WHERE student_id=?',(student,))]
            changed=force or not old or old['day_key']!=day or old['input_hash']!=fingerprint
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
                if content.get('teacherTaskId'):
                    current=next((t for t in inputs['deadlines'] if t['taskId']==content['teacherTaskId']),None)
                    if not current or current['revision']!=content['taskRevision']:
                        raise HTTPException(409,'教师任务已修改或撤销，请刷新')
                    c.execute('INSERT OR REPLACE INTO student_task_receipts VALUES (?,?,?,?)',
                        (current['taskId'],student,int(toggle.checked),utc_now()))
                    inputs=self.inputs(c,student,day,now)
                    fingerprint=digest({'executionVersion':1, **inputs})
                content['checkedDay']=day if toggle.checked else None
                match['content_json']=encode(content)
                changed=True
            if not changed: return execution.present(json.loads(old['content_json']))
            same_week=old and old['week_key']==week
            checked={t['task_key']:json.loads(t['content_json']) for t in old_tasks if t['checked'] and same_week}
            selected=[]
            previous={t['task_key']:json.loads(t['content_json']) for t in old_tasks}
            remaining=max(0,inputs['budgetMinutes']-sum(t.get('plannedMinutes',0) for t in checked.values() if t.get('checkedDay')==day))
            for item in inputs['candidates']:
                if item['taskKey'] in checked: continue
                if remaining<=0: break
                prior=previous.get(item['taskKey'])
                if prior and prior.get('scheduleDay')==day and prior.get('memberRevision')==item.get('memberRevision'):
                    needed=prior['plannedMinutes']
                elif item.get('videoId'):
                    position=min(execution.positions.get(item['videoId'],0),item['durationMs'])
                    left=item['durationMs']-position if position<item['durationMs'] else item['durationMs']
                    needed=(left+execution.spent(item))/60000
                else:
                    needed=item['durationMinutes']
                allocation=min(remaining,needed)
                selected.append({**item,**execution.schedule(item,allocation,prior),'checked':False})
                remaining-=allocation
            tasks=[{**item,'checked':True} for item in checked.values()]+selected
            result=dict(revision=(old['revision']+1 if old else 1),generatedAt=now.isoformat(),
                dayKey=day,weekKey=week,budgetMinutes=inputs['budgetMinutes'],budgetSource=inputs['budgetSource'],
                budgetEvidence=inputs['budgetEvidence'],
                deadlines=inputs['deadlines'],
                tasks=tasks,courses=inputs['courses'],videos=[i for i in inputs['candidates'] if i.get('videoId')][:20],
                assessmentSummary=inputs['knowledge'].get('assessmentSummary',[]),
                missing=inputs['missing'],unavailableVideos=inputs['unavailableVideos'],strategy='explainable-rules-v1')
            c.execute('DELETE FROM student_path_tasks WHERE student_id=?',(student,))
            c.executemany('INSERT INTO student_path_tasks VALUES (?,?,?,?)',
                          [(student,t['taskKey'],encode(t),int(t['checked'])) for t in tasks])
            c.execute('INSERT OR REPLACE INTO student_learning_paths VALUES (?,?,?,?,?,?)',
                      (student,result['revision'],day,week,fingerprint,encode(result)))
            c.execute('INSERT INTO student_path_history VALUES (?,?,?)',(student,result['revision'],encode(result)))
        return execution.present(result)
