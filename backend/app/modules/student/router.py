import json
from fastapi import APIRouter, Depends, HTTPException, Query, Request
from ...core.auth import require_roles
from .models import SessionInput, EvidenceInput

router = APIRouter(tags=['student-learning'])
student = require_roles('student')
teacher = require_roles('teacher')


def service(request):
    return request.app.state.learning_service


def check_student(request, student_id):
    with service(request).db.connection() as c:
        if not c.execute("SELECT 1 FROM auth_users WHERE id=? AND role='student'", (student_id,)).fetchone():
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
    return service(request).start(user['id'], data)


@router.post('/api/evidence', status_code=202)
def record(data: EvidenceInput, request: Request, user=Depends(student)):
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
    return portrait(request, student_id, snapshotId)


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
    return service(request).course_progress(courseId)


@router.get('/api/student/courses')
def courses(request: Request, user=Depends(student)):
    return request.app.state.teaching_service.student_courses()


@router.get('/api/student/courses/{course_id}/tree')
def course_tree(course_id: str, request: Request, user=Depends(student)):
    return request.app.state.teaching_service.student_tree(course_id)
