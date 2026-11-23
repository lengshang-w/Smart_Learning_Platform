"""Teacher-facing REST API for course organization and resource binding."""
from fastapi import APIRouter, Depends, Request, Query

from ...core.auth import require_roles
from .models import (CourseInput, CoursePatch, ChapterInput, ChapterPatch, SectionInput, SectionPatch,
                     VideoBindingInput, RequiredItemsInput, RosterInput, PointsInput, PointCreate,
                     CategoryCreate, KnowledgeSetCreate, QuizAppendInput, QuizItemInput)

router = APIRouter(prefix='/api/teacher', tags=['teaching'])
teacher = require_roles('teacher')
from .tasks import TaskService,TaskInput
from .stage_goals import CourseGoalService, CourseGoalInput
from fastapi import HTTPException

@router.get('/courses/{course_id}/stage-goals')
def course_stage_goals(course_id: str, request: Request, user=Depends(teacher)):
    return CourseGoalService(request.app.state.database).list(course_id, user['id'])


@router.put('/courses/{course_id}/stage-goals/{goal_id}')
def save_stage_goal(course_id: str, goal_id: str, data: CourseGoalInput, request: Request, user=Depends(teacher)):
    return CourseGoalService(request.app.state.database).save(course_id, user['id'], goal_id, data)


@router.get('/courses/{course_id}/stage-goals/{goal_id}/students')
def stage_goal_students(course_id: str, goal_id: str, request: Request,
                        page: int = Query(1, ge=1), pageSize: int = Query(20, ge=1, le=100), user=Depends(teacher)):
    goals = CourseGoalService(request.app.state.database).list(course_id, user['id'])['items']
    goal = next((g for g in goals if g['goalId']==goal_id), None)
    if not goal:
        raise HTTPException(404, '目标不存在')
    with request.app.state.database.connection() as c:
        rows = c.execute("SELECT u.user_id,u.name FROM course_memberships m JOIN users u ON u.user_id=m.student_id WHERE m.course_id=? AND m.status='active' AND u.role='student' ORDER BY u.user_id", (course_id,)).fetchall()
    items = []
    for row in rows[(page-1)*pageSize:page*pageSize]:
        plan = request.app.state.pathway_service.current(row['user_id'])
        progress = next((g for g in plan['weeklyGoals']['items'] if g.get('goalId')=='teacher:'+goal_id), None)
        items.append(dict(studentId=row['user_id'], name=row['name'], progress=progress))
    return dict(items=items,total=len(rows),page=page,pageSize=pageSize,goal=goal)


@router.get('/courses/{course_id}/tasks')
def course_tasks(course_id: str,request: Request,user=Depends(teacher)):
    return TaskService(request.app.state.database).list(course_id,user['id'])

@router.post('/courses/{course_id}/tasks')
def save_course_task(course_id: str,data: TaskInput,request: Request,user=Depends(teacher)):
    return TaskService(request.app.state.database).save(course_id,user['id'],data)


def service(request: Request):
    return request.app.state.teaching_service


@router.get('/sections/{section_id}/quiz')
def section_quiz(section_id: str, request: Request, user=Depends(teacher)):
    return request.app.state.quiz_service.view(section_id, user['id'])


@router.get('/sections/{section_id}/quiz/questions')
def quiz_questions(section_id: str, request: Request, keyword: str = Query(default='', max_length=200),
                   page: int = Query(default=1, ge=1), pageSize: int = Query(default=20, ge=1, le=50), withinScope: bool = True, user=Depends(teacher)):
    return request.app.state.quiz_service.candidates(section_id, user['id'], keyword, page, pageSize, withinScope)


@router.post('/sections/{section_id}/quiz/items', status_code=201)
def append_quiz_items(section_id: str, data: QuizAppendInput, request: Request, user=Depends(teacher)):
    return request.app.state.quiz_service.append(section_id, user['id'], data.items)


@router.patch('/sections/{section_id}/quiz/items/{question_id}')
def update_quiz_item(section_id: str, question_id: str, data: QuizItemInput, request: Request, user=Depends(teacher)):
    if data.question_id != question_id:
        from .errors import TeachingError
        raise TeachingError('QUESTION_ID_MISMATCH', '题目标识不一致', 422)
    return request.app.state.quiz_service.update_item(section_id, user['id'], question_id, data.max_score)


@router.delete('/sections/{section_id}/quiz/items/{question_id}')
def remove_quiz_item(section_id: str, question_id: str, request: Request, user=Depends(teacher)):
    return request.app.state.quiz_service.update_item(section_id, user['id'], question_id)


@router.get('/course-categories')
def list_categories(request: Request, user=Depends(teacher)):
    return {'items': service(request).list_categories(user['id'])}


@router.post('/course-categories', status_code=201)
def create_category(data: CategoryCreate, request: Request, user=Depends(teacher)):
    return service(request).create_category(data.name, user['id'])


@router.get('/course-categories/{category_id}')
def category_detail(category_id: str, request: Request, user=Depends(teacher)):
    return service(request).category_detail(category_id, user['id'])


@router.post('/course-categories/{category_id}/knowledge-set', status_code=201)
def create_knowledge_set(category_id: str, data: KnowledgeSetCreate, request: Request, user=Depends(teacher)):
    return service(request).create_knowledge_set(category_id, data.name, user['id'])


@router.post('/course-categories/{category_id}/knowledge-set/points', status_code=201)
def append_category_point(category_id: str, data: PointCreate, request: Request, user=Depends(teacher)):
    return service(request).add_category_point(category_id, data.name, user['id'])


@router.get('/courses')
def list_courses(request: Request, user=Depends(teacher)):
    return {'items': service(request).list_courses(user['id'])}


@router.post('/courses', status_code=201)
def create_course(data: CourseInput, request: Request, user=Depends(teacher)):
    return service(request).create_course(data, user['id'])


@router.get('/courses/{course_id}/tree')
def course_tree(course_id: str, request: Request, user=Depends(teacher)):
    return service(request).get_course_tree(course_id, user['id'])


@router.patch('/courses/{course_id}')
def update_course(course_id: str, data: CoursePatch, request: Request, user=Depends(teacher)):
    return service(request).update_course(course_id, data, user['id'])


@router.post('/courses/{course_id}/chapters', status_code=201)
def create_chapter(course_id: str, data: ChapterInput, request: Request, user=Depends(teacher)):
    return service(request).create_chapter(course_id, data, user['id'])


@router.patch('/chapters/{chapter_id}')
def update_chapter(chapter_id: str, data: ChapterPatch, request: Request, user=Depends(teacher)):
    return service(request).update_chapter(chapter_id, data, user['id'])


@router.post('/courses/{course_id}/sections', status_code=201)
def create_section(course_id: str, data: SectionInput, request: Request, user=Depends(teacher)):
    return service(request).create_section(course_id, data, user['id'])


@router.patch('/sections/{section_id}')
def update_section(section_id: str, data: SectionPatch, request: Request, user=Depends(teacher)):
    return service(request).update_section(section_id, data, user['id'])


@router.put('/sections/{section_id}/videos')
def bind_videos(section_id: str, data: VideoBindingInput, request: Request, user=Depends(teacher)):
    return service(request).bind_videos(section_id, data.video_ids, data.required_video_ids, user['id'])


@router.put('/sections/{section_id}/required-items')
def set_required_items(section_id: str, data: RequiredItemsInput, request: Request, user=Depends(teacher)):
    return service(request).set_required_items(section_id, data.required_video_ids, user['id'])


@router.post('/sections/{section_id}/publish')
def publish(section_id: str, request: Request, user=Depends(teacher)):
    """Legacy alias: sections have no independent publish state; publishes the owning course."""
    return service(request).publish_section_course(section_id, user['id'])


@router.post('/sections/{section_id}/unpublish')
def unpublish(section_id: str, request: Request, user=Depends(teacher)):
    """Legacy alias: sections have no independent publish state; unpublishes the owning course."""
    return service(request).unpublish_section_course(section_id, user['id'])


@router.put('/courses/{course_id}/roster')
def set_roster(course_id: str, data: RosterInput, request: Request, user=Depends(teacher)):
    return service(request).set_roster(course_id, data.student_ids, user['id'])


@router.get('/courses/{course_id}/roster')
def roster(course_id: str, request: Request, user=Depends(teacher)):
    return service(request).roster_detail(course_id, user['id'])


@router.get('/courses/{course_id}/points')
def points(course_id: str, request: Request, user=Depends(teacher)):
    return service(request).list_points(course_id, user['id'])


@router.put('/courses/{course_id}/points')
def set_points(course_id: str, data: PointsInput, request: Request, user=Depends(teacher)):
    return service(request).set_points(course_id, data.points, user['id'])


@router.post('/courses/{course_id}/publish')
def publish_course(course_id: str, request: Request, user=Depends(teacher)):
    return service(request).publish_course(course_id, user['id'])


@router.post('/courses/{course_id}/unpublish')
def unpublish_course(course_id: str, request: Request, user=Depends(teacher)):
    return service(request).unpublish_course(course_id, user['id'])


@router.post('/courses/{course_id}/points', status_code=201)
def add_point(course_id: str, data: PointCreate, request: Request, user=Depends(teacher)):
    return service(request).add_point(course_id, data.name, user['id'])


@router.get('/videos/{video_id}/points')
def video_points(video_id: str, request: Request, courseId: str = Query(min_length=1, max_length=128), user=Depends(teacher)):
    return service(request).video_points(video_id, courseId, user['id'])
