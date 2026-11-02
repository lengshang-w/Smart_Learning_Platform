-- B: course organization. Course–week–section catalog, video binding,
-- course roster, canonical knowledge points and video–point mapping.
-- Quiz definitions are postponed this week and intentionally not modeled here.

CREATE TABLE courses (
    course_id TEXT PRIMARY KEY NOT NULL,
    name TEXT NOT NULL CHECK(length(trim(name)) > 0),
    teacher TEXT,
    status TEXT NOT NULL DEFAULT 'draft' CHECK(status IN ('draft','published','closed')),
    published_version INTEGER NOT NULL DEFAULT 0 CHECK(published_version >= 0),
    created_at TEXT NOT NULL,
    updated_at TEXT NOT NULL
) STRICT;

CREATE TABLE weeks (
    week_id TEXT PRIMARY KEY NOT NULL,
    course_id TEXT NOT NULL REFERENCES courses(course_id),
    title TEXT NOT NULL CHECK(length(trim(title)) > 0),
    sort_order INTEGER NOT NULL CHECK(sort_order >= 1),
    created_at TEXT NOT NULL,
    updated_at TEXT NOT NULL,
    UNIQUE(course_id, sort_order),
    UNIQUE(week_id, course_id)
) STRICT;

CREATE TABLE sections (
    section_id TEXT PRIMARY KEY NOT NULL,
    course_id TEXT NOT NULL,
    week_id TEXT NOT NULL,
    title TEXT NOT NULL CHECK(length(trim(title)) > 0),
    sort_order INTEGER NOT NULL CHECK(sort_order >= 1),
    video_ids_json TEXT NOT NULL DEFAULT '[]' CHECK(json_valid(video_ids_json)),
    required_video_ids_json TEXT NOT NULL DEFAULT '[]' CHECK(json_valid(required_video_ids_json)),
    status TEXT NOT NULL DEFAULT 'draft' CHECK(status IN ('draft','published','closed')),
    published_version INTEGER NOT NULL DEFAULT 0 CHECK(published_version >= 0),
    created_at TEXT NOT NULL,
    updated_at TEXT NOT NULL,
    UNIQUE(week_id, sort_order),
    FOREIGN KEY(week_id, course_id) REFERENCES weeks(week_id, course_id)
) STRICT;

CREATE TABLE course_rosters (
    course_id TEXT PRIMARY KEY NOT NULL REFERENCES courses(course_id),
    student_ids_json TEXT NOT NULL CHECK(json_valid(student_ids_json)),
    updated_at TEXT NOT NULL,
    updated_by TEXT
) STRICT;

CREATE TABLE knowledge_points (
    point_id TEXT PRIMARY KEY NOT NULL,
    course_id TEXT NOT NULL REFERENCES courses(course_id),
    name TEXT NOT NULL CHECK(length(trim(name)) > 0),
    sort_order INTEGER NOT NULL CHECK(sort_order >= 1),
    created_at TEXT NOT NULL,
    updated_at TEXT NOT NULL,
    UNIQUE(course_id, name),
    UNIQUE(course_id, sort_order)
) STRICT;

CREATE TABLE video_points (
    video_id TEXT NOT NULL REFERENCES videos(video_id),
    point_id TEXT NOT NULL REFERENCES knowledge_points(point_id),
    PRIMARY KEY(video_id, point_id)
) STRICT;

CREATE INDEX idx_weeks_course ON weeks(course_id);
CREATE INDEX idx_sections_week ON sections(week_id);
CREATE INDEX idx_sections_course ON sections(course_id);
CREATE INDEX idx_video_points_video ON video_points(video_id);
