"""B implements this internal adapter; browser context is never a verified binding."""


class TeachingGateway:
    enabled = False

    def get_binding(self, course_id, week_id, section_id, video_id):
        """Return canonical {course_id,week_id,section_id,...titles} for a published binding, or None."""
        return None

    def get_roster(self, course_id):
        """None = unavailable. Otherwise a list of student IDs, including an empty configured roster."""
        return None

    def get_required_items(self, course_id):
        """None = unavailable; list of {kind:'video',video_id,section_id} when available."""
        return None

    def get_points(self, video_id, course_id=None):
        """Stable canonical [{id,name}], never inferred from C's free-text labels."""
        return []
