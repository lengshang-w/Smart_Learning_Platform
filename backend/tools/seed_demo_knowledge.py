"""补齐知识掌握的证据：为应学知识点补题、建演示综合练习、写两次已提交作答。

幂等：固定 UUID，存在即跳过。只写 DATABASE_PATH 指向的库。
"""
import hashlib
import json
import sqlite3
import sys
import uuid
from datetime import datetime, timedelta, timezone
from pathlib import Path

from dotenv import load_dotenv

REPO = Path(__file__).resolve().parents[2]
sys.path.insert(0, str(REPO))
load_dotenv(REPO / 'backend' / '.env', override=False)
from backend.app.core.config import Settings  # noqa: E402

STUDENT = 'demo-student'
TEACHER = 'demo-teacher'
TZ = timezone(timedelta(hours=8))
NAMESPACE = uuid.UUID('6f9b1c3a-1111-4c2d-9a55-2f7d0f0d0d02')
MAX_SCORE = 2.0

# 五个知识点：已有题不足 3 道的，用下面的题目补齐
POINTS = [
    ('95e275b4-befd-4203-8a5c-6145ee734797', '线性方程组的矩阵表示', [
        ('把线性方程组写成矩阵形式 Ax=b 时，未知数系数应放在？',
         ['系数矩阵 A', '右端向量 b', '增广矩阵的最后一列', '单位矩阵'],
         0),
    ]),
    ('23ba3875-0c96-439a-9645-123bf9d86e59', '高斯消元法', [
        ('用高斯消元法解线性方程组时，每一步允许的操作是？',
         ['把某一行的 k 倍加到另一行', '把两行相乘', '只交换未知数的位置', '把某一行整体平方'],
         0),
        ('对增广矩阵做初等行变换的目的是？',
         ['化成阶梯形后回代求解', '让所有元素变成 1', '把矩阵变成对称矩阵', '求出矩阵的秩的近似值'],
         0),
    ]),
    ('2bd3b0d6-b045-492f-b199-716cc56c6928', '初等行变换求逆矩阵', [
        ('用初等行变换求 A 的逆矩阵时，正确做法是？',
         ['对 (A|E) 做行变换，直到左边变成 E', '只对 A 做行变换', '先求 A 的转置再变换', '对 A 做列变换即可'],
         0),
        ('若对 (A|E) 做行变换后左侧出现全零行，说明？',
         ['A 不可逆', 'A 是单位矩阵', '计算一定出错', 'A 的行列式为 1'],
         0),
        ('求逆时对 (A|E) 只用列变换是否可行？',
         ['不可行，行变换才对应左乘', '可行，结果相同', '只对 E 做列变换即可', '必须先转置再变换'],
         0),
    ]),
    ('eb763cbf-e7d1-4eef-b2cd-0394a641cbb6', '矩阵方程的求解', [
        ('解矩阵方程 AX=B（A 可逆）应写成？',
         ['X=A⁻¹B', 'X=BA⁻¹', 'X=A B', 'X=B⁻¹A'],
         0),
        ('若 A 不可逆，矩阵方程 AX=B 一定无解吗？',
         ['不一定，可能有多个解也可能无解', '一定无解', '一定有唯一解', '一定有无穷多解'],
         0),
        ('矩阵方程 XA=B（A 可逆）的解是？',
         ['X=BA⁻¹', 'X=A⁻¹B', 'X=AB⁻¹', 'X=A⁻¹B⁻¹'],
         0),
    ]),
    ('84332403-858c-4742-b818-589f310fe59a', '初等矩阵及其作用', [
        ('用初等矩阵左乘矩阵 A 相当于？',
         ['对 A 做相应的初等行变换', '对 A 做相应的初等列变换', '求 A 的转置', '求 A 的伴随矩阵'],
         0),
        ('初等矩阵一定可逆，其逆矩阵是？',
         ['同类型的初等矩阵', '单位矩阵', '零矩阵', 'A 的转置'],
         0),
        ('用初等矩阵右乘矩阵 A 相当于？',
         ['对 A 做相应的初等列变换', '对 A 做相应的初等行变换', '求 A 的秩', '把 A 变成上三角矩阵'],
         0),
    ]),
]


def uid(*parts):
    return str(uuid.uuid5(NAMESPACE, ':'.join(str(part) for part in parts)))


def iso(moment):
    return moment.astimezone(timezone.utc).strftime('%Y-%m-%dT%H:%M:%S.') + '%03dZ' % (moment.microsecond // 1000)


def encode(value):
    return json.dumps(value, ensure_ascii=False, sort_keys=True, separators=(',', ':'))


def insert_question(c, category_id, point_id, stem, options, correct_index):
    question_id = uid('question', point_id, stem)
    existing = c.execute('SELECT 1 FROM questions WHERE question_id=?', (question_id,)).fetchone()
    option_rows = [{'option_id': chr(ord('A') + index), 'text': text} for index, text in enumerate(options)]
    if not existing:
        c.execute('''INSERT INTO questions (question_id, category_id, uploaded_by, question_type, stem,
                     options_json, answer_json, explanation, grading_method, confirmed_by, confirmed_at)
                     VALUES (?,?,?,?,?,?,?,?,?,?,?)''',
                  (question_id, category_id, TEACHER, 'single_choice', stem,
                   json.dumps(option_rows, ensure_ascii=False),
                   json.dumps({'correct_option_ids': [option_rows[correct_index]['option_id']]}),
                   f"演示题：考查「{point_id}」相关概念。", None, TEACHER,
                   '2026-11-20T02:00:00.000Z'))
    if not c.execute('SELECT 1 FROM question_knowledge_points WHERE question_id=? AND point_id=?',
                     (question_id, point_id)).fetchone():
        c.execute('INSERT INTO question_knowledge_points (question_id, point_id) VALUES (?,?)',
                  (question_id, point_id))
    return dict(questionId=question_id, stem=stem, options=option_rows,
                correct=[option_rows[correct_index]['option_id']])


def main():
    settings = Settings.from_environment()
    print('目标库:', settings.database_path)
    c = sqlite3.connect(settings.database_path, isolation_level=None)
    c.row_factory = sqlite3.Row
    c.execute('BEGIN IMMEDIATE')

    course = c.execute('''SELECT m.course_id, co.name AS courseTitle, co.category_id, s.chapter_id, s.section_id,
               s.title AS sectionTitle
        FROM course_memberships m
        JOIN courses co ON co.course_id=m.course_id
        JOIN sections s ON s.course_id=m.course_id
        JOIN section_videos sv ON sv.section_id=s.section_id AND sv.is_required=1
        WHERE m.student_id=? AND m.status='active' ORDER BY s.sort_order LIMIT 1''', (STUDENT,)).fetchone()
    if not course:
        raise SystemExit('找不到课程/小节绑定')

    # ---------- 1. 每点凑齐 3 道单点单选题 ----------
    per_point = {}
    for point_id, name, extra in POINTS:
        rows = [dict(r) for r in c.execute('''SELECT q.question_id, q.question_type, q.stem, q.options_json,
                q.answer_json, q.explanation FROM questions q
                JOIN question_knowledge_points kp USING(question_id)
                WHERE kp.point_id=? AND q.question_type='single_choice'
                AND (SELECT count(*) FROM question_knowledge_points x WHERE x.question_id=q.question_id)=1
                ORDER BY q.question_id''', (point_id,))]
        chosen = []
        for row in rows[:3]:
            chosen.append(dict(questionId=row['question_id'], stem=row['stem'],
                               options=json.loads(row['options_json']),
                               correct=json.loads(row['answer_json'])['correct_option_ids'],
                               explanation=row['explanation']))
        for stem, options, correct_index in extra:
            if len(chosen) >= 3:
                break
            chosen.append(insert_question(c, course['category_id'], point_id, stem, options, correct_index))
        per_point[(point_id, name)] = chosen[:3]
        print(f"  {name}: {len(chosen[:3])} 道")

    # ---------- 2. 演示综合练习 ----------
    quiz_id = uid('quiz', course['section_id'])
    quiz_title = f"{course['sectionTitle']} · 综合练习"
    if not c.execute('SELECT 1 FROM quizzes WHERE quiz_id=?', (quiz_id,)).fetchone():
        c.execute('''INSERT INTO quizzes (quiz_id, section_id, title, created_at, updated_at)
                     VALUES (?,?,?,?,?)''',
                  (quiz_id, course['section_id'], quiz_title,
                   '2026-11-20T02:00:00.000Z', '2026-11-20T02:00:00.000Z'))
    items, order = [], 1
    for (point_id, name), questions in per_point.items():
        for question in questions:
            items.append(dict(question, pointId=point_id, pointName=name, sortOrder=order))
            if not c.execute('SELECT 1 FROM quiz_items WHERE quiz_id=? AND question_id=?',
                             (quiz_id, question['questionId'])).fetchone():
                c.execute('INSERT INTO quiz_items (quiz_id, question_id, sort_order, max_score) VALUES (?,?,?,?)',
                          (quiz_id, question['questionId'], order, MAX_SCORE))
            order += 1

    # ---------- 3. 两次已提交作答 ----------
    # 同一题重复作答只更新分数、不增加证据，所以两次作答各自覆盖不同题：
    # 第一次答每点的第 1、2 题，第二次答第 2、3 题，每题至少出现在一次作答里，且每点来自 2 次评估。
    for attempt_index, wrong_count in ((1, 2), (2, 1)):
        attempt_id = uid('attempt', STUDENT, attempt_index)
        if c.execute('SELECT 1 FROM quiz_attempts WHERE attempt_id=?', (attempt_id,)).fetchone():
            continue
        slice_of = (0, 2) if attempt_index == 1 else (1, 3)
        items = []
        for (point_id, name), questions in per_point.items():
            for question in questions[slice_of[0]:slice_of[1]]:
                items.append(dict(question, pointId=point_id, pointName=name))
        total_max = MAX_SCORE * len(items)
        paper_items, answers, score = [], [], 0.0
        wrong_left = wrong_count
        for index, item in enumerate(items):
            options = item['options']
            correct = item['correct'][0]
            selected = correct
            if wrong_left and index % 4 == 1:
                selected = next(option['option_id'] for option in options if option['option_id'] != correct)
                wrong_left -= 1
            gained = MAX_SCORE if selected == correct else 0.0
            score += gained
            paper_items.append({'questionId': item['questionId'], 'questionType': 'single_choice',
                                'stem': item['stem'], 'options': options,
                                'knowledgePoints': [{'pointId': item['pointId'], 'name': item['pointName']}],
                                'correctOptionIds': item['correct'], 'explanation': item.get('explanation'),
                                'maxScore': MAX_SCORE, 'sortOrder': index + 1})
            answers.append({'question_id': item['questionId'],
                            'answer': {'selected_option_ids': [selected]}, 'score': gained})
        paper = {'quizId': quiz_id, 'courseId': course['course_id'], 'courseTitle': course['courseTitle'],
                 'chapterId': course['chapter_id'], 'sectionId': course['section_id'],
                 'sectionTitle': course['sectionTitle'], 'title': quiz_title,
                 'gradingRule': 'choice-v1: single exact; multiple exact/full, nonempty correct subset/half, otherwise zero',
                 'items': paper_items}
        submitted = datetime.now(TZ) - timedelta(days=3 - attempt_index, hours=1)
        c.execute('''INSERT INTO quiz_attempts (attempt_id, student_id, quiz_id, request_key, request_aliases_json,
                     started_at, submitted_at, submission_order, status, validity, paper_snapshot_json, answers_json,
                     total_score, total_max_score, revision, submit_hash)
                     VALUES (?,?,?,?,'[]',?,?,?,'submitted','valid',?,?,?,?,1,?)''',
                  (attempt_id, STUDENT, quiz_id, f'demo-seed-{attempt_index}',
                   iso(submitted - timedelta(minutes=25)), iso(submitted), attempt_index + 1,
                   encode(paper), encode(answers), score, total_max,
                   hashlib.sha256(encode(answers).encode()).hexdigest()))
        print(f"  作答 {attempt_index}: {score}/{total_max}")

    c.execute('COMMIT')
    c.close()


if __name__ == '__main__':
    main()
