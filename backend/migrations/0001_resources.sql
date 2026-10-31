CREATE TABLE videos (
    video_id TEXT PRIMARY KEY NOT NULL,
    title TEXT NOT NULL CHECK(length(trim(title)) > 0),
    course_id TEXT DEFAULT NULL CHECK(course_id IS NULL OR length(trim(course_id)) > 0),
    oss_bucket TEXT NOT NULL,
    oss_object_key TEXT NOT NULL,
    file_sha256 TEXT NOT NULL CHECK(length(file_sha256) = 64),
    size_bytes INTEGER NOT NULL CHECK(size_bytes > 0),
    duration_ms INTEGER NOT NULL CHECK(duration_ms > 0),
    media_info_json TEXT NOT NULL CHECK(json_valid(media_info_json) AND json_type(media_info_json) = 'object'),
    uploaded_by TEXT NOT NULL,
    created_at TEXT NOT NULL,
    updated_at TEXT NOT NULL,
    UNIQUE(oss_bucket, oss_object_key)
) STRICT;
CREATE INDEX idx_videos_sha256 ON videos(file_sha256);

CREATE TABLE analysis_tasks (
    task_id TEXT PRIMARY KEY NOT NULL,
    video_id TEXT NOT NULL REFERENCES videos(video_id) ON DELETE RESTRICT,
    request_key TEXT NOT NULL UNIQUE,
    requested_by TEXT NOT NULL,
    trigger_type TEXT NOT NULL CHECK(trigger_type IN ('initial', 'reanalyze')),
    previous_task_id TEXT DEFAULT NULL REFERENCES analysis_tasks(task_id) ON DELETE RESTRICT,
    input_snapshot_json TEXT NOT NULL CHECK(json_valid(input_snapshot_json) AND json_type(input_snapshot_json) = 'object'),
    status TEXT NOT NULL DEFAULT 'queued' CHECK(status IN ('queued', 'running', 'succeeded', 'failed', 'interrupted')),
    created_at TEXT NOT NULL,
    started_at TEXT,
    finished_at TEXT,
    error_code TEXT,
    error_message TEXT,
    UNIQUE(task_id, video_id)
) STRICT;
CREATE UNIQUE INDEX uq_active_task_per_video ON analysis_tasks(video_id) WHERE status IN ('queued', 'running');
CREATE INDEX idx_tasks_video ON analysis_tasks(video_id);
CREATE INDEX idx_tasks_status_created ON analysis_tasks(status, created_at);

CREATE TABLE model_calls (
    call_id TEXT PRIMARY KEY NOT NULL,
    task_id TEXT NOT NULL REFERENCES analysis_tasks(task_id) ON DELETE RESTRICT,
    call_no INTEGER NOT NULL CHECK(call_no >= 1),
    model TEXT NOT NULL,
    prompt_version TEXT NOT NULL,
    request_snapshot_json TEXT NOT NULL CHECK(json_valid(request_snapshot_json) AND json_type(request_snapshot_json) = 'object'),
    status TEXT NOT NULL CHECK(status IN ('running', 'succeeded', 'failed', 'interrupted')),
    provider_request_id TEXT,
    started_at TEXT NOT NULL,
    finished_at TEXT,
    elapsed_ms INTEGER CHECK(elapsed_ms IS NULL OR elapsed_ms >= 0),
    usage_json TEXT CHECK(usage_json IS NULL OR (json_valid(usage_json) AND json_type(usage_json) = 'object')),
    raw_response_path TEXT,
    error_code TEXT,
    error_message TEXT,
    UNIQUE(task_id, call_no),
    UNIQUE(call_id, task_id)
) STRICT;

CREATE TABLE video_results (
    result_id TEXT PRIMARY KEY NOT NULL,
    video_id TEXT NOT NULL REFERENCES videos(video_id) ON DELETE RESTRICT,
    task_id TEXT NOT NULL UNIQUE,
    source_call_id TEXT NOT NULL,
    schema_version INTEGER NOT NULL DEFAULT 1 CHECK(schema_version >= 1),
    content_json TEXT NOT NULL CHECK(json_valid(content_json) AND json_type(content_json) = 'object'),
    revision INTEGER NOT NULL DEFAULT 1 CHECK(revision >= 1),
    review_status TEXT NOT NULL DEFAULT 'draft' CHECK(review_status IN ('draft', 'publishing', 'published')),
    updated_by TEXT NOT NULL,
    created_at TEXT NOT NULL,
    updated_at TEXT NOT NULL,
    published_json_path TEXT,
    published_sha256 TEXT CHECK(published_sha256 IS NULL OR length(published_sha256) = 64),
    published_revision INTEGER CHECK(published_revision IS NULL OR published_revision >= 1),
    published_by TEXT,
    published_at TEXT,
    publish_error TEXT,
    FOREIGN KEY(task_id, video_id) REFERENCES analysis_tasks(task_id, video_id) ON DELETE RESTRICT,
    FOREIGN KEY(source_call_id, task_id) REFERENCES model_calls(call_id, task_id) ON DELETE RESTRICT,
    CHECK (
        (review_status = 'published' AND
         published_json_path IS NOT NULL AND length(published_json_path) > 0 AND
         published_sha256 IS NOT NULL AND published_revision IS NOT NULL AND
         published_revision = revision AND published_by IS NOT NULL AND
         length(published_by) > 0 AND published_at IS NOT NULL AND publish_error IS NULL)
        OR
        (review_status IN ('draft', 'publishing') AND published_json_path IS NULL AND
         published_sha256 IS NULL AND published_revision IS NULL AND
         published_by IS NULL AND published_at IS NULL)
    )
) STRICT;
CREATE UNIQUE INDEX uq_published_result_per_video ON video_results(video_id) WHERE review_status = 'published';
CREATE UNIQUE INDEX uq_publication_per_video ON video_results(video_id) WHERE review_status IN ('publishing', 'published');
CREATE INDEX idx_results_status ON video_results(review_status);
CREATE INDEX idx_results_video ON video_results(video_id);

CREATE TRIGGER task_success_requires_result BEFORE UPDATE OF status ON analysis_tasks
WHEN NEW.status = 'succeeded' AND NOT EXISTS(SELECT 1 FROM video_results WHERE task_id = NEW.task_id)
BEGIN
    SELECT RAISE(ABORT, 'Successful analysis requires a persisted result');
END;
CREATE TRIGGER task_insert_cannot_be_successful BEFORE INSERT ON analysis_tasks
WHEN NEW.status = 'succeeded'
BEGIN
    SELECT RAISE(ABORT, 'New task cannot already be successful');
END;

CREATE TRIGGER prevent_task_for_frozen_video_insert BEFORE INSERT ON analysis_tasks
WHEN EXISTS(SELECT 1 FROM video_results WHERE video_id = NEW.video_id AND review_status IN ('publishing', 'published'))
BEGIN
    SELECT RAISE(ABORT, 'Video is publishing or published; reanalysis is forbidden');
END;
CREATE TRIGGER prevent_task_for_frozen_video_update BEFORE UPDATE ON analysis_tasks
WHEN NEW.status IN ('queued', 'running') AND EXISTS(
    SELECT 1 FROM video_results WHERE video_id = NEW.video_id AND review_status IN ('publishing', 'published'))
BEGIN
    SELECT RAISE(ABORT, 'Video is publishing or published; task cannot restart');
END;
CREATE TRIGGER result_starts_as_draft BEFORE INSERT ON video_results
WHEN NEW.review_status != 'draft'
BEGIN
    SELECT RAISE(ABORT, 'Result must start as draft');
END;
CREATE TRIGGER result_requires_successful_call BEFORE INSERT ON video_results
WHEN NOT EXISTS(SELECT 1 FROM model_calls WHERE call_id = NEW.source_call_id AND task_id = NEW.task_id AND status = 'succeeded')
BEGIN
    SELECT RAISE(ABORT, 'Result requires a successful model call');
END;
CREATE TRIGGER result_identity_is_immutable BEFORE UPDATE ON video_results
WHEN NEW.result_id IS NOT OLD.result_id OR NEW.video_id IS NOT OLD.video_id
 OR NEW.task_id IS NOT OLD.task_id OR NEW.source_call_id IS NOT OLD.source_call_id
 OR NEW.created_at IS NOT OLD.created_at
BEGIN
    SELECT RAISE(ABORT, 'Result identity cannot change');
END;
CREATE TRIGGER guard_result_transition BEFORE UPDATE ON video_results
WHEN (OLD.review_status = 'draft' AND NEW.review_status NOT IN ('draft', 'publishing'))
 OR (OLD.review_status = 'publishing' AND NEW.review_status NOT IN ('publishing', 'published'))
BEGIN
    SELECT RAISE(ABORT, 'Invalid review status transition');
END;
CREATE TRIGGER guard_publication_task BEFORE UPDATE OF review_status ON video_results
WHEN NEW.review_status IN ('publishing', 'published') AND (
    NOT EXISTS(SELECT 1 FROM analysis_tasks WHERE task_id = NEW.task_id AND status = 'succeeded')
    OR EXISTS(SELECT 1 FROM analysis_tasks WHERE video_id = NEW.video_id AND status IN ('queued', 'running')))
BEGIN
    SELECT RAISE(ABORT, 'Publication requires completed analysis and no active task');
END;
CREATE TRIGGER draft_revision_guard BEFORE UPDATE ON video_results
WHEN OLD.review_status = 'draft' AND (
    ((NEW.content_json IS NOT OLD.content_json OR NEW.schema_version IS NOT OLD.schema_version)
      AND NEW.revision != OLD.revision + 1)
    OR (NEW.content_json IS OLD.content_json AND NEW.schema_version IS OLD.schema_version
      AND NEW.revision != OLD.revision))
BEGIN
    SELECT RAISE(ABORT, 'Draft content changes require the next revision');
END;
CREATE TRIGGER freeze_publishing_content BEFORE UPDATE ON video_results
WHEN OLD.review_status = 'publishing' AND (
    NEW.content_json IS NOT OLD.content_json OR NEW.revision IS NOT OLD.revision
    OR NEW.schema_version IS NOT OLD.schema_version OR NEW.updated_by IS NOT OLD.updated_by)
BEGIN
    SELECT RAISE(ABORT, 'Publishing content is frozen');
END;
CREATE TRIGGER freeze_published_result BEFORE UPDATE ON video_results
WHEN OLD.review_status = 'published'
BEGIN
    SELECT RAISE(ABORT, 'Published result is read-only');
END;
CREATE TRIGGER prevent_frozen_result_delete BEFORE DELETE ON video_results
WHEN OLD.review_status IN ('publishing', 'published')
BEGIN
    SELECT RAISE(ABORT, 'Frozen result cannot be deleted');
END;
CREATE TRIGGER freeze_published_video BEFORE UPDATE ON videos
WHEN EXISTS(SELECT 1 FROM video_results WHERE video_id = OLD.video_id AND review_status IN ('publishing', 'published'))
BEGIN
    SELECT RAISE(ABORT, 'Published video metadata is read-only');
END;
