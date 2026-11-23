CREATE TABLE student_stage_goal_history (
 student_id TEXT NOT NULL,
 goal_id TEXT NOT NULL,
 revision INTEGER NOT NULL,
 snapshot_json TEXT NOT NULL CHECK(json_valid(snapshot_json)),
 changed_at TEXT NOT NULL,
 PRIMARY KEY(student_id,goal_id,revision),
 FOREIGN KEY(student_id,goal_id) REFERENCES student_stage_goals(student_id,goal_id)
) STRICT;
INSERT INTO student_stage_goal_history
SELECT student_id,goal_id,revision,json_object('courseId',course_id,'chapterIds',json(chapter_ids_json),
 'dueDate',due_date,'status',status,'revision',revision,'baseline',json('true')),updated_at
FROM student_stage_goals WHERE source='student';
CREATE TRIGGER student_goal_history_no_update BEFORE UPDATE ON student_stage_goal_history
BEGIN SELECT RAISE(ABORT,'Goal history is immutable'); END;
CREATE TRIGGER student_goal_history_no_delete BEFORE DELETE ON student_stage_goal_history
BEGIN SELECT RAISE(ABORT,'Goal history is immutable'); END;
