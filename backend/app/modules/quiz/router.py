"""REST API for questions, section quizzes and attempts."""
from fastapi import APIRouter, Depends, Request

from ...core.auth import require_roles
from .models import QuestionCreate, QuizInput, AttemptSubmit

router = APIRouter(tags=['quiz'])
teacher = require_roles('teacher')
student = require_roles('student')


def service(request: Request):
    return request.app.state.quiz_service


@router.post('/api/teacher/quiz/questions', status_code=201)
def create_question(data: QuestionCreate, request: Request, user=Depends(teacher)):
    return service(request).create_question(data, user['id'])


@router.get('/api/teacher/quiz/questions')
def list_questions(categoryId: str, request: Request, user=Depends(teacher)):
    return {'items': service(request).list_questions(categoryId)}


@router.get('/api/teacher/quiz/questions/{question_id}')
def get_question(question_id: str, request: Request, user=Depends(teacher)):
    return service(request).get_question(question_id)


@router.put('/api/teacher/sections/{section_id}/quiz')
def set_quiz(section_id: str, data: QuizInput, request: Request, user=Depends(teacher)):
    return service(request).set_quiz(section_id, data, user['id'])


@router.get('/api/teacher/sections/{section_id}/quiz')
def get_quiz(section_id: str, request: Request, user=Depends(teacher)):
    return service(request).get_quiz(section_id)


@router.get('/api/teacher/courses/{course_id}/quizzes')
def list_quizzes(course_id: str, request: Request, user=Depends(teacher)):
    return {'items': service(request).list_quizzes(course_id)}


@router.post('/api/student/quizzes/{quiz_id}/attempts', status_code=201)
def start_attempt(quiz_id: str, request: Request, user=Depends(student)):
    return service(request).start_attempt(user['id'], quiz_id)


@router.post('/api/student/quizzes/{quiz_id}/submit')
def submit_attempt(quiz_id: str, data: AttemptSubmit, request: Request, user=Depends(student)):
    return service(request).submit_attempt(user['id'], quiz_id, data)


@router.get('/api/student/quizzes/{quiz_id}/latest')
def latest_attempt(quiz_id: str, request: Request, user=Depends(student)):
    latest = service(request).latest_attempts(quiz_id, {user['id']})
    return latest.get(user['id'])
