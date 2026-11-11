-- An empty set and a category whose set has not yet been created are distinct.
ALTER TABLE course_categories ADD COLUMN knowledge_set_created_at TEXT;
UPDATE course_categories SET knowledge_set_created_at=created_at;

CREATE TRIGGER category_point_requires_set BEFORE INSERT ON knowledge_points
WHEN NEW.category_id IS NOT NULL AND NOT EXISTS (
    SELECT 1 FROM course_categories
    WHERE category_id=NEW.category_id AND knowledge_set_created_at IS NOT NULL
)
BEGIN
    SELECT RAISE(ABORT, 'Create the category knowledge set before adding points');
END;
