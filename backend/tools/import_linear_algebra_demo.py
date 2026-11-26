"""Import the repository's curated linear algebra course into the configured local database."""
import hashlib
import json
from contextlib import ExitStack
from uuid import UUID

from dotenv import load_dotenv

from backend.app.core.auth import AuthService
from backend.app.core.config import REPOSITORY_ROOT, Settings
from backend.app.core.database import Database
from backend.app.modules.resources.category import assign_test_category_owner

PACKAGE = REPOSITORY_ROOT / 'backend/data/linear_algebra_demo'
TABLES = (
    'courses', 'chapters', 'sections', 'videos', 'video_analysis_tasks', 'model_calls',
    'video_understandings', 'video_points', 'section_videos', 'questions', 'question_knowledge_points',
    'quizzes', 'quiz_items', 'course_roster_settings', 'course_memberships', 'course_join_requests',
    'learning_sessions', 'learning_events', 'learning_intervals', 'video_progress',
    'learning_completions', 'quiz_attempts', 'student_portrait_snapshots',
    'student_learning_paths', 'student_path_tasks', 'student_path_history',
)


def insert(c, table, row):
    names = ','.join(row)
    slots = ','.join('?' for _ in row)
    c.execute(f'INSERT INTO {table} ({names}) VALUES ({slots})', tuple(row.values()))


def add_row(c, table, row):
    if table == 'video_analysis_tasks':
        insert(c, table, {**row, 'status': 'running'})
    elif table == 'video_understandings':
        fields = ('published_at', 'published_by', 'published_revision', 'published_sha256', 'published_json_path')
        draft = dict.fromkeys(fields)
        insert(c, table, {**row, **draft, 'review_status': 'draft'})
        c.execute("UPDATE video_analysis_tasks SET status='succeeded' WHERE task_id=?", (row['source_task_id'],))
        c.execute("UPDATE video_understandings SET review_status='publishing' WHERE video_id=?", (row['video_id'],))
        assignments = ','.join(f'{key}=?' for key in fields)
        c.execute(f"UPDATE video_understandings SET review_status='published',{assignments} WHERE video_id=?",
                  tuple(row[key] for key in fields) + (row['video_id'],))
    else:
        insert(c, table, row)


def install_publication(directory, row, rollback, package=PACKAGE):
    filename = str(UUID(row['result_id'])) + '.json'
    data = (package / 'published' / filename).read_bytes()
    if hashlib.sha256(data).hexdigest() != row['published_sha256']:
        raise ValueError(f'正式 JSON 校验失败：{filename}')
    dest = directory / filename
    if dest.exists():
        if dest.read_bytes() != data:
            raise ValueError(f'已有不同的正式文件：{dest}')
        return
    with dest.open('xb') as output:
        rollback.callback(dest.unlink, missing_ok=True)
        output.write(data)


def import_demo(settings, package=PACKAGE):
    data = json.loads((package / 'data.json').read_text(encoding='utf-8'))
    if set(data) != set(TABLES):
        raise ValueError('数据包表清单不匹配')
    db = Database(settings)
    db.initialize()
    AuthService(db).initialize()
    assign_test_category_owner(db)
    inserted = 0
    with ExitStack() as rollback, db.transaction() as c:
        for table in TABLES:
            columns = list(c.execute(f'PRAGMA table_info({table})'))
            keys = [col['name'] for col in columns if col['pk']]
            names = {col['name'] for col in columns}
            where = ' AND '.join(f'{key}=?' for key in keys)
            revision_guard = None
            if table == 'learning_sessions':
                # Legacy sessions have no recorded revision. Restore the original
                # insert guard in this same transaction before releasing the lock.
                revision_guard = c.execute("SELECT sql FROM sqlite_master WHERE type='trigger' "
                                           "AND name='new_session_revision_required'").fetchone()[0]
                c.execute('DROP TRIGGER new_session_revision_required')
            for row in data[table]:
                if table == 'model_calls':
                    # Pre-0027 packages duplicated task inputs in every call.
                    # The original task snapshot is imported separately.
                    row = {key: value for key, value in row.items() if key != 'request_snapshot_json'}
                if not keys or not set(row) <= names:
                    raise ValueError(f'{table} 字段不匹配，请使用与数据包配套的代码版本')
                identity = tuple(row[key] for key in keys)
                existing = c.execute(f'SELECT * FROM {table} WHERE {where}', identity).fetchone()
                if existing:
                    if any(existing[key] != value for key, value in row.items()):
                        raise ValueError(f'{table} 已有不同记录 {identity}；本次导入已取消')
                    continue
                add_row(c, table, row)
                inserted += 1
            if revision_guard:
                c.execute(revision_guard)
        if c.execute('PRAGMA foreign_key_check').fetchone():
            raise ValueError('导入后外键检查失败')
        for row in data['video_understandings']:
            install_publication(settings.resources_path / 'published', row, rollback, package)
        # Commit before releasing file cleanup callbacks.
        c.commit()
        rollback.pop_all()
    return inserted


if __name__ == '__main__':
    load_dotenv(REPOSITORY_ROOT / 'backend/.env', override=False)
    settings = Settings.from_environment()
    count = import_demo(settings)
    print(f'导入成功：{settings.database_path}，本次新增 {count} 行。')
