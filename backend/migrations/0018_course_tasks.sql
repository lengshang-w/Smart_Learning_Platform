CREATE TABLE course_tasks (
 task_id TEXT PRIMARY KEY, course_id TEXT NOT NULL REFERENCES courses(course_id),
 title TEXT NOT NULL CHECK(length(trim(title))>0), instructions TEXT NOT NULL,
 due_at TEXT NOT NULL, estimated_minutes INTEGER NOT NULL CHECK(estimated_minutes BETWEEN 1 AND 1440),
 status TEXT NOT NULL CHECK(status IN ('active','cancelled')), revision INTEGER NOT NULL CHECK(revision>0),
 created_by TEXT NOT NULL REFERENCES users(user_id), created_at TEXT NOT NULL, updated_at TEXT NOT NULL
) STRICT;
CREATE INDEX course_tasks_course_due ON course_tasks(course_id,status,due_at);
CREATE TABLE student_task_receipts (
 task_id TEXT NOT NULL REFERENCES course_tasks(task_id), student_id TEXT NOT NULL REFERENCES users(user_id),
 completed INTEGER NOT NULL CHECK(completed IN (0,1)), updated_at TEXT NOT NULL,
 PRIMARY KEY(task_id,student_id)
) STRICT;
