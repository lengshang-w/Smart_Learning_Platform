from typing import Literal
from pydantic import BaseModel, ConfigDict, Field, model_validator


class Input(BaseModel):
    model_config = ConfigDict(extra='forbid', populate_by_name=False)


class SessionInput(Input):
    request_key: str = Field(alias='requestKey', min_length=1, max_length=128)
    video_id: str = Field(alias='videoId', min_length=1, max_length=256)
    segment_id: str | None = Field(None, alias='segmentId', max_length=256)
    source: Literal['direct', 'course', 'assistant', 'resource', 'path'] = 'direct'
    course_id: str | None = Field(None, alias='courseId', max_length=128)
    week_id: str | None = Field(None, alias='weekId', max_length=128)
    chapter_id: str | None = Field(None, alias='chapterId', max_length=128)
    section_id: str | None = Field(None, alias='sectionId', max_length=128)

    @model_validator(mode='after')
    def consistent_chapter(self):
        if self.week_id and self.chapter_id and self.week_id != self.chapter_id:
            raise ValueError('chapterId 与旧 weekId 不一致')
        return self


class ActiveRange(Input):
    start_offset_ms: int = Field(alias='startOffsetMs', strict=True, ge=0)
    end_offset_ms: int = Field(alias='endOffsetMs', strict=True, ge=0)
    from_position_ms: int = Field(alias='fromPositionMs', strict=True, ge=0)
    to_position_ms: int = Field(alias='toPositionMs', strict=True, ge=0)


class EvidenceInput(Input):
    event_id: str = Field(alias='eventId', min_length=1, max_length=128)
    session_id: str = Field(alias='sessionId', min_length=1, max_length=128)
    sequence: int = Field(strict=True, ge=1)
    kind: Literal['heartbeat', 'checkpoint', 'complete']
    offset_ms: int = Field(alias='offsetMs', strict=True, ge=0)
    position_ms: int = Field(alias='positionMs', strict=True, ge=0)
    active_ranges: list[ActiveRange] = Field(default_factory=list, alias='activeRanges', max_length=90)
