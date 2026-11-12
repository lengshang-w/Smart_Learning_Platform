-- C: confirmed questions are shared by all courses in the same category.
-- Drafts and per-quiz scores are outside these tables.
CREATE TABLE questions (
    question_id TEXT PRIMARY KEY NOT NULL,
    category_id TEXT NOT NULL REFERENCES course_categories(category_id) ON DELETE RESTRICT,
    uploaded_by TEXT NOT NULL REFERENCES users(user_id) ON DELETE RESTRICT,
    question_type TEXT NOT NULL CHECK(question_type IN ('single_choice', 'multiple_choice')),
    stem TEXT NOT NULL CHECK(length(trim(stem)) > 0),
    options_json TEXT NOT NULL CHECK(json_valid(options_json) AND json_type(options_json) = 'array'),
    answer_json TEXT NOT NULL CHECK(json_valid(answer_json) AND json_type(answer_json) = 'object'
        AND json_type(answer_json, '$.correct_option_ids') = 'array'),
    explanation TEXT,
    grading_method TEXT,
    confirmed_by TEXT NOT NULL REFERENCES users(user_id) ON DELETE RESTRICT,
    confirmed_at TEXT NOT NULL CHECK(length(confirmed_at) = 24 AND substr(confirmed_at, 24, 1) = 'Z'
        AND strftime('%Y-%m-%dT%H:%M:%fZ', confirmed_at) = confirmed_at),
    CHECK(grading_method IS NULL),
    CHECK((question_type = 'single_choice' AND json_array_length(options_json) BETWEEN 2 AND 12
            AND json_array_length(answer_json, '$.correct_option_ids') = 1)
       OR (question_type = 'multiple_choice' AND json_array_length(options_json) BETWEEN 3 AND 12
            AND json_array_length(answer_json, '$.correct_option_ids') BETWEEN 2 AND json_array_length(options_json) - 1))
) STRICT;

CREATE INDEX idx_questions_category ON questions(category_id, question_type, question_id);
CREATE INDEX idx_questions_uploader ON questions(uploaded_by, question_id);

CREATE TRIGGER question_insert_guard BEFORE INSERT ON questions
BEGIN
    SELECT RAISE(ABORT, 'Question uploader and confirmer must be teachers') WHERE
        NOT EXISTS(SELECT 1 FROM users WHERE user_id = NEW.uploaded_by AND role = 'teacher' AND status = 'active')
        OR NOT EXISTS(SELECT 1 FROM users WHERE user_id = NEW.confirmed_by AND role = 'teacher' AND status = 'active');
    SELECT RAISE(ABORT, 'Only uploader or category owner may confirm a question') WHERE
        NEW.confirmed_by <> NEW.uploaded_by
        AND NOT EXISTS(SELECT 1 FROM course_categories
            WHERE category_id = NEW.category_id AND owner_teacher_id = NEW.confirmed_by);
    SELECT RAISE(ABORT, 'Question options need unique, nonempty IDs and text') WHERE
        EXISTS(SELECT 1 FROM json_each(NEW.options_json)
            WHERE json_type(value, '$.option_id') IS NOT 'text'
               OR length(trim(json_extract(value, '$.option_id'))) = 0
               OR json_type(value, '$.text') IS NOT 'text'
               OR length(trim(json_extract(value, '$.text'))) = 0)
        OR (SELECT count(*) FROM json_each(NEW.options_json)) <>
           (SELECT count(DISTINCT json_extract(value, '$.option_id')) FROM json_each(NEW.options_json));
    SELECT RAISE(ABORT, 'Question answer must use distinct existing option IDs') WHERE
        EXISTS(SELECT 1 FROM json_each(NEW.answer_json, '$.correct_option_ids') a
            WHERE a.type IS NOT 'text' OR NOT EXISTS(
                SELECT 1 FROM json_each(NEW.options_json) o
                WHERE json_extract(o.value, '$.option_id') = a.value))
        OR (SELECT count(*) FROM json_each(NEW.answer_json, '$.correct_option_ids')) <>
           (SELECT count(DISTINCT value) FROM json_each(NEW.answer_json, '$.correct_option_ids'));
END;

CREATE TRIGGER question_no_update BEFORE UPDATE ON questions
BEGIN SELECT RAISE(ABORT, 'Confirmed questions are immutable'); END;
CREATE TRIGGER question_no_delete BEFORE DELETE ON questions
BEGIN SELECT RAISE(ABORT, 'Confirmed questions cannot be deleted'); END;

CREATE TABLE question_knowledge_points (
    question_id TEXT NOT NULL REFERENCES questions(question_id) ON DELETE RESTRICT,
    point_id TEXT NOT NULL REFERENCES knowledge_points(point_id) ON DELETE RESTRICT,
    PRIMARY KEY(question_id, point_id)
) STRICT;

CREATE INDEX idx_question_knowledge_point ON question_knowledge_points(point_id, question_id);
CREATE TRIGGER question_point_same_category BEFORE INSERT ON question_knowledge_points
WHEN NOT EXISTS(
    SELECT 1 FROM questions q JOIN knowledge_points p ON p.point_id = NEW.point_id
    WHERE q.question_id = NEW.question_id AND p.category_id = q.category_id)
BEGIN SELECT RAISE(ABORT, 'Question and knowledge point must share a category'); END;
CREATE TRIGGER question_point_no_update BEFORE UPDATE ON question_knowledge_points
BEGIN SELECT RAISE(ABORT, 'Confirmed question points are immutable'); END;
CREATE TRIGGER question_point_no_delete BEFORE DELETE ON question_knowledge_points
BEGIN SELECT RAISE(ABORT, 'Confirmed question points cannot be deleted'); END;
