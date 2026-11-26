"""Import the packaged current published video, without rebuilding or republishing."""
import argparse
import hashlib
import json
from pathlib import Path
import sqlite3
from uuid import UUID

from dotenv import load_dotenv

from backend.app.core.auth import AuthService
from backend.app.core.config import REPOSITORY_ROOT, Settings
from backend.app.core.database import Database
from backend.app.modules.resources.category import assign_test_category_owner
from backend.tools.import_linear_algebra_demo import TABLES, import_demo

PACKAGE = REPOSITORY_ROOT / 'backend/data/published_video_20261125'
VIDEO_TABLES = {'videos', 'video_analysis_tasks', 'model_calls', 'video_understandings', 'video_points'}


def import_video(settings, package=PACKAGE):
    package = Path(package).resolve()
    manifest = json.loads((package / 'manifest.json').read_text(encoding='utf-8'))
    raw = (package / 'data.json').read_bytes()
    if manifest.get('format') != 'published-video-v1' or hashlib.sha256(raw).hexdigest() != manifest['data_sha256']:
        raise ValueError('数据包版本或 data.json 哈希不匹配')
    data = json.loads(raw)
    if set(data) != set(TABLES) or any(rows for table, rows in data.items() if table not in VIDEO_TABLES):
        raise ValueError('单视频数据包不能包含课程、账号、题目或学习记录')
    if any(len(data[table]) != 1 for table in ('videos', 'video_analysis_tasks', 'model_calls', 'video_understandings')):
        raise ValueError('数据包必须包含一个视频、当前任务、来源调用和正式理解')
    video, task, call, result = (data[table][0] for table in
                               ('videos', 'video_analysis_tasks', 'model_calls', 'video_understandings'))
    if (video['video_id'] != manifest['video_id'] or task['video_id'] != video['video_id']
            or result['video_id'] != video['video_id'] or result['review_status'] != 'published'
            or result['source_task_id'] != task['task_id'] or result['source_call_id'] != call['call_id']
            or call['task_id'] != task['task_id'] or task['status'] != 'succeeded' or call['status'] != 'succeeded'
            or task['previous_task_id'] is not None or video.get('course_id') or video.get('pending_section_id')
            or any(point['video_id'] != video['video_id'] for point in data['video_points'])):
        raise ValueError('单视频数据包的身份、状态或依赖不一致')
    filename = str(UUID(result['result_id'])) + '.json'
    expected_path = '.runtime/resources/published/' + filename
    if result['published_json_path'] != expected_path:
        raise ValueError('正式资源路径不符合约定')
    publication = (package / 'published' / filename).read_bytes()
    if hashlib.sha256(publication).hexdigest() != result['published_sha256']:
        raise ValueError('正式 JSON 哈希不匹配')
    payload = json.loads(publication)
    if payload['video_id'] != video['video_id'] or payload['result_id'] != result['result_id']:
        raise ValueError('正式 JSON 身份与数据库记录不一致')

    db = Database(settings)
    db.initialize()
    AuthService(db).initialize()
    assign_test_category_owner(db)
    with db.connection() as c:
        category = c.execute('SELECT name FROM course_categories WHERE category_id=?', (video['category_id'],)).fetchone()
        if not category or category['name'] != manifest['category_name']:
            raise ValueError('缺少相同 ID、名称的课程类别，请先同步类别数据')
        for user_id in manifest['required_teacher_ids']:
            if not c.execute("SELECT 1 FROM users WHERE user_id=? AND role='teacher' AND status='active'", (user_id,)).fetchone():
                raise ValueError(f'缺少有效的同 ID 教师账号：{user_id}；本包不迁移账号凭证')
        for point in manifest['required_points']:
            row = c.execute('SELECT name,category_id FROM knowledge_points WHERE point_id=?', (point['point_id'],)).fetchone()
            if not row or row['name'] != point['name'] or row['category_id'] != video['category_id']:
                raise ValueError(f"知识点缺失或身份冲突：{point['point_id']}；请先同步正式知识点")
    # Preserve the receiver's existing data before importing any video records.
    db.backup()
    inserted = import_demo(settings, package)
    return {'videoId': video['video_id'], 'title': video['title'], 'insertedRows': inserted,
            'segments': len(payload['segments']), 'databaseBackup': str(db.last_backup)}


def main(argv=None):
    parser = argparse.ArgumentParser(description='导入单个已正式发布视频及其原始发布 JSON；可重复运行，不重新调用模型或发布')
    parser.add_argument('--package', type=Path, default=PACKAGE, help='数据包目录，默认使用本次新增正式视频')
    args = parser.parse_args(argv)
    load_dotenv(REPOSITORY_ROOT / 'backend/.env', override=False)
    try:
        summary = import_video(Settings.from_environment(), args.package)
        print(json.dumps(summary, ensure_ascii=False, indent=2))
        return 0
    except (ValueError, KeyError, OSError, sqlite3.Error) as error:
        print(f'导入失败：{error}')
        return 1


if __name__ == '__main__':
    raise SystemExit(main())
