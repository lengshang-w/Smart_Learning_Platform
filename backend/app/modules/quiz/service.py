"""Quiz closure service.

C side: shared questions and their knowledge-point tags.
B side: one quiz per section, question order and max score; quiz follows course publishing.
A side: attempts and per-question results; the newest valid submission per student/quiz is authoritative.
"""
import hashlib
import json
import uuid

from ...core.database import utc_now
from ..teaching.errors import TeachingError

QUESTION_TYPES = ('single_choice', 'multiple_choice', 'true_false')


def _list(value):
    return value if isinstance(value, list) else []


def _normalize(answer):
    """Answers are lists of option identifiers; order and whitespace never matter."""
    items = [str(item).strip() for item in _list(answer) if str(item).strip()]
    return sorted(items)


class QuizService:
    def __init__(self, database):
        self.db = database

    # -- C: question bank -------------------------------------------------

    def create_question(self, data, user_id):
        question_id = str(uuid.uuid4())
        now = utc_now()
        question_type = data.question_type
        if question_type not in QUESTION_TYPES:
            raise TeachingError('QUESTION_TYPE_INVALID', '题目类型不受支持', 422)
        if not data.answer:
            raise TeachingError('QUESTION_ANSWER_EMPTY', '题目必须提供标准答案', 422)
        with self.db.transaction() as c:
            category = c.execute('SELECT * FROM course_categories WHERE category_id=?', (data.category_id,)).fetchone()
            if not category:
                raise TeachingError('CATEGORY_NOT_FOUND', '课程类别不存在', 404)
            points = []
            for point_id in data.point_ids:
                row = c.execute('SELECT point_id,name FROM knowledge_points WHERE point_id=? AND category_id=?',
                                (point_id, data.category_id)).fetchone()
                if not row:
                    raise TeachingError('QUESTION_POINT_INVALID', '题目知识点必须属于该类别', 422)
                points.append(row)
            c.execute('''INSERT INTO questions (question_id,category_id,uploaded_by,question_type,stem,options_json,
                answer_json,explanation,grading_method,confirmed_by,confirmed_at,created_at,updated_at)
                VALUES (?,?,?,?,?,?,?,?,?,?,?,?,?)''',
                      (question_id, data.category_id, user_id, question_type, data.stem,
                       json.dumps(data.options, ensure_ascii=False), json.dumps(_normalize(data.answer), ensure_ascii=False),
                       data.explanation, 'exact', user_id, now, now, now))
            for point in points:
                c.execute('INSERT INTO question_knowledge_points VALUES (?,?)', (question_id, point['point_id']))
            row = c.execute('SELECT * FROM questions WHERE question_id=?', (question_id,)).fetchone()
        return self._question_summary(row, points)

    def list_questions(self, category_id):
        with self.db.connection() as c:
            rows = [dict(r) for r in c.execute('SELECT * FROM questions WHERE category_id=? ORDER BY created_at,question_id', (category_id,))]
            tags = {}
            if rows:
                placeholders = ','.join('?' * len(rows))
                for tag in c.execute(f'''SELECT q.question_id,p.point_id,p.name FROM question_knowledge_points q
                    JOIN knowledge_points p USING(point_id) WHERE q.question_id IN ({placeholders})''',
                    [r['question_id'] for r in rows]):
                    tags.setdefault(tag['question_id'], []).append({'pointId': tag['point_id'], 'name': tag['name']})
        return [self._question_summary(row, tags.get(row['question_id'], [])) for row in rows]

    def get_question(self, question_id):
        with self.db.connection() as c:
            row = c.execute('SELECT * FROM questions WHERE question_id=?', (question_id,)).fetchone()
            if not row:
                raise TeachingError('QUESTION_NOT_FOUND', '题目不存在', 404)
            points = [{'pointId': t['point_id'], 'name': t['name']} for t in c.execute('''SELECT p.point_id,p.name FROM question_knowledge_points q
                JOIN knowledge_points p USING(point_id) WHERE q.question_id=?''', (question_id,))]
        return self._question_summary(row, points)

    @staticmethod
    def _question_summary(row, points):
        return {'questionId': row['question_id'], 'categoryId': row['category_id'], 'questionType': row['question_type'],
                'stem': row['stem'], 'options': json.loads(row['options_json']),
                'answer': json.loads(row['answer_json']), 'explanation': row['explanation'],
                'points': points}

    # -- B: quiz definition ----------------------------------------------

    def set_quiz(self, section_id, data, user_id):
        quiz_id = str(uuid.uuid4())
        now = utc_now()
        with self.db.transaction() as c:
            section = c.execute('''SELECT s.*, ch.course_id AS course_id, co.category_id AS category_id, co.status AS course_status
                FROM sections s JOIN chapters ch USING(chapter_id) JOIN courses co USING(course_id)
                WHERE s.section_id=?''', (section_id,)).fetchone()
            if not section:
                raise TeachingError('SECTION_NOT_FOUND', '小节不存在', 404)
            if section['course_status'] == 'published':
                raise TeachingError('COURSE_PUBLISHED', '请先下架课程，再编辑测验', 409)
            questions = []
            for item in data.items:
                question = c.execute('SELECT question_id,category_id FROM questions WHERE question_id=?', (item.question_id,)).fetchone()
                if not question:
                    raise TeachingError('QUESTION_NOT_FOUND', '题目不存在', 404)
                if question['category_id'] != section['category_id']:
                    raise TeachingError('QUESTION_CATEGORY_MISMATCH', '题目必须与课程同类别', 409)
                if any(q['question_id'] == item.question_id for q in questions):
                    raise TeachingError('QUIZ_DUPLICATE_QUESTION', '同一测验不能重复使用同一题目', 409)
                questions.append(dict(question))
            signature = json.dumps([(item.question_id, item.sort_order, item.max_score) for item in data.items], sort_keys=True)
            existing = c.execute('SELECT * FROM quizzes WHERE section_id=?', (section_id,)).fetchone()
            changed = False
            if existing:
                quiz_id = existing['quiz_id']
                previous = json.dumps([(r['question_id'], r['sort_order'], r['max_score']) for r in
                                       c.execute('SELECT question_id,sort_order,max_score FROM quiz_items WHERE quiz_id=? ORDER BY sort_order', (quiz_id,))], sort_keys=True)
                changed = previous != signature or existing['title'] != data.title
                revision = existing['revision'] + (1 if changed else 0)
                c.execute('UPDATE quizzes SET title=?,revision=?,retake_rule_json=?,updated_at=? WHERE quiz_id=?',
                          (data.title, revision, json.dumps(data.retake_rule, ensure_ascii=False), now, quiz_id))
                c.execute('DELETE FROM quiz_items WHERE quiz_id=?', (quiz_id,))
            else:
                changed = True
                c.execute('''INSERT INTO quizzes (quiz_id,section_id,title,revision,retake_rule_json,created_at,updated_at)
                    VALUES (?,?,?,?,?,?,?)''',
                          (quiz_id, section_id, data.title, 0, json.dumps(data.retake_rule, ensure_ascii=False), now, now))
            for item in data.items:
                c.execute('INSERT INTO quiz_items VALUES (?,?,?,?)', (quiz_id, item.question_id, item.sort_order, item.max_score))
            if changed and existing and section['revision'] > 0:
                c.execute('UPDATE sections SET revision=revision+1,updated_at=? WHERE section_id=?', (now, section_id))
            row = c.execute('SELECT * FROM quizzes WHERE quiz_id=?', (quiz_id,)).fetchone()
        return self._quiz_summary(row, [self.get_quiz_items(quiz_id)])

    def get_quiz(self, section_id):
        with self.db.connection() as c:
            quiz = c.execute('SELECT * FROM quizzes WHERE section_id=?', (section_id,)).fetchone()
        if not quiz:
            raise TeachingError('QUIZ_NOT_FOUND', '该小节暂无测验', 404)
        return self._quiz_summary(quiz, [self.get_quiz_items(quiz['quiz_id'])])

    def get_quiz_items(self, quiz_id):
        with self.db.connection() as c:
            rows = [dict(r) for r in c.execute('''SELECT qi.sort_order,qi.max_score,q.* FROM quiz_items qi
                JOIN questions q USING(question_id) WHERE qi.quiz_id=? ORDER BY qi.sort_order''', (quiz_id,))]
            tags = {}
            if rows:
                placeholders = ','.join('?' * len(rows))
                for tag in c.execute(f'''SELECT q.question_id,p.point_id,p.name FROM question_knowledge_points q
                    JOIN knowledge_points p USING(point_id) WHERE q.question_id IN ({placeholders})''',
                    [r['question_id'] for r in rows]):
                    tags.setdefault(tag['question_id'], []).append({'pointId': tag['point_id'], 'name': tag['name']})
        return [{'questionId': r['question_id'], 'questionType': r['question_type'], 'stem': r['stem'],
                 'options': json.loads(r['options_json']), 'answer': json.loads(r['answer_json']),
                 'explanation': r['explanation'], 'sortOrder': r['sort_order'], 'maxScore': r['max_score'],
                 'points': tags.get(r['question_id'], [])} for r in rows]

    def list_quizzes(self, course_id):
        with self.db.connection() as c:
            rows = [dict(r) for r in c.execute('''SELECT q.*,s.title AS section_title FROM quizzes q
                JOIN sections s USING(section_id) JOIN chapters ch USING(chapter_id)
                WHERE ch.course_id=? ORDER BY ch.sort_order,s.sort_order''', (course_id,))]
        return [{'quizId': r['quiz_id'], 'sectionId': r['section_id'], 'sectionTitle': r['section_title'],
                 'title': r['title'], 'revision': r['revision'], 'itemCount': self._item_count(r['quiz_id'])} for r in rows]

    def _item_count(self, quiz_id):
        with self.db.connection() as c:
            return c.execute('SELECT count(*) FROM quiz_items WHERE quiz_id=?', (quiz_id,)).fetchone()[0]

    @staticmethod
    def _quiz_summary(row, _=None):
        return {'quizId': row['quiz_id'], 'sectionId': row['section_id'], 'title': row['title'],
                'revision': row['revision'], 'retakeRule': json.loads(row['retake_rule_json'])}

    # -- A: attempts ------------------------------------------------------

    def start_attempt(self, student_id, quiz_id):
        now = utc_now()
        with self.db.transaction() as c:
            quiz = c.execute('''SELECT q.*,s.section_id,ch.course_id,co.status AS course_status
                FROM quizzes q JOIN sections s USING(section_id) JOIN chapters ch USING(chapter_id)
                JOIN courses co USING(course_id) WHERE q.quiz_id=?''', (quiz_id,)).fetchone()
            if not quiz:
                raise TeachingError('QUIZ_NOT_FOUND', '测验不存在', 404)
            if quiz['course_status'] != 'published':
                raise TeachingError('COURSE_NOT_PUBLISHED', '课程尚未发布，暂不能作答', 409)
            member = c.execute("SELECT 1 FROM course_memberships WHERE course_id=? AND student_id=? AND status='active'",
                               (quiz['course_id'], student_id)).fetchone()
            if not member:
                raise TeachingError('NOT_COURSE_MEMBER', '仅课程成员可作答', 403)
            items = self.get_quiz_items(quiz_id)
            if not items:
                raise TeachingError('QUIZ_EMPTY', '测验尚未配置题目', 409)
            snapshot = {'quizId': quiz_id, 'revision': quiz['revision'], 'courseId': quiz['course_id'],
                        'sectionId': quiz['section_id'], 'items': items}
            submission_order = (c.execute('SELECT MAX(submission_order) FROM quiz_attempts WHERE student_id=? AND quiz_id=?',
                                          (student_id, quiz_id)).fetchone()[0] or 0) + 1
            attempt_id = str(uuid.uuid4())
            c.execute('''INSERT INTO quiz_attempts (attempt_id,student_id,quiz_id,started_at,submitted_at,submission_order,
                status,validity,paper_snapshot_json,total_score,total_max_score,grading_rule_version,request_key,request_hash)
                VALUES (?,?,?,?,?,?,?,?,?,?,?,?,?,?)''',
                      (attempt_id, student_id, quiz_id, now, None, submission_order, 'in_progress', 'valid',
                       json.dumps(snapshot, ensure_ascii=False), None, None, 'exact-v1', None, None))
            row = c.execute('SELECT * FROM quiz_attempts WHERE attempt_id=?', (attempt_id,)).fetchone()
        return self._attempt_summary(row, snapshot)

    def submit_attempt(self, student_id, quiz_id, data):
        now = utc_now()
        with self.db.transaction() as c:
            attempt = c.execute('''SELECT * FROM quiz_attempts WHERE student_id=? AND quiz_id=? AND status='in_progress'
                ORDER BY submission_order DESC LIMIT 1''', (student_id, quiz_id)).fetchone()
            if not attempt:
                raise TeachingError('ATTEMPT_NOT_FOUND', '请先开始作答', 404)
            snapshot = json.loads(attempt['paper_snapshot_json'])
            submitted = {a.question_id: _normalize(a.answer) for a in data.answers}
            total_score = total_max = 0.0
            results = []
            for item in snapshot['items']:
                correct = _normalize(item['answer'])
                given = submitted.get(item['questionId'], [])
                earned = item['maxScore'] if given and given == correct else 0.0
                total_score += earned
                total_max += item['maxScore']
                c.execute('INSERT OR REPLACE INTO quiz_answers VALUES (?,?,?,?,?,?)',
                          (attempt['attempt_id'], item['questionId'], json.dumps(given, ensure_ascii=False),
                           earned, item['maxScore'], 'graded'))
                results.append({'questionId': item['questionId'], 'score': earned, 'maxScore': item['maxScore'],
                                'answer': given, 'correctAnswer': correct})
            request_hash = hashlib.sha256(json.dumps(submitted, sort_keys=True, ensure_ascii=False).encode('utf-8')).hexdigest()
            c.execute('''UPDATE quiz_attempts SET submitted_at=?,status='graded',total_score=?,total_max_score=?,
                request_key=?,request_hash=? WHERE attempt_id=?''',
                      (now, total_score, total_max, data.request_key, request_hash, attempt['attempt_id']))
            row = c.execute('SELECT * FROM quiz_attempts WHERE attempt_id=?', (attempt['attempt_id'],)).fetchone()
        return {**self._attempt_summary(row, snapshot), 'results': results}

    def latest_attempts(self, quiz_id, student_ids=None):
        with self.db.connection() as c:
            rows = [dict(r) for r in c.execute('''SELECT * FROM quiz_attempts WHERE quiz_id=? AND validity='valid'
                AND status='graded' ORDER BY submitted_at DESC, submission_order DESC''', (quiz_id,))]
        latest = {}
        for row in rows:
            if student_ids is not None and row['student_id'] not in student_ids:
                continue
            latest.setdefault(row['student_id'], row)
        return latest

    @staticmethod
    def _attempt_summary(row, snapshot):
        return {'attemptId': row['attempt_id'], 'studentId': row['student_id'], 'quizId': row['quiz_id'],
                'status': row['status'], 'submissionOrder': row['submission_order'],
                'submittedAt': row['submitted_at'], 'totalScore': row['total_score'], 'totalMaxScore': row['total_max_score'],
                'items': [{'questionId': i['questionId'], 'stem': i['stem'], 'options': i['options'],
                           'sortOrder': i['sortOrder'], 'maxScore': i['maxScore']} for i in snapshot['items']]}

    # -- aggregation helpers (used by course profile) --------------------

    def section_quiz_metrics(self, course_id, roster):
        """Per-section quiz average score rate and result coverage over the current roster."""
        roster = set(roster or [])
        with self.db.connection() as c:
            quizzes = [dict(r) for r in c.execute('''SELECT q.quiz_id,q.section_id,s.title AS section_title,ch.title AS chapter_title
                FROM quizzes q JOIN sections s USING(section_id) JOIN chapters ch USING(chapter_id)
                WHERE ch.course_id=?''', (course_id,))]
        result = {}
        for quiz in quizzes:
            latest = self.latest_attempts(quiz['quiz_id'], roster) if roster else {}
            rates = [row['total_score'] / row['total_max_score'] for row in latest.values()
                     if row['total_max_score'] and row['total_max_score'] > 0]
            result[quiz['section_id']] = {
                'quizId': quiz['quiz_id'], 'sectionTitle': quiz['section_title'], 'chapterTitle': quiz['chapter_title'],
                'scoreRate': sum(rates) / len(rates) if rates else None,
                'submittedCount': len(rates), 'rosterCount': len(roster),
                'hasScore': bool(rates),
            }
        return result

    def knowledge_weak_points(self, course_id, roster):
        """Average per-question score rate grouped by knowledge point (equal weight per question)."""
        roster = set(roster or [])
        with self.db.connection() as c:
            rows = [dict(r) for r in c.execute('''SELECT a.student_id,a.quiz_id,a.total_score,a.total_max_score,
                qi.max_score,ans.score,ans.question_id,p.point_id,p.name AS point_name
                FROM quiz_attempts a
                JOIN quiz_items qi ON qi.quiz_id=a.quiz_id
                JOIN quiz_answers ans ON ans.attempt_id=a.attempt_id AND ans.question_id=qi.question_id
                JOIN question_knowledge_points qkp ON qkp.question_id=qi.question_id
                JOIN knowledge_points p ON p.point_id=qkp.point_id
                JOIN quizzes q ON q.quiz_id=a.quiz_id
                JOIN sections s ON s.section_id=q.section_id
                JOIN chapters ch ON ch.chapter_id=s.chapter_id
                WHERE ch.course_id=? AND a.validity='valid' AND a.status='graded' ''', (course_id,))]
        # Keep the newest valid attempt per (student, quiz).
        newest = {}
        for row in rows:
            key = (row['student_id'], row['quiz_id'])
            newest[key] = row  # rows share one attempt per (student, quiz) already
        per_point = {}
        for row in newest.values():
            if row['student_id'] not in roster:
                continue
            if not row['max_score'] or row['max_score'] <= 0:
                continue
            per_point.setdefault(row['point_id'], {'name': row['point_name'], 'rates': []})
            per_point[row['point_id']]['rates'].append(row['score'] / row['max_score'])
        result = [{'pointId': point_id, 'name': data['name'],
                   'scoreRate': sum(data['rates']) / len(data['rates']), 'questionCount': len(data['rates'])}
                  for point_id, data in per_point.items()]
        result.sort(key=lambda item: item['scoreRate'])
        return result
