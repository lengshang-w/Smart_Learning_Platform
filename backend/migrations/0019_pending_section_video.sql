ALTER TABLE videos ADD COLUMN pending_section_id TEXT REFERENCES sections(section_id) ON DELETE SET NULL;

-- The pending destination is workflow state. Keep all published media metadata frozen.
DROP TRIGGER freeze_published_video;
CREATE TRIGGER freeze_published_video BEFORE UPDATE OF
    video_id,title,course_id,oss_bucket,oss_object_key,file_sha256,size_bytes,duration_ms,
    media_info_json,uploaded_by,created_at,updated_at,category_id,original_filename ON videos
WHEN EXISTS(SELECT 1 FROM video_understandings WHERE video_id=OLD.video_id
    AND review_status IN ('publishing','published'))
BEGIN
    SELECT RAISE(ABORT, 'Published video metadata is read-only');
END;
