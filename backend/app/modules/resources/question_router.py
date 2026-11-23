"""Teacher-only question bank endpoints owned by C."""

from typing import Literal
from uuid import UUID

from fastapi import APIRouter, Depends, Query, Request
from pydantic import BaseModel, ConfigDict, Field

from ...core.auth import require_roles
from .questions import QuestionService


router = APIRouter(prefix='/api/resources/questions', tags=['questions'])
teacher = require_roles('teacher')


class QuestionOption(BaseModel):
    model_config = ConfigDict(extra='forbid')
    option_id: str = Field(alias='optionId')
    text: str


class QuestionCreate(BaseModel):
    model_config = ConfigDict(extra='forbid')
    category_id: str = Field(alias='categoryId')
    question_type: Literal['single_choice', 'multiple_choice'] = Field(alias='questionType')
    stem: str
    options: list[QuestionOption]
    correct_option_ids: list[str] = Field(alias='correctOptionIds')
    knowledge_point_ids: list[str] = Field(alias='knowledgePointIds')
    explanation: str | None = None
    confirmed: bool
    section_id: str | None = Field(default=None, alias='sectionId', min_length=1, max_length=128)
    course_id: str | None = Field(default=None, alias='courseId', min_length=1, max_length=128)
    quiz_id: str | None = Field(default=None, alias='quizId', min_length=1, max_length=128)
    max_score: float | None = Field(default=None, alias='maxScore', gt=0, lt=1e100, allow_inf_nan=False)
    question_id: UUID | None = Field(default=None, alias='questionId')


def service(request: Request):
    return QuestionService(request.app.state.database)


@router.get('')
def list_questions(request: Request, category_id: str = Query(alias='categoryId'),
                   question_type: str | None = Query(default=None, alias='questionType'),
                   point_id: str | None = Query(default=None, alias='pointId'),
                   question_id: str = Query(default='', alias='questionId'),
                   uploaded_by: str | None = Query(default=None, alias='uploadedBy'),
                   page: int = 1, page_size: int = Query(default=20, alias='pageSize'),
                   user=Depends(teacher)):
    return service(request).list(category_id, question_type=question_type, point_id=point_id,
                                 question_id=question_id, uploaded_by=uploaded_by,
                                 page=page, page_size=page_size)


@router.get('/{question_id}')
def question_detail(question_id: str, request: Request, user=Depends(teacher)):
    return service(request).get(question_id)


@router.post('', status_code=201)
def create_question(data: QuestionCreate, request: Request, user=Depends(teacher)):
    return service(request).create(data, user['id'])
