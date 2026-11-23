CREATE TABLE student_inquiry_scores (
    student_id TEXT NOT NULL REFERENCES users(user_id),
    course_id TEXT NOT NULL REFERENCES courses(course_id),
    task_id TEXT NOT NULL,
    revision INTEGER NOT NULL CHECK(revision > 0),
    title TEXT NOT NULL,
    evidence_json TEXT NOT NULL CHECK(json_valid(evidence_json)),
    scores_json TEXT NOT NULL CHECK(json_valid(scores_json)),
    confirmed_by TEXT NOT NULL REFERENCES users(user_id),
    confirmed_at TEXT NOT NULL,
    PRIMARY KEY(student_id, course_id, task_id, revision)
) STRICT;
CREATE TRIGGER inquiry_scores_no_update BEFORE UPDATE ON student_inquiry_scores
BEGIN SELECT RAISE(ABORT, 'Confirmed inquiry scores are immutable'); END;
CREATE TRIGGER inquiry_scores_no_delete BEFORE DELETE ON student_inquiry_scores
BEGIN SELECT RAISE(ABORT, 'Confirmed inquiry scores are immutable'); END;
