"""Idempotently prepare the requested local course: 线性代数类 / 线性代数 / 1 / 2.

Run from the repository root: python -m backend.tools.seed_linear_algebra_course
Existing courses, sections and resources are retained. No question bank is seeded.
"""
import json
from uuid import uuid4

from backend.app.core.auth import AuthService
from backend.app.core.config import Settings
from backend.app.core.database import Database, utc_now


def seed(database):
    now = utc_now()
    with database.transaction() as c:
        teacher = c.execute("SELECT user_id FROM users WHERE username='teacher' AND role='teacher'").fetchone()
        if not teacher:
            raise RuntimeError('请先创建演示教师账号')
        category = c.execute("SELECT category_id FROM course_categories WHERE category_id='linear-algebra-test'").fetchone()
        if not category:
            raise RuntimeError('缺少线性代数类，请先完成数据库迁移')
        courses = c.execute("SELECT * FROM courses WHERE name='线性代数' ORDER BY created_at").fetchall()
        if len(courses) > 1:
            raise RuntimeError('存在多门同名课程，请先明确需要初始化的课程')
        course_id = courses[0]['course_id'] if courses else str(uuid4())
        if not courses:
            c.execute('''INSERT INTO courses(course_id,name,status,published_version,category_id,teacher_id,created_at,updated_at)
                VALUES(?,?,'draft',0,?,?,?,?)''', (course_id, '线性代数', category[0], teacher[0], now, now))
        else:
            if courses[0]['category_id'] not in (None, category[0]):
                raise RuntimeError('现有课程已归入其他类别，未修改')
            if courses[0]['category_id'] is None:
                mismatched = c.execute('''SELECT 1 FROM section_videos sv JOIN sections s USING(section_id)
                    JOIN videos v USING(video_id) WHERE s.course_id=? AND v.category_id!=? LIMIT 1''', (course_id, category[0])).fetchone()
                if mismatched:
                    raise RuntimeError('已有视频属于其他类别，未修改课程类别')
                c.execute('UPDATE courses SET category_id=?,updated_at=? WHERE course_id=?', (category[0], now, course_id))
        chapter = c.execute("SELECT chapter_id FROM chapters WHERE course_id=? AND title='1' ORDER BY sort_order LIMIT 1", (course_id,)).fetchone()
        chapter_id = chapter[0] if chapter else str(uuid4())
        if not chapter:
            if courses and courses[0]['status'] == 'published':
                raise RuntimeError('需新增章，请先下架课程；此次事务未修改数据')
            order = c.execute('SELECT COALESCE(MAX(sort_order),0)+1 FROM chapters WHERE course_id=?', (course_id,)).fetchone()[0]
            c.execute('INSERT INTO chapters(chapter_id,course_id,title,sort_order,created_at,updated_at) VALUES(?,?,?,?,?,?)', (chapter_id, course_id, '1', order, now, now))
        section = c.execute("SELECT section_id FROM sections WHERE chapter_id=? AND title='2' ORDER BY sort_order LIMIT 1", (chapter_id,)).fetchone()
        section_id = section[0] if section else str(uuid4())
        if not section:
            if courses and courses[0]['status'] == 'published':
                raise RuntimeError('需新增小节，请先下架课程；此次事务未修改数据')
            order = c.execute('SELECT COALESCE(MAX(sort_order),0)+1 FROM sections WHERE chapter_id=?', (chapter_id,)).fetchone()[0]
            c.execute('INSERT INTO sections(section_id,course_id,chapter_id,title,sort_order,revision,created_at,updated_at) VALUES(?,?,?,?,?,0,?,?)',
                      (section_id, course_id, chapter_id, '2', order, now, now))
        return {'courseId': course_id, 'sectionId': section_id}


def main():
    from dotenv import load_dotenv
    from backend.app.core.config import REPOSITORY_ROOT
    load_dotenv(REPOSITORY_ROOT / 'backend' / '.env', override=False)
    database = Database(Settings.from_environment())
    database.initialize()
    AuthService(database).initialize()
    print(json.dumps(seed(database), ensure_ascii=True))


if __name__ == '__main__':
    main()
