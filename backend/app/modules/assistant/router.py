from fastapi import APIRouter, Depends, HTTPException, Request
from pydantic import BaseModel, ConfigDict, Field
from typing import Literal

from ...core.auth import require_roles
from .service import AssistantError

router = APIRouter(prefix='/api/assistant', tags=['assistant'])
student = require_roles('student')


class Message(BaseModel):
    model_config = ConfigDict(extra='forbid', str_strip_whitespace=True)
    role: Literal['user', 'assistant']
    content: str = Field(min_length=1, max_length=6000)


class AskInput(BaseModel):
    model_config = ConfigDict(extra='forbid', str_strip_whitespace=True)
    question: str = Field(min_length=1, max_length=6000)
    history: list[Message] = Field(default_factory=list, max_length=20)


@router.get('/status')
def status(request: Request, user=Depends(student)):
    return request.app.state.assistant_service.status()


@router.post('/ask')
def ask(data: AskInput, request: Request, user=Depends(student)):
    try:
        return request.app.state.assistant_service.ask(data.question, [m.model_dump() for m in data.history])
    except AssistantError as error:
        raise HTTPException(error.status, error.message) from error
