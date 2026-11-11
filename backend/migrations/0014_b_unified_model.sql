-- B: align the course-organization tables with the unified data model v1 (2026-11-06).
-- course_categories / knowledge_points are intentionally left unchanged.
-- Implemented with in-place ALTERs (no table drop/rename) so A's learning-session foreign keys
-- and the legacy migration path stay valid.
--
-- courses: + teacher_id / published_arrangement_hash / published_at; drop legacy teacher.
--          courses.knowledge_revision is kept as the legacy course-scope vocabulary counter;
--          category-scope revision lives on course_categories.
-- sections: published_version -> revision; drop independent status (learnable state derives from
--           the owning course). sections.course_id is kept as a denormalized, FK-guarded column.
-- course_memberships: updated_by -> operated_by (updated_at/revision kept for concurrency).
-- course_join_requests: created_at/reviewed_by/reviewed_at -> requested_at/handled_by/handled_at.

ALTER TABLE courses ADD COLUMN teacher_id TEXT;
UPDATE courses SET teacher_id=(
    SELECT u.user_id FROM users u WHERE u.role='teacher' AND u.name=courses.teacher LIMIT 1)
WHERE teacher IS NOT NULL;
ALTER TABLE courses ADD COLUMN published_arrangement_hash TEXT;
ALTER TABLE courses ADD COLUMN published_at TEXT;
UPDATE courses SET status='draft' WHERE status='closed';
ALTER TABLE courses DROP COLUMN teacher;

DROP VIEW IF EXISTS teaching_sections;
ALTER TABLE sections RENAME COLUMN published_version TO revision;
ALTER TABLE sections DROP COLUMN status;

ALTER TABLE course_memberships RENAME COLUMN updated_by TO operated_by;

ALTER TABLE course_join_requests RENAME COLUMN created_at TO requested_at;
ALTER TABLE course_join_requests RENAME COLUMN reviewed_by TO handled_by;
ALTER TABLE course_join_requests RENAME COLUMN reviewed_at TO handled_at;

CREATE VIEW teaching_sections AS
SELECT s.*, co.status AS course_status,
       (SELECT json_group_array(video_id) FROM (SELECT video_id FROM section_videos v WHERE v.section_id=s.section_id ORDER BY sort_order)) AS video_ids_json,
       (SELECT json_group_array(video_id) FROM (SELECT video_id FROM section_videos v WHERE v.section_id=s.section_id AND is_required=1 ORDER BY sort_order)) AS required_video_ids_json
FROM sections s JOIN courses co ON co.course_id=s.course_id;