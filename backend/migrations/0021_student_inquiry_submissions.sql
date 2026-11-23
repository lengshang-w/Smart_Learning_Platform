CREATE TABLE student_inquiry_submissions (
 student_id TEXT NOT NULL REFERENCES users(user_id),
 task_id TEXT NOT NULL,
 revision INTEGER NOT NULL CHECK(revision>0),
 course_id TEXT NOT NULL REFERENCES courses(course_id),
 title TEXT NOT NULL,
 responses_json TEXT NOT NULL CHECK(json_valid(responses_json)),
 scores_json TEXT NOT NULL CHECK(json_valid(scores_json)),
 content_hash TEXT NOT NULL,
 submitted_at TEXT NOT NULL,
 PRIMARY KEY(student_id,task_id,revision)
) STRICT;
CREATE UNIQUE INDEX inquiry_distinct_content ON student_inquiry_submissions(student_id,content_hash);
CREATE TRIGGER inquiry_submission_no_update BEFORE UPDATE ON student_inquiry_submissions
BEGIN SELECT RAISE(ABORT,'Submitted inquiry evidence is immutable'); END;
CREATE TRIGGER inquiry_submission_no_delete BEFORE DELETE ON student_inquiry_submissions
BEGIN SELECT RAISE(ABORT,'Submitted inquiry evidence is immutable'); END;
