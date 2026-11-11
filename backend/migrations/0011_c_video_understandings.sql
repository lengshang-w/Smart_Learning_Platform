-- The category service is owned by B. Use one stable test category until it exists.
ALTER TABLE videos ADD COLUMN category_id TEXT NOT NULL DEFAULT 'linear-algebra-test'
    CHECK (length(trim(category_id)) > 0);
ALTER TABLE videos ADD COLUMN original_filename TEXT
    CHECK (original_filename IS NULL OR length(trim(original_filename)) > 0);
CREATE INDEX idx_videos_category ON videos(category_id);

DROP TRIGGER task_success_requires_result;
DROP TRIGGER task_insert_cannot_be_successful;
DROP TRIGGER prevent_task_for_frozen_video_insert;
DROP TRIGGER prevent_task_for_frozen_video_update;
DROP TRIGGER freeze_published_video;

ALTER TABLE analysis_tasks RENAME TO video_analysis_tasks;

CREATE TABLE video_understandings (
    result_id TEXT NOT NULL UNIQUE,
    video_id TEXT PRIMARY KEY NOT NULL REFERENCES videos(video_id) ON DELETE RESTRICT,
    source_task_id TEXT NOT NULL UNIQUE,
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
    FOREIGN KEY(source_task_id, video_id) REFERENCES video_analysis_tasks(task_id, video_id) ON DELETE RESTRICT,
    FOREIGN KEY(source_call_id, source_task_id) REFERENCES model_calls(call_id, task_id) ON DELETE RESTRICT,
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
-- Keep the approved result, or an in-flight publication, ahead of old drafts.
-- Superseded rows remain in the automatic pre-migration backup.
INSERT INTO video_understandings (result_id,video_id,source_task_id,source_call_id,schema_version,content_json,revision,review_status,updated_by,created_at,updated_at,published_json_path,published_sha256,published_revision,published_by,published_at,publish_error)
SELECT result_id,video_id,task_id,source_call_id,schema_version,content_json,revision,review_status,updated_by,created_at,updated_at,published_json_path,published_sha256,published_revision,published_by,published_at,publish_error
FROM (
    SELECT *, row_number() OVER (
        PARTITION BY video_id
        ORDER BY CASE review_status WHEN 'published' THEN 0 WHEN 'publishing' THEN 1 ELSE 2 END,
            updated_at DESC, created_at DESC, result_id DESC
    ) AS priority
    FROM video_results
)
WHERE priority = 1;

DROP TABLE video_results;
CREATE INDEX idx_understandings_status ON video_understandings(review_status);

CREATE TRIGGER task_success_requires_result BEFORE UPDATE OF status ON video_analysis_tasks
WHEN NEW.status = 'succeeded' AND NOT EXISTS(SELECT 1 FROM video_understandings WHERE source_task_id = NEW.task_id)
BEGIN
    SELECT RAISE(ABORT, 'Successful analysis requires a persisted result');
END;
CREATE TRIGGER task_insert_cannot_be_successful BEFORE INSERT ON video_analysis_tasks
WHEN NEW.status = 'succeeded'
BEGIN
    SELECT RAISE(ABORT, 'New task cannot already be successful');
END;

CREATE TRIGGER prevent_task_for_frozen_video_insert BEFORE INSERT ON video_analysis_tasks
WHEN EXISTS(SELECT 1 FROM video_understandings WHERE video_id = NEW.video_id AND review_status IN ('publishing', 'published'))
BEGIN
    SELECT RAISE(ABORT, 'Video is publishing or published; reanalysis is forbidden');
END;
CREATE TRIGGER prevent_task_for_frozen_video_update BEFORE UPDATE ON video_analysis_tasks
WHEN NEW.status IN ('queued', 'running') AND EXISTS(
    SELECT 1 FROM video_understandings WHERE video_id = NEW.video_id AND review_status IN ('publishing', 'published'))
BEGIN
    SELECT RAISE(ABORT, 'Video is publishing or published; task cannot restart');
END;
CREATE TRIGGER result_starts_as_draft BEFORE INSERT ON video_understandings
WHEN NEW.review_status != 'draft'
BEGIN
    SELECT RAISE(ABORT, 'Result must start as draft');
END;
CREATE TRIGGER result_requires_successful_call BEFORE INSERT ON video_understandings
WHEN NOT EXISTS(SELECT 1 FROM model_calls WHERE call_id = NEW.source_call_id AND task_id = NEW.source_task_id AND status = 'succeeded')
BEGIN
    SELECT RAISE(ABORT, 'Result requires a successful model call');
END;
CREATE TRIGGER result_identity_is_immutable BEFORE UPDATE ON video_understandings
WHEN NEW.result_id IS NOT OLD.result_id OR NEW.video_id IS NOT OLD.video_id
 OR NEW.source_task_id IS NOT OLD.source_task_id OR NEW.source_call_id IS NOT OLD.source_call_id
 OR NEW.created_at IS NOT OLD.created_at
BEGIN
    SELECT RAISE(ABORT, 'Result identity cannot change');
END;
CREATE TRIGGER guard_result_transition BEFORE UPDATE ON video_understandings
WHEN (OLD.review_status = 'draft' AND NEW.review_status NOT IN ('draft', 'publishing'))
 OR (OLD.review_status = 'publishing' AND NEW.review_status NOT IN ('publishing', 'published'))
BEGIN
    SELECT RAISE(ABORT, 'Invalid review status transition');
END;
CREATE TRIGGER guard_publication_task BEFORE UPDATE OF review_status ON video_understandings
WHEN NEW.review_status IN ('publishing', 'published') AND (
    NOT EXISTS(SELECT 1 FROM video_analysis_tasks WHERE task_id = NEW.source_task_id AND status = 'succeeded')
    OR EXISTS(SELECT 1 FROM video_analysis_tasks WHERE video_id = NEW.video_id AND status IN ('queued', 'running')))
BEGIN
    SELECT RAISE(ABORT, 'Publication requires completed analysis and no active task');
END;
CREATE TRIGGER draft_revision_guard BEFORE UPDATE ON video_understandings
WHEN OLD.review_status = 'draft' AND (
    ((NEW.content_json IS NOT OLD.content_json OR NEW.schema_version IS NOT OLD.schema_version)
      AND NEW.revision != OLD.revision + 1)
    OR (NEW.content_json IS OLD.content_json AND NEW.schema_version IS OLD.schema_version
      AND NEW.revision != OLD.revision))
BEGIN
    SELECT RAISE(ABORT, 'Draft content changes require the next revision');
END;
CREATE TRIGGER freeze_publishing_content BEFORE UPDATE ON video_understandings
WHEN OLD.review_status = 'publishing' AND (
    NEW.content_json IS NOT OLD.content_json OR NEW.revision IS NOT OLD.revision
    OR NEW.schema_version IS NOT OLD.schema_version OR NEW.updated_by IS NOT OLD.updated_by)
BEGIN
    SELECT RAISE(ABORT, 'Publishing content is frozen');
END;
CREATE TRIGGER freeze_published_result BEFORE UPDATE ON video_understandings
WHEN OLD.review_status = 'published'
BEGIN
    SELECT RAISE(ABORT, 'Published result is read-only');
END;
CREATE TRIGGER prevent_frozen_result_delete BEFORE DELETE ON video_understandings
WHEN OLD.review_status IN ('publishing', 'published')
BEGIN
    SELECT RAISE(ABORT, 'Frozen result cannot be deleted');
END;
CREATE TRIGGER freeze_published_video BEFORE UPDATE ON videos
WHEN EXISTS(SELECT 1 FROM video_understandings WHERE video_id = OLD.video_id AND review_status IN ('publishing', 'published'))
BEGIN
    SELECT RAISE(ABORT, 'Published video metadata is read-only');
END;
