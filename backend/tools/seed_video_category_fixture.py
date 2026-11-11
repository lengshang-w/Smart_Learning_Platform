"""Create reproducible video category data in a dedicated local test database."""
from secrets import token_hex

from backend.app.core.auth import AuthService, DEMO_ACCOUNTS, password_hash
from backend.app.core.config import REPOSITORY_ROOT, Settings
from backend.app.core.database import Database, utc_now
from backend.app.modules.resources.category import assign_test_category_owner


def main():
    root = REPOSITORY_ROOT / '.runtime' / 'video-category-fixture'
    database = Database(Settings(root, root / 'platform.sqlite3'))
    database.initialize()
    AuthService(database).initialize()
    assign_test_category_owner(database)
    password = next(account['password'] for account in DEMO_ACCOUNTS if account['role'] == 'teacher')
    salt, now = token_hex(16), utc_now()
    with database.transaction() as connection:
        connection.execute("""INSERT INTO users
            (user_id,username,role,name,password_salt,password_hash,created_at_source,created_at,updated_at)
            VALUES ('fixture-teacher-2','teacher2','teacher','联调教师 2',?,?,'account_created',?,?)
            ON CONFLICT(user_id) DO NOTHING""", (salt, password_hash(password, salt), now, now))
        connection.execute("""INSERT INTO course_categories
            (category_id,name,knowledge_set_name,owner_teacher_id,created_at,knowledge_set_created_at)
            VALUES ('fixture-probability','概率论（联调）','概率论知识点集（联调）','fixture-teacher-2',?,?)
            ON CONFLICT(category_id) DO NOTHING""", (now, now))
        if not connection.execute('SELECT 1 FROM knowledge_points WHERE point_id=?', ('fixture-conditional-probability',)).fetchone():
            connection.execute("""INSERT INTO knowledge_points
                (point_id,category_id,name,sort_order,created_by,created_at,updated_at)
                VALUES ('fixture-conditional-probability','fixture-probability','条件概率',1,'fixture-teacher-2',?,?)""",
                (now, now))
    print(database.settings.database_path)


if __name__ == '__main__':
    main()
