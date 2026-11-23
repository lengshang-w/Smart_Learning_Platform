CREATE TABLE quiz_activity_sessions (
    session_id TEXT PRIMARY KEY NOT NULL,
    attempt_id TEXT NOT NULL REFERENCES quiz_attempts(attempt_id),
    sequence INTEGER NOT NULL CHECK(sequence > 0),
    last_seen_ms INTEGER NOT NULL,
    active INTEGER NOT NULL CHECK(active IN (0,1))
) STRICT;
CREATE TABLE quiz_learning_intervals (
    session_id TEXT NOT NULL REFERENCES quiz_activity_sessions(session_id),
    sequence INTEGER NOT NULL,
    start_ms INTEGER NOT NULL,
    end_ms INTEGER NOT NULL CHECK(end_ms > start_ms AND end_ms-start_ms <= 30000),
    PRIMARY KEY(session_id,sequence)
) STRICT;
CREATE INDEX quiz_activity_attempt ON quiz_activity_sessions(attempt_id);
CREATE INDEX quiz_time_window ON quiz_learning_intervals(start_ms,end_ms);
