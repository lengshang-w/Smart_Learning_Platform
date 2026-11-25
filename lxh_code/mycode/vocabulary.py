"""Read the platform's canonical knowledge points without modifying its database."""
import os
from pathlib import Path
import sqlite3


def load_candidates(database_path=None):
    if database_path is None:
        root = Path(__file__).resolve().parents[2]
        from dotenv import load_dotenv
        load_dotenv(root / 'backend/.env', override=False)
        path = Path(os.getenv('DATABASE_PATH', '.runtime/platform.sqlite3'))
        database_path = path if path.is_absolute() else root / path
    with sqlite3.connect(Path(database_path).resolve().as_uri() + '?mode=ro', uri=True) as connection:
        connection.row_factory = sqlite3.Row
        rows = connection.execute('''SELECT p.point_id,p.name,coalesce(p.category_id,c.category_id) AS category_id
            FROM knowledge_points p LEFT JOIN courses c ON c.course_id=p.course_id
            ORDER BY coalesce(p.category_id,c.category_id),p.sort_order,p.point_id''').fetchall()
    result = [dict(row) for row in rows]
    if not result:
        raise ValueError('知识点表为空，请先维护正式知识点')
    return result


def assign_point(paragraph, candidates):
    """Resolve an ID (or an unambiguous canonical name); never invent a point."""
    identifier = paragraph.get('knowledge_point_id')
    matches = [p for p in candidates if p['point_id'] == identifier] if identifier else [
        p for p in candidates if p['name'] == paragraph.get('knowledge_point')]
    if len(matches) != 1:
        raise ValueError('knowledge_point_id 必须选自本次提供的正式候选知识点')
    point = matches[0]
    return {**paragraph, 'knowledge_point_id': point['point_id'],
            'knowledge_point': point['name'], 'category_id': point['category_id']}


def is_canonical(paragraph, candidates):
    try:
        assigned = assign_point(paragraph, candidates)
        return all(assigned.get(key) == paragraph.get(key) for key in
                   ('knowledge_point_id', 'knowledge_point', 'category_id'))
    except ValueError:
        return False
