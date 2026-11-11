"""Request models for the teaching REST API. Browser camelCase in, snake_case DB out."""
from pydantic import BaseModel, ConfigDict, Field, model_validator


class Input(BaseModel):
    model_config = ConfigDict(extra='forbid', populate_by_name=False, str_strip_whitespace=True)


class CourseInput(Input):
    name: str = Field(min_length=1, max_length=128)
    category_id: str | None = Field(default=None, alias='categoryId', min_length=1, max_length=128)
    teacher: str | None = Field(default=None, max_length=128)  # legacy display name, ignored


class CoursePatch(Input):
    name: str | None = Field(default=None, min_length=1, max_length=128)
    category_id: str | None = Field(default=None, alias='categoryId', min_length=1, max_length=128)
    teacher: str | None = Field(default=None, max_length=128)  # legacy display name, ignored


class WeekInput(Input):
    title: str = Field(min_length=1, max_length=128)
    sort_order: int = Field(alias='sortOrder', strict=True, ge=1)


class WeekPatch(Input):
    title: str | None = Field(default=None, min_length=1, max_length=128)
    sort_order: int | None = Field(default=None, alias='sortOrder', strict=True, ge=1)


class SectionInput(Input):
    chapter_id: str | None = Field(None, alias='chapterId', min_length=1, max_length=128)
    week_id: str | None = Field(None, alias='weekId', min_length=1, max_length=128)

    @model_validator(mode='after')
    def chapter_context(self):
        if not (self.chapter_id or self.week_id) or (self.chapter_id and self.week_id and self.chapter_id != self.week_id):
            raise ValueError('需要一致的章编号')
        return self

    title: str = Field(min_length=1, max_length=128)
    sort_order: int = Field(alias='sortOrder', strict=True, ge=1)


class SectionPatch(Input):
    title: str | None = Field(default=None, min_length=1, max_length=128)
    sort_order: int | None = Field(default=None, alias='sortOrder', strict=True, ge=1)


class VideoBindingInput(Input):
    video_ids: list[str] = Field(alias='videoIds', max_length=200)
    required_video_ids: list[str] = Field(default_factory=list, alias='requiredVideoIds', max_length=200)


class RequiredItemsInput(Input):
    required_video_ids: list[str] = Field(alias='requiredVideoIds', max_length=200)


class RosterInput(Input):
    student_ids: list[str] = Field(alias='studentIds', max_length=5000)


class PointSpec(Input):
    name: str = Field(min_length=1, max_length=128)
    sort_order: int = Field(alias='sortOrder', strict=True, ge=1)


class PointsInput(Input):
    points: list[PointSpec] = Field(max_length=1000)


class VideoPointsInput(Input):
    course_id: str = Field(alias='courseId', min_length=1, max_length=128)
    point_ids: list[str] = Field(alias='pointIds', max_length=1000)


class PointCreate(Input):
    name: str = Field(min_length=1, max_length=128)


class CategoryCreate(Input):
    name: str = Field(min_length=1, max_length=128)


class KnowledgeSetCreate(Input):
    name: str = Field(min_length=1, max_length=128)
