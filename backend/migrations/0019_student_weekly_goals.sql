-- A weekly goal can outlive a student's active enrollment in its course.
CREATE TABLE student_weekly_goals (
    student_id TEXT NOT NULL REFERENCES users(user_id),
    week_key TEXT NOT NULL,
    course_id TEXT NOT NULL,
    course_title TEXT NOT NULL,
    PRIMARY KEY(student_id, week_key, course_id)
) STRICT;
