-- Independent revision of the course knowledge vocabulary (no mapping revision).
ALTER TABLE courses ADD COLUMN knowledge_revision INTEGER NOT NULL DEFAULT 0 CHECK(knowledge_revision >= 0);
UPDATE courses SET knowledge_revision=1 WHERE EXISTS (SELECT 1 FROM knowledge_points p WHERE p.course_id=courses.course_id);
