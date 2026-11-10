-- Current membership is a relationship, not an editable JSON list.
CREATE TABLE course_memberships (
 course_id TEXT NOT NULL REFERENCES courses(course_id),
 student_id TEXT NOT NULL REFERENCES users(user_id),
 status TEXT NOT NULL CHECK(status IN ('active','left','removed')),
 join_source TEXT NOT NULL CHECK(join_source IN ('application','teacher','legacy')),
 joined_at TEXT NOT NULL,
 left_at TEXT,
 updated_at TEXT NOT NULL,
 updated_by TEXT NOT NULL,
 revision INTEGER NOT NULL CHECK(revision>=1),
 PRIMARY KEY(course_id,student_id),
 CHECK((status='active' AND left_at IS NULL) OR (status!='active' AND left_at IS NOT NULL))
) STRICT;
CREATE TEMP TABLE membership_check(ok INTEGER CHECK(ok=1));
INSERT INTO membership_check SELECT NOT EXISTS(
 SELECT 1 FROM course_rosters r,json_each(r.student_ids_json) j
 LEFT JOIN users u ON u.user_id=j.value WHERE u.user_id IS NULL OR u.role!='student');
INSERT INTO course_memberships
 SELECT DISTINCT r.course_id,j.value,'active','legacy',r.updated_at,NULL,r.updated_at,COALESCE(r.updated_by,'legacy'),1
 FROM course_rosters r,json_each(r.student_ids_json) j;
CREATE TABLE course_roster_settings (
 course_id TEXT PRIMARY KEY NOT NULL REFERENCES courses(course_id),
 updated_at TEXT NOT NULL,
 updated_by TEXT
) STRICT;
INSERT INTO course_roster_settings SELECT course_id,updated_at,updated_by FROM course_rosters;
DROP TABLE course_rosters;
CREATE VIEW course_rosters AS SELECT s.course_id,
 (SELECT json_group_array(student_id) FROM (SELECT student_id FROM course_memberships m WHERE m.course_id=s.course_id AND m.status='active' ORDER BY student_id)) AS student_ids_json,
 s.updated_at,s.updated_by FROM course_roster_settings s;
ALTER TABLE course_join_requests RENAME TO legacy_join_requests;
DROP INDEX join_one_pending;
CREATE TABLE course_join_requests (
 request_id TEXT PRIMARY KEY NOT NULL,
 course_id TEXT NOT NULL REFERENCES courses(course_id),
 student_id TEXT NOT NULL REFERENCES users(user_id),
 status TEXT NOT NULL CHECK(status IN ('pending','approved','rejected','cancelled')),
 created_at TEXT NOT NULL,
 reviewed_at TEXT,
 reviewed_by TEXT REFERENCES users(user_id)
) STRICT;
INSERT INTO course_join_requests SELECT * FROM legacy_join_requests;
DROP TABLE legacy_join_requests;
CREATE UNIQUE INDEX join_one_pending ON course_join_requests(course_id,student_id) WHERE status='pending';
CREATE INDEX membership_student_status ON course_memberships(student_id,status);
DROP TABLE membership_check;
