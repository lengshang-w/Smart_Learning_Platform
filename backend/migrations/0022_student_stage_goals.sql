CREATE TABLE student_stage_goals (
 student_id TEXT NOT NULL REFERENCES users(user_id),
 goal_id TEXT NOT NULL,
 course_id TEXT NOT NULL REFERENCES courses(course_id),
 course_title TEXT NOT NULL,
 chapter_ids_json TEXT NOT NULL CHECK(json_valid(chapter_ids_json)),
 due_date TEXT NOT NULL,
 source TEXT NOT NULL DEFAULT 'student' CHECK(source IN ('student','teacher')),
 source_ref TEXT,
 completion_rule TEXT NOT NULL DEFAULT 'videos_and_submitted_quizzes',
 status TEXT NOT NULL CHECK(status IN ('active','cancelled')),
 revision INTEGER NOT NULL CHECK(revision>0),
 updated_at TEXT NOT NULL,
 PRIMARY KEY(student_id,goal_id)
) STRICT;
