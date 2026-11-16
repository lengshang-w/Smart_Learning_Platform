CREATE TABLE student_learning_paths (
 student_id TEXT PRIMARY KEY REFERENCES users(user_id),
 revision INTEGER NOT NULL,
 day_key TEXT NOT NULL,
 week_key TEXT NOT NULL,
 input_hash TEXT NOT NULL,
 content_json TEXT NOT NULL
);
CREATE TABLE student_path_tasks (
 student_id TEXT NOT NULL REFERENCES users(user_id),
 task_key TEXT NOT NULL,
 content_json TEXT NOT NULL,
 checked INTEGER NOT NULL DEFAULT 0 CHECK(checked IN (0,1)),
 PRIMARY KEY(student_id,task_key)
);
CREATE TABLE student_path_history (
 student_id TEXT NOT NULL REFERENCES users(user_id),
 revision INTEGER NOT NULL,
 content_json TEXT NOT NULL,
 PRIMARY KEY(student_id,revision)
);
