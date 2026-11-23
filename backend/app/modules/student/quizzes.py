"""Choice quizzes: immutable paper, server grading, atomic/idempotent submission."""
import hashlib
import json
import math
from decimal import Decimal
from uuid import uuid4

from fastapi import HTTPException
from ...core.database import utc_now
from ..teaching.membership import require_active
from ..teaching.quizzes import QuestionBank
from .quiz_unlock import section_evidence, active_attempt


def encode(value):
    return json.dumps(value, ensure_ascii=False, sort_keys=True, separators=(',', ':'))


class StudentQuizService:
    def __init__(self, db):
        self.db = db
        self.bank = QuestionBank()

    @staticmethod
    def course(c, student, course):
        row = c.execute('SELECT * FROM courses WHERE course_id=?', (course,)).fetchone()
        if not row:
            raise HTTPException(404, '课程不存在')
        membership = require_active(c, course, student)
        if row['status'] != 'published':
            raise HTTPException(409, '课程暂未发布，作答已保留，请等待教师开放后继续')
        return row, membership

    def catalog(self, student, course):
        with self.db.connection() as c:
            c.execute('BEGIN')
            self.course(c, student, course)
            quizzes = c.execute('''SELECT q.*,s.title AS section_title,count(i.question_id) AS item_count,
                coalesce(sum(i.max_score),0) AS max_score FROM quizzes q JOIN sections s USING(section_id)
                LEFT JOIN quiz_items i USING(quiz_id) WHERE s.course_id=? GROUP BY q.quiz_id
                ORDER BY q.section_id''', (course,)).fetchall()
            result = []
            for q in quizzes:
                attempts = [self.summary(r) for r in c.execute('''SELECT * FROM quiz_attempts
                    WHERE student_id=? AND quiz_id=? ORDER BY started_at DESC,attempt_id DESC''', (student, q['quiz_id']))]
                gate = section_evidence(c, student, course, q['section_id'])
                opened = active_attempt(c, student, q['quiz_id'])
                continuing = opened is not None
                frozen = json.loads(opened['paper_snapshot_json']) if opened else None
                result.append(dict(quizId=q['quiz_id'], sectionId=q['section_id'], title=q['title'],
                    sectionTitle=q['section_title'], questionCount=len(frozen['items']) if frozen else q['item_count'],
                    totalMaxScore=opened['total_max_score'] if opened else q['max_score'],
                    ready=continuing or (q['item_count']>0 and gate['unlocked']),
                    unlock=gate, resumable=continuing, attempts=attempts))
            return dict(courseId=course, items=result)

    @staticmethod
    def summary(row):
        return dict(attemptId=row['attempt_id'], quizId=row['quiz_id'], status=row['status'], validity=row['validity'],
            startedAt=row['started_at'], submittedAt=row['submitted_at'], submissionOrder=row['submission_order'],
            totalScore=row['total_score'], totalMaxScore=row['total_max_score'], revision=row['revision'])

    @staticmethod
    def owned(c, student, attempt):
        row = c.execute('SELECT * FROM quiz_attempts WHERE attempt_id=? AND student_id=?', (attempt, student)).fetchone()
        if not row:
            raise HTTPException(404, '作答记录不存在')
        return row

    def writable(self, c, student, row):
        paper = json.loads(row['paper_snapshot_json'])
        _, revision = self.course(c, student, paper['courseId'])
        if row['validity'] != 'valid' or revision != paper['membershipRevision']:
            raise HTTPException(409, '课程成员关系已变化，请从小节测验重新开始作答')

    @classmethod
    def present(cls, row):
        paper = json.loads(row['paper_snapshot_json'])
        if row['status'] != 'submitted':
            # Allow only answering fields; the complete immutable snapshot stays on the server.
            paper['items'] = [{key: item[key] for key in (
                'questionId', 'questionType', 'stem', 'options', 'knowledgePoints', 'maxScore', 'sortOrder')}
                for item in paper['items']]
        return {**cls.summary(row), 'paper': paper,
                'answers': json.loads(row['answers_json'])}

    def get(self, student, attempt):
        with self.db.connection() as c:
            c.execute('BEGIN')
            row = self.owned(c, student, attempt)
            if row['status'] != 'submitted':
                self.writable(c, student, row)
            return self.present(row)

    def start(self, student, quiz, request_key):
        with self.db.transaction() as c:
            previous = c.execute('''SELECT * FROM quiz_attempts WHERE student_id=? AND
                (request_key=? OR EXISTS(SELECT 1 FROM json_each(request_aliases_json) WHERE value=?))''', (student,request_key,request_key)).fetchone()
            if previous:
                if previous['quiz_id'] != quiz:
                    raise HTTPException(409, '开始作答请求编号已用于其他测验')
                if previous['status'] != 'submitted':
                    self.writable(c, student, previous)
                return self.present(previous)
            context = c.execute('''SELECT q.*,s.course_id,s.chapter_id,s.revision AS section_revision,
                s.title AS section_title FROM quizzes q JOIN sections s USING(section_id) WHERE quiz_id=?''', (quiz,)).fetchone()
            if not context:
                raise HTTPException(404, '测验不存在')
            course, member = self.course(c, student, context['course_id'])
            opened = c.execute("SELECT * FROM quiz_attempts WHERE student_id=? AND quiz_id=? AND status='in_progress' AND validity='valid'", (student, quiz)).fetchone()
            if opened:
                if json.loads(opened['paper_snapshot_json'])['membershipRevision'] == member:
                    c.execute("UPDATE quiz_attempts SET request_aliases_json=json_insert(request_aliases_json,'$[#]',?) WHERE attempt_id=?", (request_key,opened['attempt_id']))
                    return self.present(opened)
                c.execute("UPDATE quiz_attempts SET validity='invalid' WHERE attempt_id=?", (opened['attempt_id'],))
            gate = section_evidence(c, student, context['course_id'], context['section_id'])
            if not gate['unlocked']:
                raise HTTPException(409, f"请先完成本小节全部视频（已完成 {gate['completedVideos']}/{gate['videoCount']}）")
            rows = c.execute('SELECT * FROM quiz_items WHERE quiz_id=? ORDER BY sort_order,question_id', (quiz,)).fetchall()
            if not rows:
                raise HTTPException(409, '本测验尚未配置题目')
            if len(rows)>1000:
                raise HTTPException(409, '本期单次测验最多支持 1000 题')
            details = self.bank.details(c, [r['question_id'] for r in rows], course['category_id'])
            if len(details) != len(rows):
                raise HTTPException(409, '测验题目不存在或类别不一致，请联系教师')
            items = []
            for row in rows:
                item = details[row['question_id']]
                options, correct = item['options'], item['correctOptionIds']
                if item['questionType'] not in ('single_choice', 'multiple_choice'):
                    raise HTTPException(409, '本期仅支持单选与多选题')
                ids = [o['option_id'] for o in options]
                if (not correct or len(set(ids)) != len(ids) or len(set(correct)) != len(correct)
                        or not set(correct) <= set(ids) or (item['questionType']=='single_choice' and len(correct)!=1)
                        or (item['questionType']=='multiple_choice' and not 2<=len(correct)<len(ids))):
                    raise HTTPException(409, '题目答案配置不完整，请联系教师')
                items.append({k: item[k] for k in ('questionId','questionType','stem','options','correctOptionIds','explanation','knowledgePoints')}
                             | dict(maxScore=row['max_score'],sortOrder=row['sort_order']))
            maximum = float(sum(Decimal(str(i['maxScore'])) for i in items))
            if not math.isfinite(maximum) or not 0<maximum<1e100:
                raise HTTPException(409, '测验总分超出支持范围')
            paper = dict(quizId=quiz,title=context['title'],courseId=course['course_id'],courseTitle=course['name'],
                chapterId=context['chapter_id'],sectionId=context['section_id'],sectionTitle=context['section_title'],
                courseVersion=course['published_version'],sectionRevision=context['section_revision'],
                membershipRevision=member,quizUpdatedAt=context['updated_at'],items=items,
                unlockEvidence=gate,
                gradingRule='choice-v1: single exact; multiple exact/full, nonempty correct subset/half, otherwise zero')
            attempt = str(uuid4())
            c.execute('''INSERT INTO quiz_attempts(attempt_id,student_id,quiz_id,request_key,started_at,paper_snapshot_json,total_max_score)
                VALUES(?,?,?,?,?,?,?)''', (attempt,student,quiz,request_key,utc_now(),encode(paper),maximum))
            return self.present(self.owned(c,student,attempt))

    @staticmethod
    def normalize(paper, answers):
        supplied = {}
        questions = {i['questionId']: i for i in paper['items']}
        for answer in answers:
            qid, selected = answer.questionId, answer.selectedOptionIds
            if qid not in questions or qid in supplied:
                raise HTTPException(422, '题目标识重复或不属于本次试卷')
            item = questions[qid]
            if (len(selected)!=len(set(selected)) or not set(selected)<={o['option_id'] for o in item['options']}
                    or (item['questionType']=='single_choice' and len(selected)>1)):
                raise HTTPException(422, '所选答案不符合本题选项或题型')
            supplied[qid] = sorted(selected)
        return [dict(question_id=i['questionId'],answer=dict(selected_option_ids=supplied.get(i['questionId'],[]))) for i in paper['items']]

    def write(self, student, attempt, data, submit=False):
        with self.db.transaction() as c:
            row = self.owned(c,student,attempt)
            paper = json.loads(row['paper_snapshot_json'])
            answers = self.normalize(paper,data.answers)
            signature = hashlib.sha256(encode(answers).encode()).hexdigest()
            if row['status']=='submitted':
                if submit and signature==row['submit_hash']:
                    return self.present(row)
                raise HTTPException(409, '本次作答已经提交，不能覆盖；请查看结果或重新作答')
            self.writable(c,student,row)
            if data.revision!=row['revision']:
                raise HTTPException(409, '作答已在其他页面更新，请重新读取后再提交')
            if not submit:
                c.execute('UPDATE quiz_attempts SET answers_json=?,revision=revision+1 WHERE attempt_id=?', (encode(answers),attempt))
            else:
                total = Decimal(0)
                for item, answer in zip(paper['items'],answers):
                    selected = set(answer['answer']['selected_option_ids'])
                    correct = set(item['correctOptionIds'])
                    weight = Decimal(1) if selected==correct else Decimal('.5') if item['questionType']=='multiple_choice' and selected and selected<correct else Decimal(0)
                    score = Decimal(str(item['maxScore']))*weight
                    answer['score'] = float(score)
                    total += score
                order = c.execute('SELECT coalesce(max(submission_order),0)+1 FROM quiz_attempts').fetchone()[0]
                c.execute('''UPDATE quiz_attempts SET answers_json=?,total_score=?,status='submitted',submitted_at=?,
                    submission_order=?,submit_hash=?,revision=revision+1 WHERE attempt_id=?''', (encode(answers),float(total),utc_now(),order,signature,attempt))
            return self.present(self.owned(c,student,attempt))
