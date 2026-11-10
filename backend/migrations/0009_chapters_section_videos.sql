-- Preserve existing IDs and A's immutable session/context history.
ALTER TABLE weeks RENAME TO chapters;
ALTER TABLE chapters RENAME COLUMN week_id TO chapter_id;
ALTER TABLE sections RENAME COLUMN week_id TO chapter_id;
CREATE TABLE section_videos (
 section_id TEXT NOT NULL REFERENCES sections(section_id) ON DELETE RESTRICT,
 video_id TEXT NOT NULL REFERENCES videos(video_id) ON DELETE RESTRICT,
 sort_order INTEGER NOT NULL CHECK(sort_order>=1),
 is_required INTEGER NOT NULL CHECK(is_required IN (0,1)),
 PRIMARY KEY(section_id,video_id),
 UNIQUE(section_id,sort_order)
) STRICT;
CREATE TEMP TABLE binding_check(ok INTEGER NOT NULL CHECK(ok=1));
INSERT INTO binding_check SELECT NOT EXISTS(
 SELECT 1 FROM sections s,json_each(s.required_video_ids_json) r
 WHERE NOT EXISTS(SELECT 1 FROM json_each(s.video_ids_json) v WHERE v.value=r.value));
INSERT INTO section_videos
 SELECT s.section_id,v.value,CAST(v.key AS INTEGER)+1,
 EXISTS(SELECT 1 FROM json_each(s.required_video_ids_json) r WHERE r.value=v.value)
 FROM sections s,json_each(s.video_ids_json) v;
ALTER TABLE sections DROP COLUMN video_ids_json;
ALTER TABLE sections DROP COLUMN required_video_ids_json;
-- Read projection for the existing teacher editor; JSON is derived, never stored twice.
CREATE VIEW teaching_sections AS SELECT s.*,
 (SELECT json_group_array(video_id) FROM (SELECT video_id FROM section_videos v WHERE v.section_id=s.section_id ORDER BY sort_order)) AS video_ids_json,
 (SELECT json_group_array(video_id) FROM (SELECT video_id FROM section_videos v WHERE v.section_id=s.section_id AND is_required=1 ORDER BY sort_order)) AS required_video_ids_json
 FROM sections s;
DROP TABLE binding_check;
