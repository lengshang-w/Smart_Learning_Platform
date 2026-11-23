"""Student-owned structured inquiry evidence, with deterministic completeness scoring."""
import hashlib
import json
from fastapi import HTTPException
from pydantic import BaseModel, ConfigDict, Field
from ...core.database import utc_now

RUBRIC = {
    'question': ['研究问题', '背景与范围', '已有认识', '预期验证的结果'],
    'plan': ['解决步骤', '使用的方法或工具', '比较或验证方法', '判断结果的标准'],
    'evidence': ['作品或过程记录标识', '观察到的结果', '支持结论的依据', '证据的局限'],
    'reflection': ['得到的结论', '与预期的差异', '需要改进之处', '下一步验证计划'],
}
MIN_CHARS = 10


class Responses(BaseModel):
    model_config = ConfigDict(extra='forbid')
    question: list[str] = Field(min_length=4, max_length=4)
    plan: list[str] = Field(min_length=4, max_length=4)
    evidence: list[str] = Field(min_length=4, max_length=4)
    reflection: list[str] = Field(min_length=4, max_length=4)


class InquiryInput(BaseModel):
    model_config = ConfigDict(extra='forbid')
    courseId: str = Field(min_length=1, max_length=128)
    title: str = Field(min_length=1, max_length=200)
    revision: int = Field(ge=1, strict=True)
    responses: Responses


def normalize(value):
    return ''.join(value.split())


def serialize(value):
    return json.dumps(value, ensure_ascii=False, sort_keys=True)


def submit(db, student, task, data):
    responses = data.responses.model_dump()
    if not task.strip() or len(task)>128 or not data.title.strip() or any(
            len(text)>4000 for group in responses.values() for text in group):
        raise HTTPException(422, '标题和任务编号须有效，各项证据最多4000字')
    normalized = {key: [normalize(text) for text in group] for key, group in responses.items()}
    flat = [text for group in normalized.values() for text in group]
    if not any(flat):
        raise HTTPException(422, '请至少填写一项探究过程证据')
    scores = {key: sum(len(text)>=MIN_CHARS and flat.count(text)==1 for text in group)
              for key, group in normalized.items()}
    digest = hashlib.sha256(serialize(normalized).encode()).hexdigest()
    with db.transaction() as c:
        if not c.execute("""SELECT 1 FROM course_memberships m JOIN courses co USING(course_id)
                WHERE student_id=? AND course_id=? AND m.status='active' AND co.status='published'""",
                (student, data.courseId)).fetchone():
            raise HTTPException(403, '请为当前已加入、已发布的课程提交探究记录')
        old = c.execute('''SELECT * FROM student_inquiry_submissions WHERE student_id=? AND task_id=?
            ORDER BY revision DESC LIMIT 1''', (student, task)).fetchone()
        if old and old['revision']==data.revision and old['content_hash']==digest and (
                old['title'], old['course_id'])==(data.title, data.courseId):
            return dict(taskId=task, revision=old['revision'], scores=json.loads(old['scores_json']),
                        submittedAt=old['submitted_at'])
        if old and old['course_id']!=data.courseId:
            raise HTTPException(409, '同一探究任务所属课程不可更换')
        if data.revision != (old['revision']+1 if old else 1):
            raise HTTPException(409, '记录版本已变化，请重新读取后提交')
        if c.execute('SELECT 1 FROM student_inquiry_submissions WHERE student_id=? AND content_hash=?',
                     (student, digest)).fetchone():
            raise HTTPException(409, '已有相同内容的探究记录，请补充新的探究证据')
        stamp = utc_now()
        c.execute('INSERT INTO student_inquiry_submissions VALUES (?,?,?,?,?,?,?,?,?)',
            (student, task, data.revision, data.courseId, data.title, serialize(responses), serialize(scores), digest, stamp))
    return dict(taskId=task, revision=data.revision, scores=scores, submittedAt=stamp)


def catalog(db, student):
    with db.connection() as c:
        courses = [dict(row) for row in c.execute("""SELECT co.course_id AS courseId,co.name AS title
            FROM course_memberships m JOIN courses co USING(course_id)
            WHERE m.student_id=? AND m.status='active' AND co.status='published' ORDER BY co.name""", (student,))]
        rows = c.execute('''SELECT * FROM student_inquiry_submissions a WHERE student_id=?
            AND revision=(SELECT max(revision) FROM student_inquiry_submissions b
                WHERE b.student_id=a.student_id AND b.task_id=a.task_id) ORDER BY submitted_at DESC''', (student,))
        tasks = [dict(taskId=row['task_id'], revision=row['revision'], courseId=row['course_id'],
                      title=row['title'], responses=json.loads(row['responses_json']),
                      submittedAt=row['submitted_at']) for row in rows]
    return dict(courses=courses, tasks=tasks, rubric=RUBRIC, minimumCharacters=MIN_CHARS)
