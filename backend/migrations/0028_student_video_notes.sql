CREATE TABLE student_video_notes (
    student_id TEXT NOT NULL REFERENCES users(user_id),
    note_id TEXT NOT NULL,
    video_id TEXT NOT NULL REFERENCES videos(video_id),
    position_ms INTEGER NOT NULL CHECK(position_ms >= 0),
    content TEXT NOT NULL CHECK(length(trim(content)) BETWEEN 1 AND 4000),
    created_at TEXT NOT NULL,
    PRIMARY KEY (student_id, note_id)
) STRICT;

CREATE INDEX student_video_notes_lookup
    ON student_video_notes(student_id, video_id, position_ms, note_id);
