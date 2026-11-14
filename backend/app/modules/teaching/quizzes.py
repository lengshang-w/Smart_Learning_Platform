"""Section quizzes and a read-only adapter for C's confirmed question bank."""
import json
from uuid import uuid4

from ...core.database import utc_now
from .errors import TeachingError


class QuestionBank:
    required = {'question_id', 'category_id', 'question_type', 'stem', 'options_json', 'answer_json', 'explanation'}

    @staticmethod
    def columns(c, table):
        # Table names are fixed by this adapter, never supplied by clients.
        return {r['name'] for r in c.execute(f'PRAGMA table_info({table})')}

    def status(self, c):
        columns = self.columns(c, 'questions')
        if not self.required <= columns:
            return {'ready': False, 'knowledgeReady': False,
                    'message': '题库暂未接入，暂时没有可选题目。'}
        linked = {'question_id', 'point_id'} <= self.columns(c, 'question_knowledge_points')
        return {'ready': True, 'knowledgeReady': linked,
                'message': '' if linked else '题目知识点关联暂未接入，题目仍可添加。'}

    def details(self, c, ids, category_id):
        if not ids or not self.status(c)['ready']:
            return {}
        slots = ','.join('?' for _ in ids)
        rows = c.execute(f'SELECT * FROM questions WHERE category_id=? AND question_id IN ({slots})',
                         [category_id, *ids]).fetchall()
        result = {}
        for row in rows:
            def decode(value):
                try:
                    return json.loads(value) if value is not None else None
                except (TypeError, ValueError):
                    return value
            answer = decode(row['answer_json'])
            result[row['question_id']] = {
                'questionId': row['question_id'], 'questionType': row['question_type'], 'stem': row['stem'],
                'options': decode(row['options_json']), 'answer': answer,
                'correctOptionIds': answer.get('correct_option_ids') if isinstance(answer, dict) else None,
                'explanation': row['explanation'], 'knowledgePoints': [], 'questionAvailable': True,
            }
        if self.status(c)['knowledgeReady']:
            points = c.execute(f'''SELECT q.question_id,p.point_id,p.name FROM question_knowledge_points q
                JOIN knowledge_points p ON p.point_id=q.point_id
                WHERE q.question_id IN ({slots}) AND p.category_id=? ORDER BY p.sort_order,p.point_id''',
                [*ids, category_id]).fetchall()
            for point in points:
                if point['question_id'] in result:
                    result[point['question_id']]['knowledgePoints'].append({'pointId': point['point_id'], 'name': point['name']})
        return result


class QuizService:
    def __init__(self, database, question_bank=None):
        self.db = database
        self.bank = question_bank or QuestionBank()

    @staticmethod
    def context(c, section_id, user_id):
        row = c.execute('''SELECT s.section_id,s.title,s.revision,co.course_id,co.category_id,
            co.name AS course_name,co.status,co.teacher_id FROM sections s
            JOIN courses co ON co.course_id=s.course_id WHERE s.section_id=?''', (section_id,)).fetchone()
        if not row:
            raise TeachingError('SECTION_NOT_FOUND', '小节不存在', 404)
        if row['teacher_id'] and row['teacher_id'] != user_id:
            raise TeachingError('COURSE_FORBIDDEN', '只能管理自己教授课程的测验', 403)
        return row

    def view(self, section_id, user_id):
        with self.db.connection() as c:
            context = self.context(c, section_id, user_id)
            quiz = c.execute('SELECT * FROM quizzes WHERE section_id=?', (section_id,)).fetchone()
            items = c.execute('SELECT * FROM quiz_items WHERE quiz_id=? ORDER BY sort_order,question_id',
                              (quiz['quiz_id'],)).fetchall() if quiz else []
            details = self.bank.details(c, [r['question_id'] for r in items], context['category_id'])
            return {'sectionId': section_id, 'sectionTitle': context['title'], 'courseId': context['course_id'],
                    'courseName': context['course_name'], 'categoryId': context['category_id'],
                    'editable': True, 'questionBank': self.bank.status(c),
                    'quiz': {'quizId': quiz['quiz_id'], 'title': quiz['title'],
                             'createdAt': quiz['created_at'], 'updatedAt': quiz['updated_at']} if quiz else None,
                    'items': [{**details.get(r['question_id'], {'questionId': r['question_id'],
                        'stem': '题库中暂未找到该题目', 'questionAvailable': False, 'knowledgePoints': []}),
                        'sortOrder': r['sort_order'], 'maxScore': r['max_score']} for r in items],
                    'totalScore': sum(r['max_score'] for r in items)}

    def candidates(self, section_id, user_id, keyword='', page=1, page_size=20):
        with self.db.connection() as c:
            context = self.context(c, section_id, user_id)
            status = self.bank.status(c)
            if not status['ready'] or not context['category_id']:
                return {'items': [], 'total': 0, 'page': page, 'pageSize': page_size,
                        'questionBank': status, 'message': status['message'] or '请先为课程绑定类别。'}
            clause = "category_id=? AND stem LIKE ? ESCAPE '\\'"
            escaped = keyword.replace('\\', '\\\\').replace('%', '\\%').replace('_', '\\_')
            params = (context['category_id'], f'%{escaped}%')
            total = c.execute(f'SELECT count(*) FROM questions WHERE {clause}', params).fetchone()[0]
            ids = [r[0] for r in c.execute(f'SELECT question_id FROM questions WHERE {clause} ORDER BY question_id LIMIT ? OFFSET ?',
                                          (*params, page_size, (page - 1) * page_size))]
            details = self.bank.details(c, ids, context['category_id'])
            assigned = {r[0] for r in c.execute('''SELECT i.question_id FROM quiz_items i JOIN quizzes q USING(quiz_id)
                WHERE q.section_id=?''', (section_id,))}
            return {'items': [{**details[qid], 'assigned': qid in assigned} for qid in ids],
                    'total': total, 'page': page, 'pageSize': page_size, 'questionBank': status, 'message': status['message']}

    def append(self, section_id, user_id, items):
        ids = [item.question_id for item in items]
        if len(ids) != len(set(ids)):
            raise TeachingError('DUPLICATE_QUESTION', '同一道题不能重复添加', 409)
        # Quiz maintenance is allowed for the course's teacher after publication too.
        # BEGIN IMMEDIATE serializes append order, quiz creation, and publication.
        with self.db.transaction() as c:
            context = self.context(c, section_id, user_id)
            if not context['category_id']:
                raise TeachingError('CATEGORY_REQUIRED', '请先为课程绑定类别', 409)
            if not self.bank.status(c)['ready']:
                raise TeachingError('QUESTION_BANK_UNAVAILABLE', '题库暂未接入，暂时无法新增测验题目', 409)
            details = self.bank.details(c, ids, context['category_id'])
            if len(details) != len(ids):
                raise TeachingError('QUESTION_NOT_FOUND', '所选题目不存在或不属于当前课程类别，请刷新后重试', 409)
            quiz = c.execute('SELECT * FROM quizzes WHERE section_id=?', (section_id,)).fetchone()
            now = utc_now()
            quiz_id = quiz['quiz_id'] if quiz else str(uuid4())
            if not quiz:
                c.execute('INSERT INTO quizzes(section_id,quiz_id,title,created_at,updated_at) VALUES(?,?,?,?,?)',
                          (section_id, quiz_id, f"{context['title']} · 小节测验", now, now))
            existing = {r[0] for r in c.execute('SELECT question_id FROM quiz_items WHERE quiz_id=?', (quiz_id,))}
            if existing.intersection(ids):
                raise TeachingError('QUESTION_ALREADY_ADDED', '部分题目已在测验中，请刷新后重新选择', 409)
            last = c.execute('SELECT COALESCE(MAX(sort_order),0) FROM quiz_items WHERE quiz_id=?', (quiz_id,)).fetchone()[0]
            c.executemany('INSERT INTO quiz_items(quiz_id,question_id,sort_order,max_score) VALUES(?,?,?,?)',
                          [(quiz_id, item.question_id, last + index + 1, item.max_score) for index, item in enumerate(items)])
            c.execute('UPDATE quizzes SET updated_at=? WHERE quiz_id=?', (now, quiz_id))
            c.execute('UPDATE sections SET revision=CASE WHEN revision>0 THEN revision+1 ELSE 0 END,updated_at=? WHERE section_id=?', (now, section_id))
            c.execute('UPDATE courses SET updated_at=? WHERE course_id=?', (now, context['course_id']))
        return self.view(section_id, user_id)
