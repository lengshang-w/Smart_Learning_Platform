CREATE TABLE learning_sessions (
    session_id TEXT PRIMARY KEY NOT NULL,
    student_id TEXT NOT NULL REFERENCES auth_users(id),
    request_key TEXT NOT NULL,
    request_hash TEXT NOT NULL,
    video_id TEXT NOT NULL REFERENCES videos(video_id),
    segment_id TEXT,
    source TEXT NOT NULL CHECK(source IN ('direct','course')),
    course_id TEXT,
    week_id TEXT,
    section_id TEXT,
    context_json TEXT NOT NULL CHECK(json_valid(context_json)),
    points_json TEXT NOT NULL CHECK(json_valid(points_json)),
    title TEXT NOT NULL,
    duration_ms INTEGER NOT NULL CHECK(duration_ms > 0),
    opened_ms INTEGER NOT NULL,
    last_sequence INTEGER NOT NULL DEFAULT 0,
    last_offset_ms INTEGER NOT NULL DEFAULT 0,
    UNIQUE(student_id, request_key)
) STRICT;
CREATE TABLE learning_evidence (
    event_id TEXT PRIMARY KEY NOT NULL,
    student_id TEXT NOT NULL REFERENCES auth_users(id),
    session_id TEXT NOT NULL REFERENCES learning_sessions(session_id),
    sequence INTEGER NOT NULL,
    request_hash TEXT NOT NULL,
    kind TEXT NOT NULL CHECK(kind IN ('heartbeat','checkpoint','complete')),
    position_ms INTEGER NOT NULL CHECK(position_ms >= 0),
    observed_ms INTEGER NOT NULL,
    received_ms INTEGER NOT NULL,
    payload_json TEXT NOT NULL CHECK(json_valid(payload_json)),
    UNIQUE(session_id, sequence)
) STRICT;
CREATE INDEX idx_evidence_student ON learning_evidence(student_id, observed_ms);
CREATE TABLE learning_intervals (
    event_id TEXT NOT NULL REFERENCES learning_evidence(event_id),
    ordinal INTEGER NOT NULL,
    start_ms INTEGER NOT NULL,
    end_ms INTEGER NOT NULL CHECK(end_ms > start_ms),
    from_position_ms INTEGER NOT NULL,
    to_position_ms INTEGER NOT NULL CHECK(to_position_ms > from_position_ms),
    PRIMARY KEY(event_id, ordinal)
) STRICT;
CREATE TABLE learning_progress (
    student_id TEXT NOT NULL REFERENCES auth_users(id),
    video_id TEXT NOT NULL REFERENCES videos(video_id),
    position_ms INTEGER NOT NULL,
    observed_ms INTEGER NOT NULL,
    event_id TEXT NOT NULL REFERENCES learning_evidence(event_id),
    PRIMARY KEY(student_id, video_id)
) STRICT;
CREATE TABLE learning_completions (
    student_id TEXT NOT NULL REFERENCES auth_users(id),
    video_id TEXT NOT NULL REFERENCES videos(video_id),
    scope_key TEXT NOT NULL,
    event_id TEXT NOT NULL REFERENCES learning_evidence(event_id),
    PRIMARY KEY(student_id, video_id, scope_key)
) STRICT;
CREATE TABLE student_portrait_snapshots (
    snapshot_id TEXT PRIMARY KEY NOT NULL,
    student_id TEXT NOT NULL REFERENCES auth_users(id),
    version INTEGER NOT NULL,
    input_hash TEXT NOT NULL,
    computed_at TEXT NOT NULL,
    content_json TEXT NOT NULL CHECK(json_valid(content_json)),
    UNIQUE(student_id, input_hash),
    UNIQUE(student_id, version)
) STRICT;
CREATE TRIGGER learning_evidence_no_update BEFORE UPDATE ON learning_evidence
BEGIN SELECT RAISE(ABORT, 'Learning evidence is append-only'); END;
CREATE TRIGGER learning_evidence_no_delete BEFORE DELETE ON learning_evidence
BEGIN SELECT RAISE(ABORT, 'Learning evidence is append-only'); END;
CREATE TRIGGER learning_intervals_no_update BEFORE UPDATE ON learning_intervals
BEGIN SELECT RAISE(ABORT, 'Learning intervals are append-only'); END;
CREATE TRIGGER learning_intervals_no_delete BEFORE DELETE ON learning_intervals
BEGIN SELECT RAISE(ABORT, 'Learning intervals are append-only'); END;
CREATE TRIGGER student_portrait_no_update BEFORE UPDATE ON student_portrait_snapshots
BEGIN SELECT RAISE(ABORT, 'Portrait snapshots are immutable'); END;
CREATE TRIGGER student_portrait_no_delete BEFORE DELETE ON student_portrait_snapshots
BEGIN SELECT RAISE(ABORT, 'Portrait snapshots are immutable'); END;
