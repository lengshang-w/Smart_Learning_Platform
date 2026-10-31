import os
import json
from urllib.parse import urlsplit

from fastapi import APIRouter, Depends, HTTPException, Request, Response
import httpx
from starlette.concurrency import run_in_threadpool
from starlette.datastructures import UploadFile
from pydantic import BaseModel, Field

from .uploads import UploadError

router = APIRouter(prefix='/api/resources', tags=['resources'])
playback_router = APIRouter(prefix='/api', tags=['playback'])


def session_user(request: Request):
    """Resolve the actual Node session; never accept user IDs from form fields."""
    url = os.getenv('AUTH_SESSION_URL', 'http://127.0.0.1:5188/api/auth/session')
    expected_origin = os.getenv('FRONTEND_ORIGIN', f'{urlsplit(url).scheme}://{urlsplit(url).netloc}')
    if request.method != 'GET' and request.headers.get('origin') not in (None, expected_origin):
        raise HTTPException(403, '请求来源无效')
    cookie = request.cookies.get('zhixue_session')
    if not cookie:
        raise HTTPException(401, '请先登录')
    try:
        with httpx.Client(timeout=5, trust_env=False) as client:
            response = client.get(url, headers={'Cookie': f'zhixue_session={cookie}'})
    except httpx.HTTPError:
        raise HTTPException(503, '无法连接现有登录服务')
    if response.status_code != 200:
        raise HTTPException(401, '登录已失效')
    try:
        user = response.json()['user']
        if not isinstance(user, dict) or not user.get('id'):
            raise ValueError()
    except (ValueError, KeyError, TypeError):
        raise HTTPException(401, '登录会话无效')
    return user


def teacher_user(request: Request):
    user = session_user(request)
    if user.get('role') != 'teacher':
        raise HTTPException(403, '仅教师可操作视频上传')
    return user


def playback_user(user=Depends(session_user)):
    if user.get('role') not in ('student', 'teacher'):
        raise HTTPException(403, '仅学生或教师可读取正式播放信息')
    return user


@playback_router.get('/videos/{video_id}/playback')
def published_video_playback(video_id: str, request: Request, response: Response, user=Depends(playback_user)):
    response.headers['Cache-Control'] = 'no-store'
    return request.app.state.playback_service.get(video_id=video_id)


@playback_router.get('/segments/{segment_id}/playback')
def published_segment_playback(segment_id: str, request: Request, response: Response, user=Depends(playback_user)):
    response.headers['Cache-Control'] = 'no-store'
    return request.app.state.playback_service.get(segment_id=segment_id)


@router.get('/upload-config')
def upload_config(request: Request, user=Depends(teacher_user)):
    service = request.app.state.upload_service
    return {'maxBytes': service.max_bytes, 'maxDurationMs': 3600000,
            'ossConfigured': bool(os.getenv('OSS_ACCESS_KEY_ID') and os.getenv('OSS_ACCESS_KEY_SECRET'))}


@router.post('/uploads', status_code=201)
async def upload(request: Request, user=Depends(teacher_user)):
    service = request.app.state.upload_service
    async with request.form(max_files=1, max_fields=2) as form:
        file = form.get('file')
        if not isinstance(file, UploadFile):
            raise UploadError('FILE_REQUIRED', '请选择视频文件')
        title = form.get('title', '')
        if not isinstance(title, str):
            raise UploadError('INVALID_TITLE', '视频名称格式不正确')
        return await run_in_threadpool(service.upload, file.file, file.filename, title, user['id'])


@router.get('/uploads/pending')
def pending(request: Request, user=Depends(teacher_user)):
    return {'items': [
        {'uploadId': data['upload_id'], 'title': data['title'], 'state': data['state'],
         'createdAt': data['created_at'], 'errorCode': data['error_code']}
        for data in request.app.state.upload_service.journals()
        if data['state'] not in ('registered', 'abandoned')
    ]}


@router.post('/uploads/{upload_id}/recover')
def recover(upload_id: str, request: Request, user=Depends(teacher_user)):
    return request.app.state.upload_service.recover(upload_id)


@router.post('/uploads/{upload_id}/abandon')
def abandon(upload_id: str, request: Request, user=Depends(teacher_user)):
    return request.app.state.upload_service.abandon(upload_id)


@router.get('/videos')
def videos(request: Request, user=Depends(teacher_user), page: int = 1, pageSize: int = 20):
    if page < 1 or not 1 <= pageSize <= 100:
        raise UploadError('INVALID_PAGE', '分页参数不合法')
    with request.app.state.database.connection() as connection:
        total = connection.execute('SELECT count(*) FROM videos').fetchone()[0]
        rows = connection.execute('SELECT video_id,title,duration_ms,size_bytes,created_at FROM videos ORDER BY created_at DESC LIMIT ? OFFSET ?',
                                  (pageSize, (page - 1) * pageSize)).fetchall()
    return {'page': page, 'pageSize': pageSize, 'total': total, 'items': [
        {'videoId': r['video_id'], 'title': r['title'], 'durationMs': r['duration_ms'],
         'sizeBytes': r['size_bytes'], 'createdAt': r['created_at']} for r in rows]}


@router.get('/videos/{video_id}/playback')
def playback(video_id: str, request: Request, user=Depends(teacher_user)):
    with request.app.state.database.connection() as connection:
        row = connection.execute('SELECT * FROM videos WHERE video_id=?', (video_id,)).fetchone()
    if not row:
        raise UploadError('VIDEO_NOT_FOUND', '视频不存在', 404)
    try:
        signed = request.app.state.upload_service.store.sign(row['oss_bucket'], row['oss_object_key'])
    except Exception:
        raise UploadError('URL_UNAVAILABLE', '暂时无法获取签名地址，请检查 OSS 配置后重试', 503)
    return {'videoId': video_id, 'durationMs': row['duration_ms'], **signed}


class AnalysisRequest(BaseModel):
    request_key: str = Field(alias='requestKey', min_length=1, max_length=128)
    pool_id: str | None = Field(default=None, alias='poolId')
    confirm_reanalysis: bool = Field(default=False, alias='confirmReanalysis')


@router.get('/analysis-config')
def analysis_config(request: Request, user=Depends(teacher_user)):
    service = request.app.state.analysis_service
    return {'configured': service.client.configured(), 'pools': [
                {'poolId': row['pool_id'], 'source': row['source'], 'total': row['total']} for row in service.pools()],
            'model': os.getenv('QWEN_MODEL', 'qwen3.8-omni-flash'),
            'maxTokens': int(os.getenv('MODEL_MAX_TOKENS', '8192')),
            'timeoutMs': int(os.getenv('MODEL_TIMEOUT_SECONDS', '600')) * 1000}


@router.post('/videos/{video_id}/analysis-tasks', status_code=202)
def create_analysis(video_id: str, data: AnalysisRequest, request: Request, user=Depends(teacher_user)):
    return request.app.state.analysis_service.create(video_id, user['id'], data.request_key, data.pool_id, data.confirm_reanalysis)


@router.get('/analysis-tasks')
def analysis_tasks(request: Request, user=Depends(teacher_user), page: int = 1, pageSize: int = 10):
    if page < 1 or not 1 <= pageSize <= 100:
        raise UploadError('INVALID_PAGE', '分页参数不合法')
    with request.app.state.database.connection() as connection:
        total = connection.execute('SELECT count(*) FROM analysis_tasks').fetchone()[0]
        rows = connection.execute('''SELECT t.task_id,v.title FROM analysis_tasks t JOIN videos v USING(video_id)
            ORDER BY t.created_at DESC,t.task_id LIMIT ? OFFSET ?''', (pageSize, (page - 1) * pageSize)).fetchall()
    return {'page': page, 'pageSize': pageSize, 'total': total,
            'items': [{**request.app.state.analysis_service.task(row['task_id']), 'title': row['title']} for row in rows]}


@router.get('/analysis-tasks/{task_id}')
def analysis_task(task_id: str, request: Request, user=Depends(teacher_user)):
    return request.app.state.analysis_service.task(task_id)


@router.post('/analysis-tasks/{task_id}/retry')
def retry_analysis(task_id: str, request: Request, user=Depends(teacher_user)):
    return request.app.state.analysis_service.retry(task_id)


@router.post('/analysis-tasks/{task_id}/reparse')
def reparse_analysis(task_id: str, request: Request, user=Depends(teacher_user)):
    return request.app.state.analysis_service.reparse(task_id)


@router.get('/analysis-results/{result_id}')
def analysis_result(result_id: str, request: Request, user=Depends(teacher_user)):
    result = request.app.state.analysis_service.result(result_id)
    content = result['content']
    rename = {'video_id': 'videoId', 'draft_segment_id': 'draftSegmentId', 'start_ms': 'startMs', 'end_ms': 'endMs',
              'duration_ms': 'durationMs', 'knowledge_points': 'knowledgePoints', 'teaching_roles': 'teachingRoles',
              'presentation_modes': 'presentationModes'}
    result['content'] = {'schemaVersion': content['schema_version'], 'videoId': content['video_id'],
                         'modelStatus': content['model_status'], 'warnings': content['warnings'],
                         'segments': [{rename.get(key, key): value for key, value in item.items()} for item in content['segments']]}
    return result


class PublishRequest(BaseModel):
    revision: int = Field(ge=1, strict=True)
    confirmed: bool = Field(default=False, strict=True)


@router.post('/analysis-results/{result_id}/publish')
def publish_result(result_id: str, data: PublishRequest, request: Request, user=Depends(teacher_user)):
    if data.confirmed is not True:
        raise UploadError('REVIEW_CONFIRM_REQUIRED', '请先核对视频和标注，并明确确认审核通过', 409)
    return request.app.state.publication_service.publish(result_id, user['id'], data.revision)


@router.get('/published-videos')
def published_videos(request: Request, user=Depends(teacher_user), page: int = 1, pageSize: int = 20, keyword: str = ''):
    if page < 1 or not 1 <= pageSize <= 100 or len(keyword) > 200:
        raise UploadError('INVALID_QUERY', '分页或检索参数不合法')
    with request.app.state.database.connection() as connection:
        query = "FROM videos v JOIN video_results r USING(video_id) WHERE r.review_status='published' AND v.title LIKE ?"
        params = ('%' + keyword.strip() + '%',)
        total = connection.execute('SELECT count(*) ' + query, params).fetchone()[0]
        rows = connection.execute('SELECT v.video_id,v.title,v.duration_ms,v.course_id,r.result_id,r.published_at,r.review_status,r.content_json ' + query +
                                  ' ORDER BY r.published_at DESC,r.result_id LIMIT ? OFFSET ?', (*params, pageSize, (page - 1) * pageSize)).fetchall()
    return {'page': page, 'pageSize': pageSize, 'total': total, 'items': [
        {'videoId': row['video_id'], 'title': row['title'], 'courseId': row['course_id'], 'durationMs': row['duration_ms'],
         'resultId': row['result_id'], 'publishedAt': row['published_at'], 'reviewStatus': row['review_status'],
         'knowledgePoints': list(dict.fromkeys(point for segment in json.loads(row['content_json'])['segments']
                                             for point in segment['knowledge_points']))} for row in rows]}


@router.get('/publications/{result_id}')
def publication_content(result_id: str, request: Request, user=Depends(teacher_user)):
    # Formal export preserves snake_case and integer milliseconds for D.
    return request.app.state.publication_service.read_published(result_id)
