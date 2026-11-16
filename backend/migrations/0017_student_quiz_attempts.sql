CREATE TABLE quiz_attempts (
    attempt_id TEXT PRIMARY KEY NOT NULL,
    student_id TEXT NOT NULL REFERENCES users(user_id),
    quiz_id TEXT NOT NULL REFERENCES quizzes(quiz_id),
    request_key TEXT NOT NULL,
    request_aliases_json TEXT NOT NULL DEFAULT '[]' CHECK(json_valid(request_aliases_json) AND json_type(request_aliases_json)='array'),
    started_at TEXT NOT NULL,
    submitted_at TEXT,
    submission_order INTEGER UNIQUE,
    status TEXT NOT NULL DEFAULT 'in_progress' CHECK(status IN ('in_progress','submitted')),
    validity TEXT NOT NULL DEFAULT 'valid' CHECK(validity IN ('valid','invalid')),
    paper_snapshot_json TEXT NOT NULL CHECK(json_valid(paper_snapshot_json) AND json_type(paper_snapshot_json)='object'),
    answers_json TEXT NOT NULL DEFAULT '[]' CHECK(json_valid(answers_json) AND json_type(answers_json)='array'),
    total_score REAL,
    total_max_score REAL NOT NULL CHECK(total_max_score>0 AND total_max_score<1e100),
    revision INTEGER NOT NULL DEFAULT 1 CHECK(revision>0),
    submit_hash TEXT,
    UNIQUE(student_id,request_key),
    CHECK((status='in_progress' AND submitted_at IS NULL AND submission_order IS NULL AND total_score IS NULL AND submit_hash IS NULL)
       OR (status='submitted' AND submitted_at IS NOT NULL AND submission_order IS NOT NULL AND total_score>=0 AND total_score<=total_max_score AND submit_hash IS NOT NULL))
) STRICT;
CREATE UNIQUE INDEX quiz_one_open_attempt ON quiz_attempts(student_id,quiz_id)
    WHERE status='in_progress' AND validity='valid';
CREATE INDEX quiz_latest_submission ON quiz_attempts(student_id,quiz_id,submission_order DESC)
    WHERE status='submitted' AND validity='valid';
CREATE TRIGGER quiz_snapshot_immutable BEFORE UPDATE ON quiz_attempts
WHEN NEW.paper_snapshot_json<>OLD.paper_snapshot_json OR NEW.student_id<>OLD.student_id
 OR NEW.quiz_id<>OLD.quiz_id OR NEW.request_key<>OLD.request_key OR NEW.started_at<>OLD.started_at
 OR NEW.total_max_score<>OLD.total_max_score
BEGIN SELECT RAISE(ABORT,'Quiz snapshot is immutable'); END;
CREATE TRIGGER quiz_submission_immutable BEFORE UPDATE ON quiz_attempts WHEN OLD.status='submitted'
BEGIN SELECT RAISE(ABORT,'Submitted attempt is immutable'); END;
CREATE TRIGGER quiz_attempt_no_delete BEFORE DELETE ON quiz_attempts
BEGIN SELECT RAISE(ABORT,'Quiz history cannot be deleted'); END;
