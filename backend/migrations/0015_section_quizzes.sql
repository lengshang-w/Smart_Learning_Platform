-- The shared question bank is supplied separately. Do not create placeholder
-- questions or question_knowledge_points tables, or FK-reference absent tables.
CREATE TABLE IF NOT EXISTS quizzes (
    section_id TEXT NOT NULL UNIQUE REFERENCES sections(section_id),
    quiz_id TEXT PRIMARY KEY NOT NULL,
    title TEXT NOT NULL CHECK(length(trim(title)) > 0),
    created_at TEXT NOT NULL,
    updated_at TEXT NOT NULL
) STRICT;

CREATE TABLE IF NOT EXISTS quiz_items (
    quiz_id TEXT NOT NULL REFERENCES quizzes(quiz_id),
    question_id TEXT NOT NULL CHECK(length(trim(question_id)) > 0),
    sort_order INTEGER NOT NULL CHECK(sort_order >= 1),
    max_score REAL NOT NULL CHECK(max_score > 0 AND max_score < 1e100),
    PRIMARY KEY(quiz_id, question_id),
    UNIQUE(quiz_id, sort_order)
) STRICT;
