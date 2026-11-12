"""Explicit, idempotent examples for the linear algebra question bank."""

import json

from ...core.database import utc_now


CATEGORY_ID = 'linear-algebra-test'
POINT_NAME = '空间直角坐标系'
EXAMPLES = (
    {
        'question_id': 'example-space-octant-multi-v1',
        'question_type': 'multiple_choice',
        'stem': '下列各点中，位于第六象限内的是（   ）.',
        'options': (
            ('A', '(-2,1,-3)'), ('B', '(-1,1,2)'), ('C', '(-1,-2,1)'),
            ('D', '(-1,1,-1)'), ('E', '(-1,-1,2)'),
        ),
        'correct_option_ids': ('A', 'D'),
        'explanation': '在空间直角坐标系中，第六象限内点的坐标符号特征是:x<0,y>0,z<0。只有A、D选项符合题意。',
    },
    {
        'question_id': 'example-x-axis-symmetry-single-v1',
        'question_type': 'single_choice',
        'stem': '点P(x,y,z)关于x轴的对称点是（   ）.',
        'options': (
            ('A', '(x,-y,z)'), ('B', '(x,y,-z)'),
            ('C', '(x,-y,-z)'), ('D', '(-x,-y,-z)'),
        ),
        'correct_option_ids': ('C',),
        'explanation': None,
    },
)


def seed_question_examples(database):
    """Insert the two examples only after the teacher account exists."""
    with database.transaction() as connection:
        teacher = connection.execute("""SELECT user_id FROM users
            WHERE username='teacher' AND role='teacher' AND status='active'""").fetchone()
        if teacher is None:
            raise ValueError('An active teacher account with username "teacher" is required')
        point = connection.execute("""SELECT point_id FROM knowledge_points
            WHERE category_id=? AND name=?""", (CATEGORY_ID, POINT_NAME)).fetchone()
        if point is None:
            raise ValueError('The linear algebra category needs the spatial coordinates point')

        for example in EXAMPLES:
            options = json.dumps(
                [{'option_id': option_id, 'text': text} for option_id, text in example['options']],
                ensure_ascii=False, separators=(',', ':'),
            )
            answer = json.dumps(
                {'correct_option_ids': list(example['correct_option_ids'])},
                ensure_ascii=False, separators=(',', ':'),
            )
            fields = (
                CATEGORY_ID, teacher['user_id'], example['question_type'], example['stem'],
                options, answer, example['explanation'], None, teacher['user_id'],
            )
            existing = connection.execute("""SELECT category_id,uploaded_by,question_type,stem,
                options_json,answer_json,explanation,grading_method,confirmed_by
                FROM questions WHERE question_id=?""", (example['question_id'],)).fetchone()
            if existing is None:
                connection.execute("""INSERT INTO questions (question_id,category_id,uploaded_by,
                    question_type,stem,options_json,answer_json,explanation,grading_method,
                    confirmed_by,confirmed_at) VALUES (?,?,?,?,?,?,?,?,?,?,?)""",
                    (example['question_id'], *fields, utc_now()))
            elif tuple(existing) != fields:
                raise ValueError(f'Existing question differs from example: {example["question_id"]}')

            linked = [row['point_id'] for row in connection.execute("""SELECT point_id
                FROM question_knowledge_points WHERE question_id=?""", (example['question_id'],))]
            if not linked:
                connection.execute("""INSERT INTO question_knowledge_points (question_id,point_id)
                    VALUES (?,?)""", (example['question_id'], point['point_id']))
            elif linked != [point['point_id']]:
                raise ValueError(f'Existing question points differ from example: {example["question_id"]}')
