import os
import json

from fastapi import APIRouter, Depends, HTTPException, Request, Response
from starlette.concurrency import run_in_threadpool
from starlette.datastructures import UploadFile
from pydantic import BaseModel, ConfigDict, Field

from .category import can_manage_resource
from .uploads import UploadError
from ..teaching.errors import TeachingError
from ...core.auth import session_user

router = APIRouter(prefix='/api/resources', tags=['resources'])
playback_router = APIRouter(prefix='/api', tags=['playback'])


def video_category(row):
    return {'categoryId': row['category_id'], 'categoryName': row['category_name']}


def require_category(connection, category_id):
    if not connection.execute('SELECT 1 FROM course_categories WHERE category_id=?', (category_id,)).fetchone():
        raise UploadError('CATEGORY_NOT_FOUND', '请选择有效的课程类别', 404)


def resource_access(request, user, identifier, category_id, *, kind='video', manage=False):
    joins, key = {
        'video': ('', 'v.video_id'),
        'task': ('JOIN video_analysis_tasks t USING(video_id)', 't.task_id'),
        'result': ('JOIN video_understandings r USING(video_id)', 'r.result_id'),
    }[kind]
    with request.app.state.database.connection() as connection:
        row = connection.execute(f"""SELECT v.*,c.owner_teacher_id,
            EXISTS(SELECT 1 FROM video_understandings u WHERE u.video_id=v.video_id AND u.review_status='published') AS published
            FROM videos v {joins} LEFT JOIN course_categories c ON c.category_id=v.category_id
            WHERE {key}=?""", (identifier,)).fetchone()
    if not row or (category_id is not None and row['category_id'] != category_id):
        raise UploadError('RESOURCE_NOT_FOUND', '当前类别中未找到该资源', 404)
    if (manage or not row['published']) and not can_manage_resource(user['id'], row['uploaded_by'], row['owner_teacher_id']):
        raise UploadError('RESOURCE_FORBIDDEN', '仅视频上传者和类别负责人可处理此视频', 403)
    return row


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
    async with request.form(max_files=1, max_fields=4) as form:
        file = form.get('file')
        if not isinstance(file, UploadFile):
            raise UploadError('FILE_REQUIRED', '请选择视频文件')
        title = form.get('title', '')
        if not isinstance(title, str):
            raise UploadError('INVALID_TITLE', '视频名称格式不正确')
        category_id = form.get('categoryId')
        if not isinstance(category_id, str) or not 1 <= len(category_id) <= 128:
            raise UploadError('CATEGORY_REQUIRED', '请选择课程类别', 422)
        section_id, course_id = form.get('sectionId'), form.get('courseId')
        if section_id is not None or course_id is not None:
            if not all(isinstance(value, str) and 0 < len(value) <= 128 for value in (section_id, course_id)):
                raise UploadError('INVALID_SECTION_TARGET', '请从课程组织重新选择小节', 422)
            request.app.state.teaching_service.check_upload_target(section_id, course_id, category_id, user['id'])
        return await run_in_threadpool(service.upload, file.file, file.filename, title, user['id'], category_id, section_id)


@router.get('/uploads/pending')
def pending(request: Request, user=Depends(teacher_user), categoryId: str | None = None):
    service = request.app.state.upload_service
    with request.app.state.database.connection() as connection:
        if categoryId is not None:
            require_category(connection, categoryId)
        owners = dict(connection.execute('SELECT category_id,owner_teacher_id FROM course_categories').fetchall())
    return {'items': [
        {'uploadId': data['upload_id'], 'title': data['title'], 'state': data['state'],
         'createdAt': data['created_at'], 'errorCode': data['error_code'], 'categoryId': service.journal_category(data)}
        for data in service.journals()
        if data['state'] not in ('registered', 'abandoned')
        and (categoryId is None or categoryId == service.journal_category(data))
        and can_manage_resource(user['id'], data.get('uploaded_by'), owners.get(service.journal_category(data)))
    ]}


@router.post('/uploads/{upload_id}/recover')
def recover(upload_id: str, request: Request, user=Depends(teacher_user), categoryId: str | None = None):
    return request.app.state.upload_service.recover(upload_id, user_id=user['id'], category_id=categoryId)


@router.post('/uploads/{upload_id}/abandon')
def abandon(upload_id: str, request: Request, user=Depends(teacher_user), categoryId: str | None = None):
    return request.app.state.upload_service.abandon(upload_id, user_id=user['id'], category_id=categoryId)


@router.get('/videos')
def videos(request: Request, user=Depends(teacher_user), page: int = 1, pageSize: int = 20, categoryId: str | None = None):
    if page < 1 or not 1 <= pageSize <= 100:
        raise UploadError('INVALID_PAGE', '分页参数不合法')
    with request.app.state.database.connection() as connection:
        if categoryId is not None:
            require_category(connection, categoryId)
        query = """FROM videos v LEFT JOIN course_categories c ON c.category_id=v.category_id
            LEFT JOIN video_understandings u USING(video_id)
            WHERE (v.uploaded_by=? OR c.owner_teacher_id=? OR u.review_status='published')"""
        params = (user['id'], user['id'])
        if categoryId is not None:
            query += ' AND v.category_id=?'
            params += (categoryId,)
        total = connection.execute('SELECT count(*) ' + query, params).fetchone()[0]
        rows = connection.execute("""SELECT v.video_id,v.title,v.category_id,c.name AS category_name,c.owner_teacher_id,
            v.uploaded_by,v.duration_ms,v.size_bytes,v.created_at,u.review_status,
            EXISTS(SELECT 1 FROM video_analysis_tasks t WHERE t.video_id=v.video_id AND t.status IN ('queued','running')) AS active_task """
            + query + ' ORDER BY v.created_at DESC,v.video_id LIMIT ? OFFSET ?',
            (*params, pageSize, (page - 1) * pageSize)).fetchall()
    return {'page': page, 'pageSize': pageSize, 'total': total, 'items': [
        {'videoId': r['video_id'], 'title': r['title'], **video_category(r), 'durationMs': r['duration_ms'],
         'sizeBytes': r['size_bytes'], 'createdAt': r['created_at'], 'reviewStatus': r['review_status'],
         'canAnalyze': not r['review_status'] and not r['active_task'] and can_manage_resource(user['id'], r['uploaded_by'], r['owner_teacher_id'])} for r in rows]}


@router.get('/videos/{video_id}/playback')
def playback(video_id: str, request: Request, user=Depends(teacher_user), categoryId: str | None = None):
    row = resource_access(request, user, video_id, categoryId)
    try:
        signed = request.app.state.upload_service.store.sign(row['oss_bucket'], row['oss_object_key'])
    except Exception:
        raise UploadError('URL_UNAVAILABLE', '暂时无法获取签名地址，请检查 OSS 配置后重试', 503)
    return {'videoId': video_id, 'durationMs': row['duration_ms'], **signed}


class AnalysisRequest(BaseModel):
    model_config = ConfigDict(extra='forbid')
    request_key: str = Field(alias='requestKey', min_length=1, max_length=128)
    category_id: str = Field(alias='categoryId', min_length=1, max_length=128)
    selected_point_ids: list[str] | None = Field(default=None, alias='selectedPointIds', min_length=1, max_length=10000)
    knowledge_revision: int | None = Field(default=None, alias='knowledgeRevision', ge=0, strict=True)
    additional_requirements: str = Field(default='', alias='additionalRequirements', max_length=2000)


@router.get('/analysis-config')
def analysis_config(request: Request, user=Depends(teacher_user), categoryId: str | None = None):
    service = request.app.state.analysis_service
    if categoryId is not None:
        with request.app.state.database.connection() as connection:
            require_category(connection, categoryId)
    pools = service.pools(category_id=categoryId)
    return {'configured': service.client.configured(), 'pools': [
                {'poolId': row['pool_id'], 'source': row['source'], 'total': row['total'], 'name': row['name'], 'categoryId': row.get('category_id'), 'knowledgeRevision': row.get('knowledge_revision')} for row in pools],
            'model': os.getenv('QWEN_MODEL', 'qwen3.8-omni-flash'),
            'maxTokens': int(os.getenv('MODEL_MAX_TOKENS', '8192')),
            'timeoutMs': int(os.getenv('MODEL_TIMEOUT_SECONDS', '600')) * 1000}


@router.post('/videos/{video_id}/analysis-tasks', status_code=202)
def create_analysis(video_id: str, data: AnalysisRequest, request: Request, user=Depends(teacher_user)):
    resource_access(request, user, video_id, data.category_id, manage=True)
    return request.app.state.analysis_service.create(video_id, user['id'], data.request_key, 'category:' + data.category_id,
        selected_point_ids=data.selected_point_ids, knowledge_revision=data.knowledge_revision,
        additional_requirements=data.additional_requirements)


@router.get('/analysis-tasks')
def analysis_tasks(request: Request, user=Depends(teacher_user), page: int = 1, pageSize: int = 10, categoryId: str | None = None):
    if page < 1 or not 1 <= pageSize <= 100:
        raise UploadError('INVALID_PAGE', '分页参数不合法')
    with request.app.state.database.connection() as connection:
        if categoryId is not None:
            require_category(connection, categoryId)
        query = """FROM video_analysis_tasks t JOIN videos v USING(video_id)
            LEFT JOIN course_categories c ON c.category_id=v.category_id
            WHERE (v.uploaded_by=? OR c.owner_teacher_id=?)"""
        params = (user['id'], user['id'])
        if categoryId is not None:
            query += ' AND v.category_id=?'
            params += (categoryId,)
        total = connection.execute('SELECT count(*) ' + query, params).fetchone()[0]
        rows = connection.execute('SELECT t.task_id,v.title ' + query +
            ' ORDER BY t.created_at DESC,t.task_id LIMIT ? OFFSET ?', (*params, pageSize, (page - 1) * pageSize)).fetchall()
    return {'page': page, 'pageSize': pageSize, 'total': total,
            'items': [{**request.app.state.analysis_service.task(row['task_id']), 'title': row['title']} for row in rows]}


@router.get('/analysis-tasks/{task_id}')
def analysis_task(task_id: str, request: Request, user=Depends(teacher_user), categoryId: str | None = None):
    resource_access(request, user, task_id, categoryId, kind='task', manage=True)
    return request.app.state.analysis_service.task(task_id)


@router.post('/analysis-tasks/{task_id}/retry')
def retry_analysis(task_id: str, request: Request, user=Depends(teacher_user), categoryId: str | None = None):
    resource_access(request, user, task_id, categoryId, kind='task', manage=True)
    return request.app.state.analysis_service.retry(task_id)


@router.post('/analysis-tasks/{task_id}/reparse')
def reparse_analysis(task_id: str, request: Request, user=Depends(teacher_user), categoryId: str | None = None):
    resource_access(request, user, task_id, categoryId, kind='task', manage=True)
    return request.app.state.analysis_service.reparse(task_id)


@router.get('/analysis-results/{result_id}')
def analysis_result(result_id: str, request: Request, user=Depends(teacher_user), categoryId: str | None = None):
    video = resource_access(request, user, result_id, categoryId, kind='result')
    result = request.app.state.analysis_service.result(result_id)
    if video['pending_section_id'] and video['uploaded_by'] == user['id']:
        with request.app.state.database.connection() as c:
            result['pendingTarget'] = request.app.state.teaching_service.section_upload_target(c, video['pending_section_id'])
    content = result['content']
    rename = {'video_id': 'videoId', 'draft_segment_id': 'draftSegmentId', 'start_ms': 'startMs', 'end_ms': 'endMs',
              'duration_ms': 'durationMs', 'video_knowledge_points': 'videoKnowledgePoints', 'knowledge_points': 'knowledgePoints', 'teaching_roles': 'teachingRoles',
              'presentation_modes': 'presentationModes'}
    result['content'] = {'schemaVersion': content['schema_version'], 'videoId': content['video_id'],
                         'modelStatus': content['model_status'], 'warnings': content['warnings'],
                         'segments': [{rename.get(key, key): value for key, value in item.items()} for item in content['segments']]}
    if 'video_knowledge_points' in content:
        result['content']['videoKnowledgePoints'] = content['video_knowledge_points']
    return result


class DraftSegmentInput(BaseModel):
    model_config = ConfigDict(extra='forbid')
    draftSegmentId: str | None = None
    startMs: int = Field(ge=0, strict=True)
    endMs: int = Field(ge=0, strict=True)
    title: str = Field(min_length=1, max_length=200)
    summary: str = Field(min_length=1, max_length=2000)
    knowledgePoints: list[str]
    teachingRoles: list[str]
    presentationModes: list[str]


class DraftEditRequest(BaseModel):
    model_config = ConfigDict(extra='forbid')
    revision: int = Field(ge=1, strict=True)
    videoKnowledgePoints: list[str]
    segments: list[DraftSegmentInput] = Field(min_length=1, max_length=1000)
    acknowledgeLongGaps: bool = Field(default=False, strict=True)


@router.put('/analysis-results/{result_id}/draft')
def edit_analysis_result(result_id: str, data: DraftEditRequest, request: Request,
                         user=Depends(teacher_user), categoryId: str | None = None):
    resource_access(request, user, result_id, categoryId, kind='result', manage=True)
    return request.app.state.analysis_service.edit(
        result_id, user['id'], data.revision, data.videoKnowledgePoints,
        data.segments, data.acknowledgeLongGaps)


class PublishRequest(BaseModel):
    revision: int = Field(ge=1, strict=True)
    confirmed: bool = Field(default=False, strict=True)


@router.post('/analysis-results/{result_id}/publish')
def publish_result(result_id: str, data: PublishRequest, request: Request, user=Depends(teacher_user), categoryId: str | None = None):
    video = resource_access(request, user, result_id, categoryId, kind='result', manage=True)
    if data.confirmed is not True:
        raise UploadError('REVIEW_CONFIRM_REQUIRED', '请先核对视频和标注，并明确确认审核通过', 409)
    receipt = request.app.state.publication_service.publish(result_id, user['id'], data.revision)
    try:
        target = request.app.state.teaching_service.finish_pending_binding(receipt['videoId'])
    except TeachingError as error:
        return {**receipt, 'bindingError': error.message}
    if target and video['uploaded_by'] == user['id']:
        receipt['boundTarget'] = target
    return receipt


@router.post('/videos/{video_id}/retry-section-binding')
def retry_section_binding(video_id: str, request: Request, user=Depends(teacher_user), categoryId: str | None = None):
    video = resource_access(request, user, video_id, categoryId, manage=True)
    if video['uploaded_by'] != user['id']:
        raise UploadError('BINDING_FORBIDDEN', '仅发起上传的教师可重试小节绑定', 403)
    return {'boundTarget': request.app.state.teaching_service.finish_pending_binding(video_id)}


@router.get('/published-videos')
def published_videos(request: Request, user=Depends(teacher_user), page: int = 1, pageSize: int = 20,
                     keyword: str = '', categoryId: str | None = None, videoId: str = '',
                     knowledgePoint: str = '', uploadedBy: str = ''):
    if page < 1 or not 1 <= pageSize <= 100 or len(keyword) > 200 or any(
            len(value) > 128 for value in (videoId, knowledgePoint, uploadedBy)):
        raise UploadError('INVALID_QUERY', '分页或检索参数不合法')
    with request.app.state.database.connection() as connection:
        connection.execute('BEGIN')
        query = """FROM videos v JOIN video_understandings r USING(video_id)
            LEFT JOIN course_categories c ON c.category_id=v.category_id
            LEFT JOIN users u ON u.user_id=v.uploaded_by
            WHERE r.review_status='published'"""
        params = []
        if categoryId is not None:
            require_category(connection, categoryId)
            query += ' AND v.category_id=?'
            params.append(categoryId)
        uploaders = connection.execute(
            'SELECT DISTINCT v.uploaded_by,coalesce(u.name,v.uploaded_by) AS name ' + query +
            ' AND v.uploaded_by IS NOT NULL ORDER BY name,v.uploaded_by', params).fetchall()
        point_options = connection.execute(
            'WITH published AS (SELECT r.content_json ' + query + ''')
            SELECT DISTINCT kp.value AS name FROM published, json_each(content_json, '$.video_knowledge_points') kp
            ORDER BY name''', params).fetchall()
        if keyword.strip():
            query += ' AND v.title LIKE ?'
            params.append('%' + keyword.strip() + '%')
        if videoId.strip():
            query += ' AND instr(v.video_id,?)>0'
            params.append(videoId.strip())
        if uploadedBy:
            query += ' AND v.uploaded_by=?'
            params.append(uploadedBy)
        if knowledgePoint:
            query += """ AND EXISTS (
                SELECT 1 FROM json_each(r.content_json, '$.video_knowledge_points') kp WHERE kp.value=?
            )"""
            params.append(knowledgePoint)
        total = connection.execute('SELECT count(*) ' + query, params).fetchone()[0]
        rows = connection.execute("""SELECT v.video_id,v.title,v.duration_ms,v.course_id,v.category_id,
            c.name AS category_name,v.uploaded_by,coalesce(u.name,v.uploaded_by) AS uploader_name,
            r.result_id,r.published_at,r.review_status,r.content_json """ + query +
            ' ORDER BY r.published_at DESC,r.result_id LIMIT ? OFFSET ?',
            (*params, pageSize, (page - 1) * pageSize)).fetchall()
    items = []
    for row in rows:
        content = json.loads(row['content_json'])
        segment_points = dict.fromkeys(point for segment in content['segments'] for point in segment['knowledge_points'])
        items.append({
            'videoId': row['video_id'], 'title': row['title'], 'courseId': row['course_id'],
            **video_category(row), 'durationMs': row['duration_ms'],
            'resultId': row['result_id'], 'publishedAt': row['published_at'], 'reviewStatus': row['review_status'],
            'knowledgePoints': list(segment_points), 'videoKnowledgePoints': content.get('video_knowledge_points', []),
            'uploadedBy': row['uploaded_by'], 'uploaderName': row['uploader_name'],
        })
    return {'page': page, 'pageSize': pageSize, 'total': total, 'items': items,
            'knowledgePoints': [row['name'] for row in point_options],
            'uploaders': [{'userId': row['uploaded_by'], 'name': row['name']} for row in uploaders]}


@router.get('/publications/{result_id}')
def publication_content(result_id: str, request: Request, user=Depends(teacher_user), categoryId: str | None = None):
    # Formal export preserves snake_case and integer milliseconds for D.
    resource_access(request, user, result_id, categoryId, kind='result')
    return request.app.state.publication_service.read_published(result_id)
