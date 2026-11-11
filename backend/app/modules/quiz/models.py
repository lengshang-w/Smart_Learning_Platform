"""Request models for the quiz REST API."""
from pydantic import BaseModel, ConfigDict, Field


class Input(BaseModel):
    model_config = ConfigDict(extra='forbid', populate_by_name=False, str_strip_whitespace=True)


class QuestionCreate(Input):
    category_id: str = Field(alias='categoryId', min_length=1, max_length=128)
    question_type: str = Field(alias='questionType')
    stem: str = Field(min_length=1, max_length=4000)
    options: list[str] = Field(default_factory=list, max_length=20)
    answer: list[str] = Field(default_factory=list, max_length=20)
    explanation: str | None = Field(default=None, max_length=4000)
    point_ids: list[str] = Field(default_factory=list, alias='pointIds', max_length=20)


class QuizItemInput(Input):
    question_id: str = Field(alias='questionId', min_length=1, max_length=128)
    sort_order: int = Field(alias='sortOrder', strict=True, ge=1)
    max_score: float = Field(alias='maxScore', gt=0)


class QuizInput(Input):
    title: str = Field(min_length=1, max_length=128)
    items: list[QuizItemInput] = Field(min_length=1, max_length=100)
    retake_rule: dict = Field(default_factory=dict, alias='retakeRule')


class AnswerInput(Input):
    question_id: str = Field(alias='questionId', min_length=1, max_length=128)
    answer: list[str] = Field(default_factory=list, max_length=20)


class AttemptSubmit(Input):
    answers: list[AnswerInput] = Field(min_length=1, max_length=100)
    request_key: str | None = Field(default=None, alias='requestKey', max_length=128)
