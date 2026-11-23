"""Confirmed shared questions for one course category."""

import json
from uuid import uuid4

from ...core.database import utc_now
from .uploads import UploadError


class QuestionService:
    def __init__(self, database):
        self.database = database

    @staticmethod
    def category(connection, category_id):
        if not connection.execute('SELECT 1 FROM course_categories WHERE category_id=?', (category_id,)).fetchone():
            raise UploadError('CATEGORY_NOT_FOUND', '课程类别不存在', 404)

    @staticmethod
    def detail_row(row):
        return {
            'questionId': row['question_id'], 'categoryId': row['category_id'],
            'questionType': row['question_type'], 'stem': row['stem'],
            'options': json.loads(row['options_json']),
            'correctOptionIds': json.loads(row['answer_json'])['correct_option_ids'],
            'explanation': row['explanation'], 'gradingMethod': row['grading_method'],
            'uploadedBy': row['uploaded_by'], 'uploaderName': row['uploader_name'],
            'confirmedBy': row['confirmed_by'], 'confirmedAt': row['confirmed_at'],
        }

    def list(self, category_id, *, question_type=None, point_id=None, question_id='', uploaded_by=None,
             page=1, page_size=20):
        if page < 1 or not 1 <= page_size <= 100 or len(question_id) > 128:
            raise UploadError('INVALID_QUERY', '分页或题目 ID 筛选条件不合法', 422)
        if question_type not in (None, '', 'single_choice', 'multiple_choice'):
            raise UploadError('INVALID_QUERY', '题型筛选条件不合法', 422)
        with self.database.connection() as connection:
            self.category(connection, category_id)
            where = ['q.category_id=?']
            params = [category_id]
            if question_type:
                where.append('q.question_type=?'); params.append(question_type)
            if point_id:
                where.append('EXISTS(SELECT 1 FROM question_knowledge_points qp WHERE qp.question_id=q.question_id AND qp.point_id=?)')
                params.append(point_id)
            if question_id.strip():
                where.append('instr(q.question_id,?)>0'); params.append(question_id.strip())
            if uploaded_by:
                where.append('q.uploaded_by=?'); params.append(uploaded_by)
            base = ' FROM questions q JOIN users u ON u.user_id=q.uploaded_by WHERE ' + ' AND '.join(where)
            total = connection.execute('SELECT count(*)' + base, params).fetchone()[0]
            rows = connection.execute('''SELECT q.question_id,q.question_type,q.stem,q.uploaded_by,
                u.name AS uploader_name,q.confirmed_at''' + base +
                ' ORDER BY q.confirmed_at DESC,q.question_id LIMIT ? OFFSET ?',
                (*params, page_size, (page - 1) * page_size)).fetchall()
            ids = [row['question_id'] for row in rows]
            points = {}
            if ids:
                placeholders = ','.join('?' for _ in ids)
                for row in connection.execute(f'''SELECT qp.question_id,p.point_id,p.name
                    FROM question_knowledge_points qp JOIN knowledge_points p USING(point_id)
                    WHERE qp.question_id IN ({placeholders}) ORDER BY p.sort_order,p.point_id''', ids):
                    points.setdefault(row['question_id'], []).append({'pointId': row['point_id'], 'name': row['name']})
            uploaders = connection.execute('''SELECT DISTINCT u.user_id,u.name FROM questions q
                JOIN users u ON u.user_id=q.uploaded_by WHERE q.category_id=? ORDER BY u.name,u.user_id''',
                (category_id,)).fetchall()
        return {'page': page, 'pageSize': page_size, 'total': total,
                'uploaders': [{'userId': row['user_id'], 'name': row['name']} for row in uploaders],
                'items': [{'questionId': row['question_id'], 'questionType': row['question_type'],
                           'stem': row['stem'], 'uploadedBy': row['uploaded_by'],
                           'uploaderName': row['uploader_name'], 'confirmedAt': row['confirmed_at'],
                           'knowledgePoints': points.get(row['question_id'], [])} for row in rows]}

    def get(self, question_id):
        with self.database.connection() as connection:
            row = connection.execute('''SELECT q.*,u.name AS uploader_name FROM questions q
                JOIN users u ON u.user_id=q.uploaded_by WHERE q.question_id=?''', (question_id,)).fetchone()
            if not row:
                raise UploadError('QUESTION_NOT_FOUND', '题目不存在', 404)
            result = self.detail_row(row)
            result['knowledgePoints'] = [{'pointId': point['point_id'], 'name': point['name']}
                for point in connection.execute('''SELECT p.point_id,p.name FROM question_knowledge_points qp
                    JOIN knowledge_points p USING(point_id) WHERE qp.question_id=?
                    ORDER BY p.sort_order,p.point_id''', (question_id,))]
        return result

    def create(self, data, user_id):
        category_id = data.category_id
        stem = data.stem.strip()
        if not 1 <= len(stem) <= 2000:
            raise UploadError('INVALID_STEM', '题干须为 1–2000 个字符', 422)
        options = [{'option_id': option.option_id.strip(), 'text': option.text.strip()}
                   for option in data.options]
        minimum = 2 if data.question_type == 'single_choice' else 3
        if not minimum <= len(options) <= 12:
            raise UploadError('INVALID_OPTIONS', f'该题型须填写 {minimum}–12 个选项', 422)
        option_ids = [option['option_id'] for option in options]
        if (any(not 1 <= len(option['option_id']) <= 128 or not 1 <= len(option['text']) <= 1000
                for option in options) or len(set(option_ids)) != len(option_ids)):
            raise UploadError('INVALID_OPTIONS', '选项 ID 须唯一，选项内容不能为空且不超过 1000 字', 422)
        answers = data.correct_option_ids
        if len(answers) != len(set(answers)) or not set(answers) <= set(option_ids):
            raise UploadError('INVALID_ANSWER', '正确答案只能引用本题不重复的选项 ID', 422)
        if (data.question_type == 'single_choice' and len(answers) != 1 or
            data.question_type == 'multiple_choice' and not 2 <= len(answers) < len(options)):
            raise UploadError('INVALID_ANSWER', '单选须有一个正确选项；多选须有至少两个正确和一个错误选项', 422)
        point_ids = data.knowledge_point_ids
        if not point_ids or len(point_ids) != len(set(point_ids)):
            raise UploadError('INVALID_POINTS', '请选择不重复的类别知识点', 422)
        explanation = data.explanation.strip() if data.explanation is not None else None
        if explanation is not None and len(explanation) > 5000:
            raise UploadError('INVALID_EXPLANATION', '解析不能超过 5000 字', 422)
        explanation = explanation or None
        if data.confirmed is not True:
            raise UploadError('CONFIRM_REQUIRED', '请预览并确认题目后再入库', 422)
        with self.database.transaction() as connection:
            self.category(connection, category_id)
            teacher = connection.execute("SELECT 1 FROM users WHERE user_id=? AND role='teacher' AND status='active'",
                                         (user_id,)).fetchone()
            if not teacher:
                raise UploadError('TEACHER_REQUIRED', '仅有效教师账号可确认题目', 403)
            placeholders = ','.join('?' for _ in point_ids)
            count = connection.execute(f'''SELECT count(*) FROM knowledge_points
                WHERE category_id=? AND point_id IN ({placeholders})''',
                (category_id, *point_ids)).fetchone()[0]
            if count != len(point_ids):
                raise UploadError('INVALID_POINTS', '所选知识点不存在或不属于当前类别，请重新选择', 422)
            section_id = getattr(data, 'section_id', None)
            if section_id:
                from ..teaching.quizzes import QuizService
                from ..teaching.models import QuizItemInput
                quizzes = QuizService(self.database)
                context = quizzes.context(connection, section_id, user_id)
                if context['course_id'] != data.course_id or context['category_id'] != category_id:
                    raise UploadError('QUIZ_CONTEXT_MISMATCH', '目标小节、课程或类别不一致', 409)
                if data.max_score is None or data.question_id is None:
                    raise UploadError('QUIZ_SCORE_REQUIRED', '请填写本次测验分值并重新提交', 422)
                quiz = connection.execute('SELECT quiz_id FROM quizzes WHERE section_id=?', (section_id,)).fetchone()
                if data.quiz_id and (not quiz or quiz['quiz_id'] != data.quiz_id):
                    raise UploadError('QUIZ_CONTEXT_MISMATCH', '目标测验已变化，请返回测验页重试', 409)
            elif any(getattr(data, key, None) is not None for key in ('course_id','quiz_id','max_score','question_id')):
                raise UploadError('SECTION_REQUIRED', '缺少目标小节', 422)
            question_id = str(data.question_id) if section_id else str(uuid4())
            existing = connection.execute('SELECT * FROM questions WHERE question_id=?', (question_id,)).fetchone()
            if existing:
                existing_points = {r[0] for r in connection.execute(
                    'SELECT point_id FROM question_knowledge_points WHERE question_id=?', (question_id,))}
                link = connection.execute("""SELECT i.max_score FROM quiz_items i JOIN quizzes q USING(quiz_id)
                    WHERE q.section_id=? AND i.question_id=?""", (section_id, question_id)).fetchone()
                same = (existing['uploaded_by'] == user_id and existing['category_id'] == category_id
                        and existing['question_type'] == data.question_type and existing['stem'] == stem
                        and json.loads(existing['options_json']) == options
                        and json.loads(existing['answer_json']) == {'correct_option_ids': answers}
                        and existing['explanation'] == explanation and existing_points == set(point_ids)
                        and link and link['max_score'] == data.max_score)
                if not same:
                    raise UploadError('QUESTION_REQUEST_CONFLICT', '本次请求已保存不同内容，请返回测验核对', 409)
                return self.get(question_id)
            connection.execute('''INSERT INTO questions (question_id,category_id,uploaded_by,question_type,
                stem,options_json,answer_json,explanation,grading_method,confirmed_by,confirmed_at)
                VALUES (?,?,?,?,?,?,?,?,?,?,?)''',
                (question_id, category_id, user_id, data.question_type, stem,
                 json.dumps(options, ensure_ascii=False, separators=(',', ':')),
                 json.dumps({'correct_option_ids': answers}, ensure_ascii=False, separators=(',', ':')),
                 explanation, None, user_id, utc_now()))
            connection.executemany('''INSERT INTO question_knowledge_points (question_id,point_id)
                VALUES (?,?)''', [(question_id, point_id) for point_id in point_ids])
            if section_id:
                quizzes.append(section_id, user_id, [QuizItemInput(questionId=question_id, maxScore=data.max_score)],
                               connection=connection)
        return self.get(question_id)
