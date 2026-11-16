-- Result intake only; not a question bank or quiz-taking system.
CREATE TABLE student_assessment_results (
 result_id TEXT PRIMARY KEY NOT NULL,
 student_id TEXT NOT NULL REFERENCES users(user_id),
 course_id TEXT NOT NULL REFERENCES courses(course_id),
 quiz_key TEXT NOT NULL,
 title TEXT NOT NULL,
 attempt INTEGER NOT NULL CHECK(attempt>0),
 score REAL NOT NULL CHECK(score>=0 AND score<=max_score),
 max_score REAL NOT NULL CHECK(max_score>0),
 status TEXT NOT NULL CHECK(status IN ('final','draft','void')),
 source TEXT NOT NULL CHECK(source IN ('demo','official')),
 submitted_at TEXT NOT NULL,
 UNIQUE(student_id,course_id,quiz_key,attempt,source)
) STRICT;
CREATE TABLE student_assessment_point_scores (
 result_id TEXT NOT NULL REFERENCES student_assessment_results(result_id),
 point_id TEXT NOT NULL REFERENCES knowledge_points(point_id),
 score REAL NOT NULL CHECK(score>=0 AND score<=max_score),
 max_score REAL NOT NULL CHECK(max_score>0),
 PRIMARY KEY(result_id,point_id)
) STRICT;
CREATE INDEX idx_assessment_student_course ON student_assessment_results(student_id,course_id,status);
