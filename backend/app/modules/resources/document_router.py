"""PDF resource API, independent of future frontend presentation."""
from fastapi import APIRouter, Depends, Request, Query
from fastapi.responses import FileResponse
from starlette.concurrency import run_in_threadpool
from starlette.datastructures import UploadFile
from pydantic import BaseModel, ConfigDict, Field

from ...core.auth import require_roles
from .uploads import UploadError
from .category import can_manage_resource

router = APIRouter(tags=['documents'])
teacher = require_roles('teacher')
student = require_roles('student')


def service(request):
    return request.app.state.document_service


@router.get('/api/resources/documents/local-file')
def local_file(request: Request, token: str = Query(min_length=1, max_length=4096)):
    store = service(request).store
    if not hasattr(store, 'resolve_download'):
        raise UploadError('DOWNLOAD_EXPIRED', '下载链接无效或已过期，请重新获取', 403)
    path, filename = store.resolve_download(token)
    return FileResponse(path, filename=filename, media_type='application/pdf')


@router.get('/api/resources/documents/upload-config')
def config(request: Request, user=Depends(teacher)):
    return {'maxBytes':service(request).max_bytes,'acceptedTypes':['application/pdf'],'confirmationRequired':True}


@router.post('/api/resources/documents/knowledge-update', status_code=202)
def update_knowledge(request: Request, user=Depends(teacher)):
    return request.app.state.knowledge_update_service.start()


@router.get('/api/resources/documents/knowledge-update')
def knowledge_update_status(request: Request, user=Depends(teacher)):
    return request.app.state.knowledge_update_service.status()


@router.post('/api/resources/documents/uploads', status_code=201)
async def upload(request: Request, user=Depends(teacher)):
    async with request.form(max_files=1,max_fields=7) as form:
        if form.get('confirmed')!='true':
            raise UploadError('DOCUMENT_CONFIRM_REQUIRED', '请核对文档并明确确认入库', 422)
        file=form.get('file')
        if not isinstance(file,UploadFile):
            raise UploadError('FILE_REQUIRED', '请选择 PDF 文件', 422)
        for key in ('title','categoryId','sectionId','courseId','uploadId'):
            value=form.get(key)
            if value is not None and (not isinstance(value,str) or not 1<=len(value)<= (200 if key=='title' else 128)):
                raise UploadError('INVALID_INPUT', f'{key} 格式不正确', 422)
        category,section,course=form.get('categoryId'),form.get('sectionId'),form.get('courseId')
        if section is not None or course is not None:
            if not section or not course:
                raise UploadError('INVALID_SECTION_TARGET', '请同时提供课程和小节编号', 422)
            with request.app.state.database.connection() as c:
                target=service(request).teaching.section_upload_target(c,section)
            category=category or target['categoryId']
            service(request).teaching.check_upload_target(section,course,category,user['id'])
        if not category:
            raise UploadError('CATEGORY_REQUIRED', '请选择课程类别', 422)
        return await run_in_threadpool(service(request).upload,file.file,file.filename,form.get('title'),
                                      user['id'],category,section,form.get('uploadId'))


@router.get('/api/resources/documents/uploads/pending')
def pending(request: Request, categoryId: str | None = None, user=Depends(teacher)):
    with request.app.state.database.connection() as c:
        owners=dict(c.execute('SELECT category_id,owner_teacher_id FROM course_categories').fetchall())
    return {'items':[{'uploadId':d['upload_id'],'title':d['title'],'categoryId':d['category_id'],
                     'state':d['state'],'errorCode':d['error_code'],'createdAt':d['created_at']}
        for d in service(request).journals() if d['state'] not in ('registered','abandoned')
        and (categoryId is None or d['category_id']==categoryId)
        and can_manage_resource(user['id'],d['uploaded_by'],owners.get(d['category_id']))]}


@router.post('/api/resources/documents/uploads/{upload_id}/recover')
def recover(upload_id: str, request: Request, user=Depends(teacher)):
    return service(request).recover(upload_id,user_id=user['id'])


@router.post('/api/resources/documents/uploads/{upload_id}/abandon')
def abandon(upload_id: str, request: Request, user=Depends(teacher)):
    return service(request).abandon(upload_id,user_id=user['id'])


@router.get('/api/resources/documents')
def listing(request: Request, categoryId: str = Query(min_length=1,max_length=128),
            keyword: str = Query(default='',max_length=200), uploadedBy: str | None = None,
            documentId: str | None = None, page: int = Query(default=1,ge=1),
            pageSize: int = Query(default=20,ge=1,le=100), user=Depends(teacher)):
    with request.app.state.database.connection() as c:
        if not c.execute('SELECT 1 FROM course_categories WHERE category_id=?',(categoryId,)).fetchone():
            raise UploadError('CATEGORY_NOT_FOUND','课程类别不存在',404)
        query=' FROM documents d LEFT JOIN users u ON u.user_id=d.uploaded_by WHERE d.category_id=?'
        args=[categoryId]
        c.execute('BEGIN')
        uploaders=c.execute('SELECT DISTINCT d.uploaded_by AS userId,coalesce(u.name,d.uploaded_by) AS name'+query+
                            ' ORDER BY name,userId',args).fetchall()
        if keyword.strip():
            query+=' AND (instr(d.title,?)>0 OR instr(d.original_filename,?)>0)'
            args.extend([keyword.strip(),keyword.strip()])
        if uploadedBy:
            query+=' AND d.uploaded_by=?'; args.append(uploadedBy)
        if documentId:
            query+=' AND instr(d.document_id,?)>0'; args.append(documentId)
        total=c.execute('SELECT count(*)'+query,args).fetchone()[0]
        rows=c.execute('SELECT d.*,u.name AS uploader_name'+query+' ORDER BY d.created_at DESC,d.document_id LIMIT ? OFFSET ?',
                       (*args,pageSize,(page-1)*pageSize)).fetchall()
    return {'items':[{**service(request).summary(r),'uploaderName':r['uploader_name']} for r in rows],
            'page':page,'pageSize':pageSize,'total':total,'uploaders':[dict(r) for r in uploaders]}


@router.get('/api/resources/documents/{document_id}/download')
def teacher_download(document_id: str, request: Request, user=Depends(teacher)):
    return service(request).download(document_id,user)


@router.post('/api/resources/documents/{document_id}/retry-section-binding')
def retry(document_id: str, request: Request, user=Depends(teacher)):
    return {'documentId':document_id,'boundTarget':service(request).finish_binding(document_id,user['id'])}


@router.delete('/api/resources/documents/{document_id}/pending-section')
def cancel(document_id: str, request: Request, user=Depends(teacher)):
    return service(request).cancel_target(document_id,user['id'])


class Binding(BaseModel):
    model_config=ConfigDict(extra='forbid')
    documentIds: list[str] = Field(max_length=200)


@router.put('/api/teacher/sections/{section_id}/documents')
def bind(section_id: str, data: Binding, request: Request, user=Depends(teacher)):
    if any(not 1<=len(identifier)<=128 for identifier in data.documentIds):
        raise UploadError('INVALID_DOCUMENT_ID','文档编号格式不正确',422)
    return service(request).bind(section_id,data.documentIds,user['id'])


@router.get('/api/student/courses/{course_id}/sections/{section_id}/documents/{document_id}/download')
def student_download(course_id: str, section_id: str, document_id: str, request: Request, user=Depends(student)):
    return service(request).download(document_id,user,course_id,section_id)
