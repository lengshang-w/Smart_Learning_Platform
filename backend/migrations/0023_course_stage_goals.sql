CREATE TABLE course_stage_goals (
 goal_id TEXT PRIMARY KEY,
 course_id TEXT NOT NULL REFERENCES courses(course_id),
 title TEXT NOT NULL CHECK(length(trim(title))>0),
 due_date TEXT NOT NULL,
 completion_rule TEXT NOT NULL DEFAULT 'videos_and_submitted_quizzes',
 status TEXT NOT NULL CHECK(status IN ('active','cancelled')),
 revision INTEGER NOT NULL CHECK(revision>0),
 created_by TEXT NOT NULL REFERENCES users(user_id),
 updated_at TEXT NOT NULL
) STRICT;
CREATE INDEX course_stage_scope ON course_stage_goals(course_id,status,due_date);
CREATE TABLE course_stage_goal_chapters (
 goal_id TEXT NOT NULL REFERENCES course_stage_goals(goal_id),
 chapter_id TEXT NOT NULL,
 PRIMARY KEY(goal_id,chapter_id)
) STRICT;
