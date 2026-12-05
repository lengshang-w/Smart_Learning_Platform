"""Formal submitted snapshots only; ratios are explicit and scope-bound."""
import json
from collections import defaultdict
from contextlib import nullcontext
from fastapi import HTTPException


def latest(c, student=None):
    rows=c.execute("SELECT * FROM quiz_attempts WHERE status='submitted' AND validity='valid'"+
        (' AND student_id=?' if student else '')+' ORDER BY submitted_at,submission_order', (student,) if student else ())
    chosen={}
    for r in rows:
        paper=json.loads(r['paper_snapshot_json'])
        chosen[(r['student_id'],r['quiz_id'])]=dict(attemptId=r['attempt_id'],studentId=r['student_id'],quizId=r['quiz_id'],
            courseId=paper['courseId'],chapterId=paper['chapterId'],sectionId=paper['sectionId'],title=paper['title'],
            submittedAt=r['submitted_at'],score=r['total_score'],maxScore=r['total_max_score'],
            rate=r['total_score']/r['total_max_score'],paper=paper,answers=json.loads(r['answers_json']))
    return list(chosen.values())


def evidence(rows):
    return [{k:v for k,v in row.items() if k not in ('paper','answers')} for row in rows]


def points(rows):
    groups=defaultdict(list)
    for row in rows:
        answers={a['question_id']:a for a in row['answers']}
        for q in row['paper']['items']:
            for p in q['knowledgePoints']:
                groups[(row['courseId'],p['pointId'],p['name'])].append(dict(attemptId=row['attemptId'],studentId=row['studentId'],
                    quizId=row['quizId'],questionId=q['questionId'],questionTitle=q['stem'],sectionId=row['sectionId'],
                    score=answers[q['questionId']]['score'],maxScore=q['maxScore']))
    out=[]
    for (cid,pid,name),es in sorted(groups.items()):
        mean=sum(e['score']/e['maxScore'] for e in es)/len(es)
        out.append(dict(courseId=cid,pointId=pid,name=name,percentage=round(100*mean,2),
            weak=mean<0.6,status='weak' if mean<0.6 else 'ok',
            studentCount=len({e['studentId'] for e in es}),answerCount=len(es),evidence=es))
    return out


def measure(rows):
    return dict(ready=bool(rows),value=sum(r['rate'] for r in rows)/len(rows) if rows else None,
        reason='各测验最近有效提交得分率等权平均' if rows else '暂无有效正式测验提交',unit='ratio')


def personal(db,student,start,end):
    with db.connection() as c:
        c.execute('BEGIN')
        rows=[r for r in latest(c,student) if start<=r['submittedAt']<=end]
    return dict(**measure(rows),tests=evidence(rows),points=points(rows),windowStart=start,windowEnd=end)


def course_report(db,course,teacher=None,student=None,chapter=None,section=None,*,connection=None):
    with (db.connection() if connection is None else nullcontext(connection)) as c:
        if connection is None:
            c.execute('BEGIN')
        co=c.execute('SELECT * FROM courses WHERE course_id=?',(course,)).fetchone()
        if not co:raise HTTPException(404,'课程不存在')
        if teacher is not None and co['teacher_id']!=teacher:raise HTTPException(403,'只能查看自己课程的测验学情')
        roster=[r[0] for r in c.execute("SELECT student_id FROM course_memberships WHERE course_id=? AND status='active'",(course,))]
        if student is not None and student not in roster:raise HTTPException(403,'学生不在当前课程名单中')
        if student is not None:roster=[student]
        sections=[dict(r) for r in c.execute('SELECT section_id,chapter_id,title FROM sections WHERE course_id=?',(course,))]
        if chapter and not any(s['chapter_id']==chapter for s in sections):raise HTTPException(404,'章不属于该课程或没有小节')
        if section and not any(s['section_id']==section and (not chapter or s['chapter_id']==chapter) for s in sections):raise HTTPException(404,'小节不属于指定范围')
        sections=[s for s in sections if (not chapter or s['chapter_id']==chapter) and (not section or s['section_id']==section)]
        ids={s['section_id'] for s in sections}
        quizzes=[dict(r) for r in c.execute('''SELECT q.quiz_id,q.section_id,q.title FROM quizzes q
            JOIN sections s USING(section_id) WHERE s.course_id=? AND EXISTS(SELECT 1 FROM quiz_items i WHERE i.quiz_id=q.quiz_id)''',(course,)) if r['section_id'] in ids] if co['status']=='published' else []
        quizzes_by_section={q['section_id']:q for q in quizzes}
        qids={q['quiz_id'] for q in quizzes}
        rows=[r for r in latest(c,student) if r['courseId']==course and r['studentId'] in roster and r['quizId'] in qids and r['sectionId'] in ids]
        scope_sections=[]
        for s in sections:
            selected=[r for r in rows if r['sectionId']==s['section_id']]
            published_quiz=quizzes_by_section.get(s['section_id'])
            scope_sections.append(dict(sectionId=s['section_id'],chapterId=s['chapter_id'],title=s['title'],quiz=measure(selected),
                publishedQuiz=dict(quizId=published_quiz['quiz_id'],title=published_quiz['title']) if published_quiz else None,
                submittedStudents=len({r['studentId'] for r in selected}),expectedStudents=len(roster),students=evidence(selected),
                points=points(selected)))
            scope_sections[-1]['missingStudentIds']=[sid for sid in roster if sid not in {r['studentId'] for r in selected}]
        def aggregate(ss):
            valid=[s['quiz']['value'] for s in ss if s['quiz']['ready']]
            return dict(ready=bool(valid),value=sum(valid)/len(valid) if valid else None,unit='ratio',
                reason='有有效成绩的小节测验等权平均' if valid else '暂无有效正式测验提交')
        chapters=[dict(chapterId=cid,quiz=aggregate([s for s in scope_sections if s['chapterId']==cid])) for cid in sorted({s['chapterId'] for s in scope_sections})]
        for ch in chapters:
            scope_ids={s['sectionId'] for s in scope_sections if s['chapterId']==ch['chapterId']}
            ch['submission']=dict(gradedQuizzes=len({r['quizId'] for r in rows if r['sectionId'] in scope_ids}),publishedQuizzes=sum(q['section_id'] in scope_ids for q in quizzes))
            ch['points']=points([r for r in rows if r['chapterId']==ch['chapterId']])
        return dict(courseId=course,ruleVersion='formal-quiz-analytics-v1',quiz=aggregate(scope_sections),
            points=points(rows),
            submission=dict(gradedQuizzes=len({r['quizId'] for r in rows}),publishedQuizzes=len(quizzes)),
            sections=scope_sections,chapters=chapters,students=[dict(studentId=sid,quiz=measure([r for r in rows if r['studentId']==sid]),
                tests=evidence([r for r in rows if r['studentId']==sid]),points=points([r for r in rows if r['studentId']==sid])) for sid in roster],
            basisNote='成绩对应开始作答时的快照；已有提交不代表已完成教师后来新增的题目。')
