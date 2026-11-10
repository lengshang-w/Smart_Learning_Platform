"""B implements this internal adapter; browser context is never a verified binding."""


class TeachingGateway:
    enabled = False

    def validate_membership(self, connection, student_id, course_id, context=None):
        """Implemented by the real course gateway; no course access exists when disabled."""
        return None

    def get_progress_context(self, course_id, connection=None):
        return {'roster': self.get_roster(course_id), 'required': self.get_required_items(course_id),
                'courseStatus': None, 'courseVersion': None, 'excludedRequiredCount': 0}

    def get_binding(self, course_id, chapter_id, section_id, video_id):
        """Return canonical {course_id,chapter_id,section_id,...titles} for a published binding, or None."""
        return None

    def get_roster(self, course_id):
        """None = unavailable. Otherwise a list of student IDs, including an empty configured roster."""
        return None

    def get_required_items(self, course_id):
        """None = unavailable; list of {kind:'video',video_id,section_id} when available."""
        return None

    def get_points(self, video_id, course_id=None):
        """Legacy B mapping API. A learning evidence reads C's formal publication instead."""
        return []
