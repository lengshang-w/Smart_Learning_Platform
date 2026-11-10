"""A-facing adapter: implements the TeachingGateway contract backed by TeachingService."""
from ..student.contracts import TeachingGateway


class CourseTeachingGateway(TeachingGateway):
    enabled = True

    def __init__(self, service):
        self.service = service

    def get_binding(self, course_id, chapter_id, section_id, video_id):
        return self.service.get_binding(course_id, chapter_id, section_id, video_id)

    def validate_membership(self, connection, student_id, course_id, context=None):
        from .membership import require_active
        return require_active(connection,course_id,student_id,context)

    def get_roster(self, course_id):
        return self.service.roster(course_id)

    def get_required_items(self, course_id):
        return self.service.required_items(course_id)

    def get_progress_context(self, course_id, connection=None):
        return self.service.progress_context(course_id, connection)

    def get_points(self, video_id, course_id=None):
        return self.service.points_for_video(video_id, course_id)
