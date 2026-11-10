-- Keep B's existing roster as the membership source until the unified model migration.
CREATE TABLE course_join_requests (
 request_id TEXT PRIMARY KEY NOT NULL,
 course_id TEXT NOT NULL REFERENCES courses(course_id),
 student_id TEXT NOT NULL REFERENCES auth_users(id),
 status TEXT NOT NULL CHECK(status IN ('pending','approved','rejected')),
 created_at TEXT NOT NULL,
 reviewed_at TEXT,
 reviewed_by TEXT REFERENCES auth_users(id)
) STRICT;
CREATE UNIQUE INDEX join_one_pending ON course_join_requests(course_id,student_id) WHERE status='pending';
CREATE TABLE student_learning_targets (
 target_id TEXT PRIMARY KEY NOT NULL,
 student_id TEXT NOT NULL REFERENCES auth_users(id),
 effective_date TEXT NOT NULL,
 minutes INTEGER NOT NULL CHECK(minutes BETWEEN 1 AND 1440),
 created_at TEXT NOT NULL
) STRICT;
CREATE INDEX student_target_dates ON student_learning_targets(student_id,effective_date,created_at);
CREATE TABLE learning_collection_intervals (start_ms INTEGER NOT NULL, end_ms INTEGER NOT NULL CHECK(end_ms>start_ms)) STRICT;
