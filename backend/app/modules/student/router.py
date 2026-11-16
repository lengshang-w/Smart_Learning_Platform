import json
from fastapi import APIRouter, Depends, HTTPException, Query, Request
from ...core.auth import require_roles
from .models import SessionInput, EvidenceInput
from pydantic import BaseModel, ConfigDict, Field
from typing import Literal
from .enrollment import EnrollmentService
from .quizzes import StudentQuizService


class QuizStartInput(BaseModel):
    model_config = ConfigDict(extra='forbid')
    requestKey: str = Field(min_length=1,max_length=128)


class QuizAnswerInput(BaseModel):
    model_config = ConfigDict(extra='forbid')
    questionId: str = Field(min_length=1,max_length=128)
    selectedOptionIds: list[str] = Field(max_length=12)


class QuizWriteInput(BaseModel):
    model_config = ConfigDict(extra='forbid')
    revision: int = Field(ge=1,strict=True)
    answers: list[QuizAnswerInput] = Field(max_length=1000)


class JoinDecision(BaseModel):
    model_config = ConfigDict(extra='forbid')
    decision: Literal['approved', 'rejected']


class TargetInput(BaseModel):
    model_config = ConfigDict(extra='forbid')
    minutes: int = Field(ge=1, le=1440, strict=True)


class MembershipVersion(BaseModel):
    model_config = ConfigDict(extra='forbid')
    revision: int = Field(ge=1, strict=True)


class MemberInput(BaseModel):
    model_config = ConfigDict(extra='forbid')
    studentId: str = Field(min_length=1,max_length=128)
    revision: int | None = Field(None,ge=1,strict=True)


def enrollment(request):
    return EnrollmentService(request.app.state.teaching_service.db, request.app.state.teaching_service)

router = APIRouter(tags=['student-learning'])
student = require_roles('student')
teacher = require_roles('teacher')


def quizzes(request):
    return StudentQuizService(request.app.state.database)


@router.get('/api/student/courses/{course_id}/quizzes')
def course_quizzes(course_id: str, request: Request, user=Depends(student)):
    return quizzes(request).catalog(user['id'],course_id)


@router.post('/api/student/quizzes/{quiz_id}/attempts')
def begin_quiz(quiz_id: str, data: QuizStartInput, request: Request, user=Depends(student)):
    return quizzes(request).start(user['id'],quiz_id,data.requestKey)


@router.get('/api/student/quiz-attempts/{attempt_id}')
def read_quiz(attempt_id: str, request: Request, user=Depends(student)):
    return quizzes(request).get(user['id'],attempt_id)


@router.put('/api/student/quiz-attempts/{attempt_id}/answers')
def save_quiz(attempt_id: str, data: QuizWriteInput, request: Request, user=Depends(student)):
    return quizzes(request).write(user['id'],attempt_id,data)


@router.post('/api/student/quiz-attempts/{attempt_id}/submit')
def submit_quiz(attempt_id: str, data: QuizWriteInput, request: Request, user=Depends(student)):
    return quizzes(request).write(user['id'],attempt_id,data,submit=True)


class PathTaskInput(BaseModel):
    model_config = ConfigDict(extra='forbid')
    taskKey: str = Field(min_length=1,max_length=256)
    checked: bool = Field(strict=True)
    revision: int = Field(ge=1,strict=True)


@router.get('/api/student/learning-path')
def learning_path(request: Request, user=Depends(student)):
    return request.app.state.pathway_service.current(user['id'])


@router.post('/api/student/learning-path/refresh')
def refresh_learning_path(request: Request, user=Depends(student)):
    return request.app.state.pathway_service.current(user['id'],force=True)


@router.post('/api/student/learning-path/tasks')
def check_path_task(data: PathTaskInput, request: Request, user=Depends(student)):
    return request.app.state.pathway_service.current(user['id'],toggle=data)


def service(request):
    return request.app.state.learning_service


def check_student(request, student_id):
    with service(request).db.connection() as c:
        if not c.execute("SELECT 1 FROM users WHERE user_id=? AND role='student'", (student_id,)).fetchone():
            raise HTTPException(404, '学生不存在')


def portrait(request, student_id, snapshot_id=None):
    if not snapshot_id:
        return service(request).portrait(student_id)
    with service(request).db.connection() as c:
        row = c.execute('SELECT content_json FROM student_portrait_snapshots WHERE student_id=? AND snapshot_id=?', (student_id, snapshot_id)).fetchone()
    if not row:
        raise HTTPException(404, '画像版本不存在')
    return json.loads(row[0])


def history(request, student_id):
    with service(request).db.connection() as c:
        return {'items': [dict(r) for r in c.execute('''SELECT snapshot_id AS snapshotId,version,computed_at AS computedAt
            FROM student_portrait_snapshots WHERE student_id=? ORDER BY version DESC LIMIT 50''', (student_id,))]}


@router.post('/api/student/learning-sessions')
def start(data: SessionInput, request: Request, user=Depends(student)):
    if data.source == 'course':
        enrollment(request).require_member(user['id'], data.course_id)
    return service(request).start(user['id'], data)


@router.post('/api/evidence', status_code=202)
def record(data: EvidenceInput, request: Request, user=Depends(student)):
    with service(request).db.connection() as c:
        old = c.execute('SELECT 1 FROM learning_events WHERE event_id=?', (data.event_id,)).fetchone()
        session = c.execute('SELECT source,course_id FROM learning_sessions WHERE session_id=? AND student_id=?', (data.session_id,user['id'])).fetchone()
    if not old and session and session['source'] == 'course':
        enrollment(request).require_member(user['id'],session['course_id'])
    return service(request).record(user['id'], data)


@router.get('/api/student/progress/{video_id}')
def progress(video_id: str, request: Request, user=Depends(student)):
    return {'progress': service(request).progress(user['id'], video_id)}


@router.get('/api/student/home')
def home(request: Request, user=Depends(student)):
    return service(request).home(user['id'])


@router.get('/api/student/student-twin')
def own_portrait(request: Request, snapshotId: str | None = None, user=Depends(student)):
    return portrait(request, user['id'], snapshotId)


@router.get('/api/student/portrait-history')
def own_history(request: Request, user=Depends(student)):
    return history(request, user['id'])


@router.get('/api/student/evidence')
def own_evidence(request: Request, page: int = Query(1, ge=1), pageSize: int = Query(20, ge=1, le=100), user=Depends(student)):
    return service(request).evidence(user['id'], page, pageSize)


@router.get('/api/student/evidence/{event_id}')
def own_detail(event_id: str, request: Request, user=Depends(student)):
    return service(request).evidence(user['id'], event_id=event_id)['items'][0]


@router.get('/api/teacher/students')
def students(request: Request, page: int = Query(1, ge=1), pageSize: int = Query(20, ge=1, le=100), user=Depends(teacher)):
    return service(request).students(page, pageSize)


@router.get('/api/teacher/students/{student_id}/portrait')
def student_portrait(student_id: str, request: Request, snapshotId: str | None = None, user=Depends(teacher)):
    check_student(request, student_id)
    result=portrait(request, student_id, snapshotId)
    # Personal snapshots contain cross-course history. Teacher quiz data is course-scoped below.
    result.pop('quizSummary',None)
    result['weaknesses']=[]
    for axis in result['radar']:
        if axis['key']=='quiz':axis.update(ready=False,value=None,status='unavailable',evidenceRefs=[],evidenceCount=0,reason='请通过本人课程的测验学情接口查看')
    return result


@router.get('/api/teacher/students/{student_id}/portrait-history')
def student_history(student_id: str, request: Request, user=Depends(teacher)):
    check_student(request, student_id)
    return history(request, student_id)


@router.get('/api/teacher/students/{student_id}/evidence')
def student_evidence(student_id: str, request: Request, page: int = Query(1, ge=1), pageSize: int = Query(20, ge=1, le=100), user=Depends(teacher)):
    check_student(request, student_id)
    return service(request).evidence(student_id, page, pageSize)


@router.get('/api/teacher/students/{student_id}/evidence/{event_id}')
def student_detail(student_id: str, event_id: str, request: Request, user=Depends(teacher)):
    check_student(request, student_id)
    return service(request).evidence(student_id, event_id=event_id)['items'][0]


@router.get('/api/teacher/course-progress')
def course_progress(request: Request, courseId: str = Query(min_length=1, max_length=128), user=Depends(teacher)):
    from .quiz_analytics import course_report
    quiz=course_report(request.app.state.database,courseId,teacher=user['id'])
    result=service(request).course_progress(courseId)
    result.update(quiz=quiz['quiz'],quizLearning=quiz)
    for key,idkey in [('chapters','chapterId'),('sections','sectionId'),('items','studentId')]:
        lookup={r[idkey]:r['quiz'] for r in quiz['students' if key=='items' else key]}
        for row in result.get(key,[]):
            if row[idkey] in lookup:row['quiz']=lookup[row[idkey]]
    return result


@router.get('/api/teacher/courses/{course_id}/quiz-learning')
def quiz_learning(course_id: str, request: Request, chapterId: str | None = None, sectionId: str | None = None,
                  studentId: str | None = None, user=Depends(teacher)):
    from .quiz_analytics import course_report
    return course_report(request.app.state.database,course_id,teacher=user['id'],student=studentId,chapter=chapterId,section=sectionId)


@router.get('/api/student/courses')
def courses(request: Request, user=Depends(student)):
    return {'items': [c for c in enrollment(request).catalog(user['id'])['items'] if c['membership'] == 'joined']}


@router.get('/api/student/courses/{course_id}/tree')
def course_tree(course_id: str, request: Request, user=Depends(student)):
    enrollment(request).require_member(user['id'], course_id)
    return request.app.state.teaching_service.student_tree(course_id)


@router.get('/api/student/course-catalog')
def course_catalog(request: Request, user=Depends(student)):
    return enrollment(request).catalog(user['id'])


@router.post('/api/student/courses/{course_id}/join-requests')
def apply_course(course_id: str, request: Request, user=Depends(student)):
    return enrollment(request).apply(user['id'], course_id)


@router.get('/api/teacher/courses/{course_id}/join-requests')
def join_requests(course_id: str, request: Request, user=Depends(teacher)):
    return enrollment(request).requests(course_id, user['id'])


@router.post('/api/teacher/courses/{course_id}/join-requests/{request_id}')
def review_join(course_id: str, request_id: str, data: JoinDecision, request: Request, user=Depends(teacher)):
    return enrollment(request).review(course_id, request_id, data.decision, user['id'])


@router.get('/api/student/learning-target')
def learning_target(request: Request, user=Depends(student)):
    return request.app.state.learning_plan_service.targets(user['id'])


@router.post('/api/student/courses/{course_id}/join-requests/{rid}/cancel')
def cancel_join(course_id: str, rid: str, request: Request, user=Depends(student)):
    return enrollment(request).cancel(user['id'],course_id,rid)


@router.post('/api/student/courses/{course_id}/leave')
def leave_course(course_id: str, data: MembershipVersion, request: Request, user=Depends(student)):
    return enrollment(request).leave(user['id'],course_id,data.revision)


@router.get('/api/teacher/courses/{course_id}/members')
def course_members(course_id: str, request: Request, user=Depends(teacher)):
    return enrollment(request).members(course_id, user['id'])


@router.post('/api/teacher/courses/{course_id}/members')
def add_member(course_id: str, data: MemberInput, request: Request, user=Depends(teacher)):
    return enrollment(request).add(course_id,data.studentId,user['id'],data.revision)


@router.post('/api/teacher/courses/{course_id}/members/{student_id}/remove')
def remove_member(course_id: str, student_id: str, data: MembershipVersion, request: Request, user=Depends(teacher)):
    return enrollment(request).remove(course_id,student_id,user['id'],data.revision)


@router.post('/api/student/learning-target')
def set_learning_target(data: TargetInput, request: Request, user=Depends(student)):
    return request.app.state.learning_plan_service.set_target(user['id'],data.minutes)


@router.get('/api/student/courses/{course_id}/progress')
def own_course_progress(course_id: str, request: Request, user=Depends(student)):
    enrollment(request).require_member(user['id'],course_id)
    summary = service(request).course_progress(course_id, user['id'])
    item = next((i for i in summary['items'] if i['studentId'] == user['id']), None)
    if item is None:
        raise HTTPException(403, '课程名单已变化，请刷新后重试')
    return {**item, **{key: summary[key] for key in ('courseStatus','courseVersion','scopeRevision','computedAt','ruleVersion','excludedRequiredCount')}}
