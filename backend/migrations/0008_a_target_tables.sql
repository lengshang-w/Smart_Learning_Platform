-- A v8: transactional upgrade, not a fresh-database DDL.
-- Keep foreign_keys ON; rebuild dependent tables and preserve IDs / raw evidence.
-- Database.initialize creates a SQLite backup before any pending migration of an existing DB.
CREATE TEMP TABLE a_migration_check (ok INTEGER NOT NULL CHECK(ok=1));
INSERT INTO a_migration_check SELECT NOT EXISTS(
 SELECT 1 FROM learning_evidence e JOIN learning_sessions s USING(session_id) WHERE e.student_id<>s.student_id);
INSERT INTO a_migration_check SELECT NOT EXISTS(
 SELECT 1 FROM learning_sessions s WHERE s.source='course' AND NOT EXISTS(
 SELECT 1 FROM sections b WHERE b.section_id=s.section_id AND b.course_id=s.course_id));
INSERT INTO a_migration_check SELECT NOT EXISTS(
 SELECT 1 FROM learning_evidence e JOIN learning_sessions s USING(session_id)
 WHERE json_type(e.payload_json,'$.offsetMs') IS NOT 'integer'
 OR e.observed_ms<>s.opened_ms+json_extract(e.payload_json,'$.offsetMs'));
INSERT INTO a_migration_check SELECT NOT EXISTS(
 SELECT 1 FROM learning_sessions s WHERE
 s.last_sequence<>COALESCE((SELECT MAX(sequence) FROM learning_evidence e WHERE e.session_id=s.session_id),0)
 OR s.last_offset_ms<>COALESCE((SELECT json_extract(payload_json,'$.offsetMs') FROM learning_evidence e
 WHERE e.session_id=s.session_id ORDER BY sequence DESC LIMIT 1),0)
 OR json_type(s.context_json,'$._playback') IS NOT NULL);
INSERT INTO a_migration_check SELECT NOT EXISTS(
 SELECT 1 FROM learning_completions f JOIN learning_evidence e ON e.event_id=f.event_id
 JOIN learning_sessions s USING(session_id) WHERE f.scope_key<>json_array(s.course_id,s.section_id));
DROP TRIGGER learning_evidence_no_update;
DROP TRIGGER learning_evidence_no_delete;
DROP TRIGGER learning_intervals_no_update;
DROP TRIGGER learning_intervals_no_delete;
DROP TRIGGER student_portrait_no_update;
DROP TRIGGER student_portrait_no_delete;
DROP INDEX join_one_pending;
DROP INDEX student_target_dates;
ALTER TABLE auth_users RENAME TO a_v7_auth_users;
ALTER TABLE learning_sessions RENAME TO a_v7_learning_sessions;
ALTER TABLE learning_evidence RENAME TO a_v7_learning_evidence;
ALTER TABLE learning_intervals RENAME TO a_v7_learning_intervals;
ALTER TABLE learning_progress RENAME TO a_v7_learning_progress;
ALTER TABLE learning_completions RENAME TO a_v7_learning_completions;
ALTER TABLE student_portrait_snapshots RENAME TO a_v7_student_portrait_snapshots;
ALTER TABLE course_join_requests RENAME TO a_v7_course_join_requests;
ALTER TABLE student_learning_targets RENAME TO a_v7_student_learning_targets;
CREATE TABLE users (
    user_id TEXT NOT NULL PRIMARY KEY,
    username TEXT NOT NULL UNIQUE CHECK(length(trim(username)) BETWEEN 1 AND 80),
    name TEXT NOT NULL CHECK(length(trim(name))>0),
    role TEXT NOT NULL CHECK(role IN ('student','teacher','admin')),
    status TEXT NOT NULL DEFAULT 'active' CHECK(status IN ('active','disabled')),
    password_hash TEXT NOT NULL CHECK(length(password_hash)>0),
    password_salt TEXT NOT NULL CHECK(length(password_salt)>0),
    created_at_source TEXT NOT NULL DEFAULT 'account_created' CHECK(created_at_source IN ('account_created','legacy_import')),
    created_at TEXT NOT NULL CHECK(length(created_at)=24 AND substr(created_at,24,1)='Z' AND strftime('%Y-%m-%dT%H:%M:%fZ',created_at) IS NOT NULL AND strftime('%Y-%m-%dT%H:%M:%fZ',created_at)=created_at),
    updated_at TEXT NOT NULL CHECK(length(updated_at)=24 AND substr(updated_at,24,1)='Z' AND strftime('%Y-%m-%dT%H:%M:%fZ',updated_at) IS NOT NULL AND strftime('%Y-%m-%dT%H:%M:%fZ',updated_at)=updated_at)
) STRICT;

-- 保存一次视频学习的可信身份、来源与课程上下文。
CREATE TABLE learning_sessions (
    session_id TEXT NOT NULL PRIMARY KEY,
    student_id TEXT NOT NULL REFERENCES users(user_id) ON DELETE RESTRICT,
    video_id TEXT NOT NULL REFERENCES videos(video_id) ON DELETE RESTRICT,
    source TEXT NOT NULL CHECK(source IN ('direct','course')),
    course_id TEXT REFERENCES courses(course_id) ON DELETE RESTRICT,
    section_id TEXT REFERENCES sections(section_id) ON DELETE RESTRICT,
    segment_id TEXT,
    context_json TEXT NOT NULL CHECK(json_valid(context_json) AND json_type(context_json)='object'),
    points_json TEXT NOT NULL CHECK(json_valid(points_json) AND json_type(points_json)='array'),
    understanding_revision INTEGER CHECK(understanding_revision>=1),
    opened_at TEXT NOT NULL CHECK(length(opened_at)=24 AND substr(opened_at,24,1)='Z' AND strftime('%Y-%m-%dT%H:%M:%fZ',opened_at) IS NOT NULL AND strftime('%Y-%m-%dT%H:%M:%fZ',opened_at)=opened_at),
    request_key TEXT NOT NULL,
    request_hash TEXT NOT NULL CHECK(length(request_hash)=64),
    last_sequence INTEGER NOT NULL DEFAULT 0 CHECK(last_sequence>=0),
    UNIQUE(student_id,request_key),
    CHECK((source='direct' AND course_id IS NULL AND section_id IS NULL) OR (source='course' AND course_id IS NOT NULL AND section_id IS NOT NULL))
) STRICT;

-- 追加记录心跳、位置检查点及主动完成等学习行为。
CREATE TABLE learning_events (
    event_id TEXT NOT NULL PRIMARY KEY,
    session_id TEXT NOT NULL REFERENCES learning_sessions(session_id) ON DELETE RESTRICT,
    sequence INTEGER NOT NULL CHECK(sequence>=1),
    kind TEXT NOT NULL CHECK(kind IN ('heartbeat','checkpoint','complete')),
    position_ms INTEGER NOT NULL CHECK(position_ms>=0),
    observed_at TEXT NOT NULL CHECK(length(observed_at)=24 AND substr(observed_at,24,1)='Z' AND strftime('%Y-%m-%dT%H:%M:%fZ',observed_at) IS NOT NULL AND strftime('%Y-%m-%dT%H:%M:%fZ',observed_at)=observed_at),
    received_at TEXT NOT NULL CHECK(length(received_at)=24 AND substr(received_at,24,1)='Z' AND strftime('%Y-%m-%dT%H:%M:%fZ',received_at) IS NOT NULL AND strftime('%Y-%m-%dT%H:%M:%fZ',received_at)=received_at),
    payload_json TEXT NOT NULL CHECK(json_valid(payload_json) AND json_type(payload_json)='object'),
    request_hash TEXT NOT NULL CHECK(length(request_hash)=64),
    UNIQUE(session_id,sequence)
) STRICT;

-- 保存有效观看的实际时间范围和媒体位置范围。
CREATE TABLE learning_intervals (
    event_id TEXT NOT NULL REFERENCES learning_events(event_id) ON DELETE RESTRICT,
    ordinal INTEGER NOT NULL CHECK(ordinal>=0),
    start_ms INTEGER NOT NULL CHECK(start_ms>=0),
    end_ms INTEGER NOT NULL CHECK(end_ms>start_ms),
    from_position_ms INTEGER NOT NULL CHECK(from_position_ms>=0),
    to_position_ms INTEGER NOT NULL CHECK(to_position_ms>from_position_ms),
    PRIMARY KEY(event_id,ordinal)
) STRICT;

-- 保存学生对某视频最近的续播位置。
CREATE TABLE video_progress (
    student_id TEXT NOT NULL REFERENCES users(user_id) ON DELETE RESTRICT,
    video_id TEXT NOT NULL REFERENCES videos(video_id) ON DELETE RESTRICT,
    position_ms INTEGER NOT NULL CHECK(position_ms>=0),
    observed_at TEXT NOT NULL CHECK(length(observed_at)=24 AND substr(observed_at,24,1)='Z' AND strftime('%Y-%m-%dT%H:%M:%fZ',observed_at) IS NOT NULL AND strftime('%Y-%m-%dT%H:%M:%fZ',observed_at)=observed_at),
    source_event_id TEXT NOT NULL REFERENCES learning_events(event_id) ON DELETE RESTRICT,
    updated_at TEXT NOT NULL CHECK(length(updated_at)=24 AND substr(updated_at,24,1)='Z' AND strftime('%Y-%m-%dT%H:%M:%fZ',updated_at) IS NOT NULL AND strftime('%Y-%m-%dT%H:%M:%fZ',updated_at)=updated_at),
    PRIMARY KEY(student_id,video_id)
) STRICT;

-- 保存指定学习范围内的视频完成事实。
CREATE TABLE learning_completions (
    student_id TEXT NOT NULL REFERENCES users(user_id) ON DELETE RESTRICT,
    video_id TEXT NOT NULL REFERENCES videos(video_id) ON DELETE RESTRICT,
    scope_key TEXT NOT NULL,
    source_event_id TEXT NOT NULL REFERENCES learning_events(event_id) ON DELETE RESTRICT,
    completed_at TEXT NOT NULL CHECK(length(completed_at)=24 AND substr(completed_at,24,1)='Z' AND strftime('%Y-%m-%dT%H:%M:%fZ',completed_at) IS NOT NULL AND strftime('%Y-%m-%dT%H:%M:%fZ',completed_at)=completed_at),
    rule_version TEXT NOT NULL CHECK(length(trim(rule_version))>0),
    PRIMARY KEY(student_id,video_id,scope_key)
) STRICT;

-- 保存学生画像的不可变版本及计算依据。
CREATE TABLE student_portrait_snapshots (
    snapshot_id TEXT NOT NULL PRIMARY KEY,
    student_id TEXT NOT NULL REFERENCES users(user_id) ON DELETE RESTRICT,
    version INTEGER NOT NULL CHECK(version>=1),
    computed_at TEXT NOT NULL CHECK(length(computed_at)=24 AND substr(computed_at,24,1)='Z' AND strftime('%Y-%m-%dT%H:%M:%fZ',computed_at) IS NOT NULL AND strftime('%Y-%m-%dT%H:%M:%fZ',computed_at)=computed_at),
    rule_version TEXT NOT NULL CHECK(length(trim(rule_version))>0),
    input_hash TEXT NOT NULL CHECK(length(input_hash)=64),
    content_json TEXT NOT NULL CHECK(json_valid(content_json) AND json_type(content_json)='object'),
    UNIQUE(student_id,version),
    UNIQUE(student_id,input_hash)
) STRICT;
CREATE INDEX idx_sessions_student_opened ON learning_sessions(student_id,opened_at);
CREATE INDEX idx_sessions_course_section ON learning_sessions(course_id,section_id,student_id);
CREATE INDEX idx_sessions_video ON learning_sessions(video_id);
CREATE INDEX idx_events_observed ON learning_events(observed_at);
CREATE INDEX idx_progress_recent ON video_progress(student_id,observed_at DESC);
CREATE INDEX idx_completions_event ON learning_completions(source_event_id);
CREATE TRIGGER learning_events_no_update BEFORE UPDATE ON learning_events BEGIN SELECT RAISE(ABORT,'learning_events is append-only'); END;
CREATE TRIGGER learning_events_no_delete BEFORE DELETE ON learning_events BEGIN SELECT RAISE(ABORT,'learning_events is append-only'); END;
CREATE TRIGGER learning_intervals_no_update BEFORE UPDATE ON learning_intervals BEGIN SELECT RAISE(ABORT,'learning_intervals is append-only'); END;
CREATE TRIGGER learning_intervals_no_delete BEFORE DELETE ON learning_intervals BEGIN SELECT RAISE(ABORT,'learning_intervals is append-only'); END;
CREATE TRIGGER learning_completions_no_update BEFORE UPDATE ON learning_completions BEGIN SELECT RAISE(ABORT,'learning_completions is append-only'); END;
CREATE TRIGGER learning_completions_no_delete BEFORE DELETE ON learning_completions BEGIN SELECT RAISE(ABORT,'learning_completions is append-only'); END;
CREATE TRIGGER student_portrait_snapshots_no_update BEFORE UPDATE ON student_portrait_snapshots BEGIN SELECT RAISE(ABORT,'student_portrait_snapshots is append-only'); END;
CREATE TRIGGER student_portrait_snapshots_no_delete BEFORE DELETE ON student_portrait_snapshots BEGIN SELECT RAISE(ABORT,'student_portrait_snapshots is append-only'); END;
CREATE TRIGGER learning_sessions_student_role BEFORE INSERT ON learning_sessions WHEN NOT EXISTS(SELECT 1 FROM users WHERE user_id=NEW.student_id AND role='student') BEGIN SELECT RAISE(ABORT,'student identity required'); END;
CREATE TRIGGER student_portrait_snapshots_student_role BEFORE INSERT ON student_portrait_snapshots WHEN NOT EXISTS(SELECT 1 FROM users WHERE user_id=NEW.student_id AND role='student') BEGIN SELECT RAISE(ABORT,'student identity required'); END;
CREATE TRIGGER session_context_immutable BEFORE UPDATE ON learning_sessions WHEN NEW.session_id IS NOT OLD.session_id OR NEW.student_id IS NOT OLD.student_id OR NEW.video_id IS NOT OLD.video_id OR NEW.source IS NOT OLD.source OR NEW.course_id IS NOT OLD.course_id OR NEW.section_id IS NOT OLD.section_id OR NEW.segment_id IS NOT OLD.segment_id OR NEW.context_json IS NOT OLD.context_json OR NEW.points_json IS NOT OLD.points_json OR NEW.understanding_revision IS NOT OLD.understanding_revision OR NEW.opened_at IS NOT OLD.opened_at OR NEW.request_key IS NOT OLD.request_key OR NEW.request_hash IS NOT OLD.request_hash BEGIN SELECT RAISE(ABORT,'session context is immutable'); END;
CREATE TRIGGER session_sequence_monotonic BEFORE UPDATE ON learning_sessions WHEN NEW.last_sequence<OLD.last_sequence BEGIN SELECT RAISE(ABORT,'sequence cannot decrease'); END;
CREATE TRIGGER complete_no_intervals BEFORE INSERT ON learning_intervals WHEN (SELECT kind FROM learning_events WHERE event_id=NEW.event_id)='complete' BEGIN SELECT RAISE(ABORT,'completion cannot add duration'); END;
CREATE TRIGGER progress_matches_event_insert BEFORE INSERT ON video_progress
WHEN NOT EXISTS(SELECT 1 FROM learning_events e JOIN learning_sessions s ON s.session_id=e.session_id
WHERE e.event_id=NEW.source_event_id AND s.student_id=NEW.student_id AND s.video_id=NEW.video_id
AND e.observed_at=NEW.observed_at AND e.position_ms=NEW.position_ms)
BEGIN SELECT RAISE(ABORT,'progress source mismatch'); END;
CREATE TRIGGER progress_matches_event_update BEFORE UPDATE ON video_progress
WHEN NOT EXISTS(SELECT 1 FROM learning_events e JOIN learning_sessions s ON s.session_id=e.session_id
WHERE e.event_id=NEW.source_event_id AND s.student_id=NEW.student_id AND s.video_id=NEW.video_id
AND e.observed_at=NEW.observed_at AND e.position_ms=NEW.position_ms)
BEGIN SELECT RAISE(ABORT,'progress source mismatch'); END;
CREATE TRIGGER progress_no_stale BEFORE UPDATE ON video_progress WHEN NEW.observed_at<=OLD.observed_at BEGIN SELECT RAISE(ABORT,'stale or tied progress'); END;
CREATE TRIGGER completion_matches_event BEFORE INSERT ON learning_completions
WHEN NOT EXISTS(SELECT 1 FROM learning_events e JOIN learning_sessions s ON s.session_id=e.session_id
WHERE e.event_id=NEW.source_event_id AND s.student_id=NEW.student_id AND s.video_id=NEW.video_id
AND e.kind='complete' AND e.observed_at=NEW.completed_at
AND NEW.scope_key=CASE WHEN s.source='direct' THEN 'direct' ELSE json_array(s.course_id,s.section_id) END)
BEGIN SELECT RAISE(ABORT,'completion source or scope mismatch'); END;

-- Keep B's existing roster as the membership source until the unified model migration.
CREATE TABLE course_join_requests (
 request_id TEXT PRIMARY KEY NOT NULL,
 course_id TEXT NOT NULL REFERENCES courses(course_id),
 student_id TEXT NOT NULL REFERENCES users(user_id),
 status TEXT NOT NULL CHECK(status IN ('pending','approved','rejected')),
 created_at TEXT NOT NULL,
 reviewed_at TEXT,
 reviewed_by TEXT REFERENCES users(user_id)
) STRICT;
CREATE UNIQUE INDEX join_one_pending ON course_join_requests(course_id,student_id) WHERE status='pending';
CREATE TABLE student_learning_targets (
 target_id TEXT PRIMARY KEY NOT NULL,
 student_id TEXT NOT NULL REFERENCES users(user_id),
 effective_date TEXT NOT NULL,
 minutes INTEGER NOT NULL CHECK(minutes BETWEEN 1 AND 1440),
 created_at TEXT NOT NULL
) STRICT;
CREATE INDEX student_target_dates ON student_learning_targets(student_id,effective_date,created_at);

INSERT INTO users(user_id,username,name,role,status,password_hash,password_salt,created_at_source,created_at,updated_at)
 SELECT id,username,name,role,'active',hash,salt,'legacy_import',
 strftime('%Y-%m-%dT%H:%M:%fZ','now'),strftime('%Y-%m-%dT%H:%M:%fZ','now') FROM a_v7_auth_users;
INSERT INTO learning_sessions(session_id,student_id,video_id,source,course_id,section_id,segment_id,
 context_json,points_json,understanding_revision,opened_at,request_key,request_hash,last_sequence)
 SELECT session_id,student_id,video_id,source,course_id,section_id,segment_id,
 json_set(context_json,'$._playback',json_object('title',title,'durationMs',duration_ms,'weekId',week_id)),
 points_json,NULL,strftime('%Y-%m-%dT%H:%M:%fZ',opened_ms/1000.0,'unixepoch'),request_key,request_hash,last_sequence
 FROM a_v7_learning_sessions;
INSERT INTO learning_events(event_id,session_id,sequence,kind,position_ms,observed_at,received_at,payload_json,request_hash)
 SELECT event_id,session_id,sequence,kind,position_ms,
 strftime('%Y-%m-%dT%H:%M:%fZ',observed_ms/1000.0,'unixepoch'),
 strftime('%Y-%m-%dT%H:%M:%fZ',received_ms/1000.0,'unixepoch'),payload_json,request_hash FROM a_v7_learning_evidence;
INSERT INTO learning_intervals SELECT * FROM a_v7_learning_intervals;
INSERT INTO video_progress(student_id,video_id,position_ms,observed_at,source_event_id,updated_at)
 SELECT p.student_id,p.video_id,p.position_ms,strftime('%Y-%m-%dT%H:%M:%fZ',p.observed_ms/1000.0,'unixepoch'),
 p.event_id,e.received_at FROM a_v7_learning_progress p JOIN learning_events e ON e.event_id=p.event_id;
INSERT INTO learning_completions(student_id,video_id,scope_key,source_event_id,completed_at,rule_version)
 SELECT f.student_id,f.video_id,CASE WHEN s.source='direct' THEN 'direct' ELSE json_array(s.course_id,s.section_id) END,
 f.event_id,e.observed_at,'manual-completion-v1' FROM a_v7_learning_completions f
 JOIN learning_events e ON e.event_id=f.event_id JOIN learning_sessions s USING(session_id);
INSERT INTO student_portrait_snapshots(snapshot_id,student_id,version,computed_at,rule_version,input_hash,content_json)
 SELECT snapshot_id,student_id,version,strftime('%Y-%m-%dT%H:%M:%fZ',computed_at),
 COALESCE(NULLIF(json_extract(content_json,'$.ruleVersion'),''),'legacy-unknown'),input_hash,content_json
 FROM a_v7_student_portrait_snapshots;
INSERT INTO course_join_requests SELECT * FROM a_v7_course_join_requests;
INSERT INTO student_learning_targets SELECT * FROM a_v7_student_learning_targets;
INSERT INTO a_migration_check SELECT (SELECT count(*) FROM users)=(SELECT count(*) FROM a_v7_auth_users);
INSERT INTO a_migration_check SELECT (SELECT count(*) FROM learning_sessions)=(SELECT count(*) FROM a_v7_learning_sessions);
INSERT INTO a_migration_check SELECT (SELECT count(*) FROM learning_events)=(SELECT count(*) FROM a_v7_learning_evidence);
INSERT INTO a_migration_check SELECT (SELECT count(*) FROM learning_intervals)=(SELECT count(*) FROM a_v7_learning_intervals);
INSERT INTO a_migration_check SELECT (SELECT count(*) FROM video_progress)=(SELECT count(*) FROM a_v7_learning_progress);
INSERT INTO a_migration_check SELECT (SELECT count(*) FROM learning_completions)=(SELECT count(*) FROM a_v7_learning_completions);
INSERT INTO a_migration_check SELECT (SELECT count(*) FROM student_portrait_snapshots)=(SELECT count(*) FROM a_v7_student_portrait_snapshots);
INSERT INTO a_migration_check SELECT (SELECT count(*) FROM course_join_requests)=(SELECT count(*) FROM a_v7_course_join_requests);
INSERT INTO a_migration_check SELECT (SELECT count(*) FROM student_learning_targets)=(SELECT count(*) FROM a_v7_student_learning_targets);
DROP TABLE a_v7_course_join_requests;
DROP TABLE a_v7_student_learning_targets;
DROP TABLE a_v7_student_portrait_snapshots;
DROP TABLE a_v7_learning_completions;
DROP TABLE a_v7_learning_progress;
DROP TABLE a_v7_learning_intervals;
DROP TABLE a_v7_learning_evidence;
DROP TABLE a_v7_learning_sessions;
DROP TABLE a_v7_auth_users;

-- Historical NULL is immutable; it must never be guessed from today's C result.
CREATE TRIGGER new_session_revision_required BEFORE INSERT ON learning_sessions
WHEN NEW.understanding_revision IS NULL
BEGIN SELECT RAISE(ABORT,'new sessions require an understanding revision'); END;
CREATE TRIGGER session_course_section_matches BEFORE INSERT ON learning_sessions
WHEN NEW.source='course' AND NOT EXISTS(SELECT 1 FROM sections WHERE section_id=NEW.section_id AND course_id=NEW.course_id)
BEGIN SELECT RAISE(ABORT,'section does not belong to course'); END;
INSERT INTO a_migration_check SELECT NOT EXISTS(SELECT 1 FROM pragma_foreign_key_check);
DROP TABLE a_migration_check;
