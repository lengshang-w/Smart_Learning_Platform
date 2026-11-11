"""Bootstrap ownership of the seeded course category in local installations."""

TEST_CATEGORY_ID = 'linear-algebra-test'


def assign_test_category_owner(database):
    """Fresh databases register demo users after SQL migrations."""
    with database.transaction() as connection:
        connection.execute("""UPDATE course_categories SET owner_teacher_id=(
            SELECT user_id FROM users WHERE username='teacher' AND role='teacher' AND status='active')
            WHERE category_id=? AND owner_teacher_id IS NULL""", (TEST_CATEGORY_ID,))
