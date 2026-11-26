"""把演示数据包补齐到演示库：目标、采集覆盖、近 7 天学习记录、两条探究记录。

只在 DATABASE_PATH 指向的库里插入，幂等（固定 UUID + 存在即跳过）。
用法：backend\\.venv\\Scripts\\python.exe backend/tools/seed_demo_completion.py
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

TZ = timezone(timedelta(hours=8))
STUDENT = 'demo-student'
TARGET_MINUTES = 45
TARGET_START = '2026-11-18'          # 目标生效日：比今天早 7 个完整日
STUDY_DAYS = 7                        # 补 7 个完整日的学习记录
DAY_MINUTES = 30                      # 每天有效观看 30 分钟
NAMESPACE = uuid.UUID('6f9b1c3a-1111-4c2d-9a55-2f7d0f0d0d01')


def uid(*parts):
    return str(uuid.uuid5(NAMESPACE, ':'.join(str(part) for part in parts)))


def iso(moment):
    return moment.astimezone(timezone.utc).strftime('%Y-%m-%dT%H:%M:%S.') + \
        '%03dZ' % (moment.microsecond // 1000)


def day_start(day):
    return datetime(day.year, day.month, day.day, tzinfo=TZ)


def insert_once(c, table, key_columns, row):
    where = ' AND '.join(f'{name}=?' for name in key_columns)
    exists = c.execute(f'SELECT 1 FROM {table} WHERE {where}',
                       tuple(row[name] for name in key_columns)).fetchone()
    if exists:
        return False
    names = ','.join(row)
    slots = ','.join('?' for _ in row)
    c.execute(f'INSERT INTO {table} ({names}) VALUES ({slots})', tuple(row.values()))
    return True


def main():
    settings = Settings.from_environment()
    print('目标库:', settings.database_path)
    c = sqlite3.connect(settings.database_path, isolation_level=None)
    c.row_factory = sqlite3.Row
    c.execute('BEGIN IMMEDIATE')
    added = {'target': 0, 'coverage': 0, 'session': 0, 'event': 0, 'interval': 0, 'inquiry': 0}

    student = c.execute('SELECT 1 FROM users WHERE user_id=? AND role="student"', (STUDENT,)).fetchone()
    if not student:
        raise SystemExit(f'找不到学生 {STUDENT}')
    bindings = [dict(row) for row in c.execute('''SELECT m.course_id, sv.section_id, sv.video_id,
            v.duration_ms, v.title, s.chapter_id
        FROM course_memberships m
        JOIN sections s ON s.course_id=m.course_id
        JOIN section_videos sv ON sv.section_id=s.section_id AND sv.is_required=1
        JOIN videos v ON v.video_id=sv.video_id
        WHERE m.student_id=? AND m.status='active'
        ORDER BY s.sort_order''', (STUDENT,))]
    if not bindings:
        raise SystemExit('找不到可用的必修小节视频绑定')
    course_id = bindings[0]['course_id']

    # ---------- 1. 个人目标 ----------
    added['target'] += insert_once(c, 'student_learning_targets', ('target_id',), {
        'target_id': uid('target', STUDENT, TARGET_START),
        'student_id': STUDENT, 'effective_date': TARGET_START, 'minutes': TARGET_MINUTES,
        'created_at': TARGET_START + 'T09:00:00.000Z'})

    # ---------- 2. 采集覆盖（完整整天，供投入/规律性判断依据） ----------
    today = datetime.now(TZ).date()
    days = [today - timedelta(days=offset) for offset in range(STUDY_DAYS, -1, -1)]
    for day in days:
        start = day_start(day)
        end = start + timedelta(days=1) if day != today else start + timedelta(minutes=1)
        row = {'start_ms': int(start.timestamp() * 1000), 'end_ms': int(end.timestamp() * 1000)}
        exists = c.execute('SELECT 1 FROM learning_collection_intervals WHERE start_ms=? AND end_ms=?',
                           (row['start_ms'], row['end_ms'])).fetchone()
        if not exists:
            c.execute('INSERT INTO learning_collection_intervals (start_ms,end_ms) VALUES (?,?)',
                      (row['start_ms'], row['end_ms']))
            added['coverage'] += 1

    # ---------- 3. 近 7 天学习记录（每天把三门必修视频各看一遍） ----------
    for day in days[:-1]:                       # 不写今天，避免影响“今天时长”口径
        for index, binding in enumerate(bindings):
            start = day_start(day) + timedelta(hours=20, minutes=20 * index)
            finish = start + timedelta(milliseconds=binding['duration_ms'])
            session_id = uid('session', STUDENT, day.isoformat(), binding['video_id'])
            session = {
                'session_id': session_id, 'student_id': STUDENT, 'video_id': binding['video_id'],
                'source': 'course', 'course_id': course_id, 'section_id': binding['section_id'],
                'segment_id': None,
                'context_json': json.dumps({
                    'courseId': course_id, 'sectionId': binding['section_id'],
                    '_playback': {'title': binding['title'], 'durationMs': binding['duration_ms'],
                                  'chapterId': binding['chapter_id']}},
                    ensure_ascii=False, separators=(',', ':')),
                'points_json': '[]', 'understanding_revision': 1,
                'opened_at': iso(start),
                'request_key': 'demo-seed-' + day.isoformat() + '-' + binding['video_id'],
                'request_hash': hashlib.sha256(
                    f"demo-seed-{day.isoformat()}-{binding['video_id']}".encode()).hexdigest(),
                'last_sequence': 1,
            }
            if insert_once(c, 'learning_sessions', ('session_id',), session):
                added['session'] += 1
            event = {
                'event_id': uid('event', STUDENT, day.isoformat(), binding['video_id']),
                'session_id': session_id, 'sequence': 1, 'kind': 'heartbeat',
                'position_ms': binding['duration_ms'],
                'observed_at': iso(finish), 'received_at': iso(finish),
                'payload_json': '{}',
                'request_hash': hashlib.sha256(
                    f"{day.isoformat()}-{binding['video_id']}".encode()).hexdigest(),
            }
            if insert_once(c, 'learning_events', ('event_id',), event):
                added['event'] += 1
            interval = {
                'event_id': event['event_id'], 'ordinal': 0,
                'start_ms': int(start.timestamp() * 1000), 'end_ms': int(finish.timestamp() * 1000),
                'from_position_ms': 0, 'to_position_ms': binding['duration_ms'],
            }
            if insert_once(c, 'learning_intervals', ('event_id', 'ordinal'), interval):
                added['interval'] += 1

    # ---------- 4. 两条探究记录 ----------
    tasks = [
        ('inquiry-seed-1', '用初等变换求逆矩阵的效率比较', 2,
         {'question': 4, 'plan': 3, 'evidence': 3, 'reflection': 2}),
        ('inquiry-seed-2', '矩阵方程 Ax=b 的解法选择', 1,
         {'question': 3, 'plan': 3, 'evidence': 4, 'reflection': 3}),
    ]
    texts = {
        'question': ['研究问题：对 3 阶矩阵，用初等行变换求逆比用伴随矩阵快多少？',
                     '背景与范围：只考虑 3 阶与 4 阶可逆矩阵，题目来自第二章课后练习。',
                     '已有认识：教材给出两种方法，但没给运算量对比。',
                     '预期验证的结果：初等行变换的乘法次数应少于伴随矩阵法。'],
        'plan': ['解决步骤：各取 10 个随机可逆矩阵，分别用两种方法求逆。',
                 '使用的方法或工具：手算加一个 Python 脚本核对结果。',
                 '判断结果的标准：两种方法结果一致，且记录乘法次数。',
                 ''],
        'evidence': ['作品或过程记录标识：脚本与手算稿已保存为 process-0311。',
                     '观察到的结果：3 阶时初等行变换约少三分之一的乘法次数。',
                     '支持结论的依据：10 组数据里 9 组一致。',
                     ''],
        'reflection': ['得到的结论：阶数越高，初等行变换的优势越明显。',
                       '与预期的差异：4 阶时差距比预想的小。',
                       '', ''],
    }
    scores2 = {
        'question': ['研究问题：矩阵方程 Ax=b 什么时候该用逆矩阵，什么时候用消元？',
                     '背景与范围：限定 A 为 3 阶可逆矩阵，b 为列向量。',
                     '已有认识：两种方法都能求解，课堂上没比较过稳定性。',
                     ''],
        'plan': ['解决步骤：对同一组 A、b 分别用两种方法求解并比较残差。',
                 '使用的方法或工具：手算加 NumPy 复核。',
                 '比较或验证方法：看残差范数与运算步数。',
                 ''],
        'evidence': ['作品或过程记录标识：求解过程记录为 process-0312。',
                     '观察到的结果：两种方法结果一致，残差都在 1e-12 量级。',
                     '支持结论的依据：5 组随机数据全部一致。',
                     '证据的局限：只测了 3 阶，没有测病态矩阵。'],
        'reflection': ['得到的结论：单次求解用消元更省事，多次求解同一 A 时先求逆更划算。',
                       '与预期的差异：没有遇到数值不稳定的情况。',
                       '需要改进之处：应该加入条件数较大的矩阵。',
                       ''],
    }

    for task_id, title, days_ago, shape in tasks:
        payload = scores2 if task_id.endswith('2') else texts
        responses = {key: list(payload[key]) for key in ('question', 'plan', 'evidence', 'reflection')}
        normalized = {key: [''.join(value.split()) for value in group] for key, group in responses.items()}
        flat = [value for group in normalized.values() for value in group]
        scores = {key: sum(len(value) >= 10 and flat.count(value) == 1 for value in group)
                  for key, group in normalized.items()}
        digest = hashlib.sha256(json.dumps(normalized, ensure_ascii=False, sort_keys=True).encode()).hexdigest()
        submitted = day_start(today - timedelta(days=days_ago)) + timedelta(hours=21)
        added['inquiry'] += insert_once(c, 'student_inquiry_submissions',
                                        ('student_id', 'task_id', 'revision'), {
            'student_id': STUDENT, 'task_id': task_id, 'revision': 1, 'course_id': course_id,
            'title': title,
            'responses_json': json.dumps(responses, ensure_ascii=False, separators=(',', ':')),
            'scores_json': json.dumps(scores, ensure_ascii=False, separators=(',', ':')),
            'content_hash': digest, 'submitted_at': iso(submitted)})

    c.execute('COMMIT')
    print('新增：', added)


if __name__ == '__main__':
    main()
