import os
from urllib.parse import urlsplit

from fastapi import APIRouter, Depends, HTTPException, Request
import httpx
from starlette.concurrency import run_in_threadpool
from starlette.datastructures import UploadFile

from .uploads import UploadError

router = APIRouter(prefix='/api/resources', tags=['resources'])


def teacher_user(request: Request):
    """Resolve the actual Node session; never accept user IDs from form fields."""
    url = os.getenv('AUTH_SESSION_URL', 'http://127.0.0.1:5188/api/auth/session')
    expected_origin = os.getenv('FRONTEND_ORIGIN', f'{urlsplit(url).scheme}://{urlsplit(url).netloc}')
    if request.method != 'GET' and request.headers.get('origin') not in (None, expected_origin):
        raise HTTPException(403, '请求来源无效')
    cookie = request.cookies.get('zhixue_session')
    if not cookie:
        raise HTTPException(401, '请先登录教师账号')
    try:
        with httpx.Client(timeout=5, trust_env=False) as client:
            response = client.get(url, headers={'Cookie': f'zhixue_session={cookie}'})
    except httpx.HTTPError:
        raise HTTPException(503, '无法连接现有登录服务')
    if response.status_code != 200:
        raise HTTPException(401, '登录已失效')
    user = response.json().get('user', {})
    if user.get('role') != 'teacher' or not user.get('id'):
        raise HTTPException(403, '仅教师可操作视频上传')
    return user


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
