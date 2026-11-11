-- 0015_quiz.sql
-- 测验闭环：C 共享题目与题目知识点，B 小节测验定义与题项，A 作答与逐题结果。
-- 按《统一数据模型约定》26 张表方案落库；测验不计入必学视频进度。

CREATE TABLE questions (
    question_id TEXT PRIMARY KEY NOT NULL,
    category_id TEXT NOT NULL REFERENCES course_categories(category_id),
    uploaded_by TEXT REFERENCES users(user_id),
    question_type TEXT NOT NULL CHECK(question_type IN ('single_choice','multiple_choice','true_false')),
    stem TEXT NOT NULL CHECK(length(trim(stem)) > 0),
    options_json TEXT NOT NULL,
    answer_json TEXT NOT NULL,
    explanation TEXT,
    grading_method TEXT NOT NULL DEFAULT 'exact',
    confirmed_by TEXT REFERENCES users(user_id),
    confirmed_at TEXT,
    created_at TEXT NOT NULL,
    updated_at TEXT NOT NULL
) STRICT;

CREATE INDEX idx_questions_category ON questions(category_id);

CREATE TABLE question_knowledge_points (
    question_id TEXT NOT NULL REFERENCES questions(question_id) ON DELETE CASCADE,
    point_id TEXT NOT NULL REFERENCES knowledge_points(point_id) ON DELETE CASCADE,
    PRIMARY KEY(question_id, point_id)
) STRICT;

CREATE INDEX idx_question_points_point ON question_knowledge_points(point_id);

CREATE TABLE quizzes (
    quiz_id TEXT PRIMARY KEY NOT NULL,
    section_id TEXT NOT NULL UNIQUE REFERENCES sections(section_id) ON DELETE RESTRICT,
    title TEXT NOT NULL CHECK(length(trim(title)) > 0),
    revision INTEGER NOT NULL DEFAULT 0 CHECK(revision >= 0),
    retake_rule_json TEXT NOT NULL DEFAULT '{}',
    created_at TEXT NOT NULL,
    updated_at TEXT NOT NULL
) STRICT;

CREATE TABLE quiz_items (
    quiz_id TEXT NOT NULL REFERENCES quizzes(quiz_id) ON DELETE CASCADE,
    question_id TEXT NOT NULL REFERENCES questions(question_id) ON DELETE RESTRICT,
    sort_order INTEGER NOT NULL CHECK(sort_order >= 1),
    max_score REAL NOT NULL CHECK(max_score > 0),
    PRIMARY KEY(quiz_id, question_id),
    UNIQUE(quiz_id, sort_order)
) STRICT;

CREATE INDEX idx_quiz_items_question ON quiz_items(question_id);

CREATE TABLE quiz_attempts (
    attempt_id TEXT PRIMARY KEY NOT NULL,
    student_id TEXT NOT NULL REFERENCES users(user_id),
    quiz_id TEXT NOT NULL REFERENCES quizzes(quiz_id) ON DELETE RESTRICT,
    started_at TEXT NOT NULL,
    submitted_at TEXT,
    submission_order INTEGER NOT NULL CHECK(submission_order >= 1),
    status TEXT NOT NULL CHECK(status IN ('in_progress','submitted','graded')),
    validity TEXT NOT NULL DEFAULT 'valid' CHECK(validity IN ('valid','invalid')),
    paper_snapshot_json TEXT NOT NULL,
    total_score REAL,
    total_max_score REAL,
    grading_rule_version TEXT,
    request_key TEXT,
    request_hash TEXT,
    UNIQUE(student_id, quiz_id, submission_order)
) STRICT;

CREATE INDEX idx_quiz_attempts_quiz_student ON quiz_attempts(quiz_id, student_id);

CREATE TABLE quiz_answers (
    attempt_id TEXT NOT NULL REFERENCES quiz_attempts(attempt_id) ON DELETE CASCADE,
    question_id TEXT NOT NULL REFERENCES questions(question_id) ON DELETE RESTRICT,
    answer_json TEXT NOT NULL,
    score REAL NOT NULL DEFAULT 0 CHECK(score >= 0),
    max_score REAL NOT NULL CHECK(max_score > 0),
    grading_status TEXT NOT NULL DEFAULT 'graded' CHECK(grading_status IN ('graded','ungraded')),
    PRIMARY KEY(attempt_id, question_id)
) STRICT;

CREATE INDEX idx_quiz_answers_question ON quiz_answers(question_id);
