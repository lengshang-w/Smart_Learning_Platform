"""Assign legacy courses without a teacher to the demo teacher (local demo data).

Usage:
    python -m backend.tools.assign_course_teacher [db_path] [teacher_user_id]
Defaults to .runtime/platform.sqlite3 and demo-teacher.
"""
import sqlite3
import sys
from pathlib import Path


def main(argv):
    db = Path(argv[1]) if len(argv) > 1 else Path('.runtime/platform.sqlite3')
    teacher = argv[2] if len(argv) > 2 else 'demo-teacher'
    if not db.is_file():
        print(f'数据库不存在: {db}')
        return 1
    with sqlite3.connect(db) as connection:
        rows = connection.execute(
            "SELECT course_id, name FROM courses WHERE teacher_id IS NULL OR teacher_id = ''").fetchall()
        connection.execute(
            "UPDATE courses SET teacher_id = ?, updated_at = strftime('%Y-%m-%dT%H:%M:%fZ','now') "
            "WHERE teacher_id IS NULL OR teacher_id = ''", (teacher,))
        connection.commit()
    print(f'已归属 {len(rows)} 门课程给 {teacher}')
    for course_id, name in rows:
        print(f'  - {course_id}  {name}')
    return 0


if __name__ == '__main__':
    raise SystemExit(main(sys.argv))
