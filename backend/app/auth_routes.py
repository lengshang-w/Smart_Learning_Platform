import json

from fastapi import APIRouter, Depends, HTTPException, Request, Response
from starlette.concurrency import run_in_threadpool

from .core.auth import COOKIE, session_user

router = APIRouter(prefix='/api/auth', tags=['auth'])


async def read_auth_json(request: Request, invalid_message: str):
    if request.headers.get('content-type', '').split(';')[0].strip().lower() != 'application/json':
        raise HTTPException(415, '请求格式无效')
    body = bytearray()
    async for chunk in request.stream():
        body.extend(chunk)
        if len(body) > 4096:
            raise HTTPException(400, invalid_message)
    try:
        return json.loads(body)
    except (ValueError, UnicodeDecodeError):
        raise HTTPException(400, invalid_message)


@router.post('/login')
async def login(request: Request, response: Response):
    data = await read_auth_json(request, '登录信息格式无效')
    service = request.app.state.auth_service
    user, token = await run_in_threadpool(service.login, data,
                                        request.client.host if request.client else 'local', request.cookies.get(COOKIE))
    response.set_cookie(COOKIE, token, max_age=service.session_seconds, httponly=True,
                        samesite='strict', secure=service.secure, path='/api')
    return {'user': user}


@router.get('/session')
def session(user=Depends(session_user)):
    return {'user': user}


@router.post('/change-password')
async def change_password(request: Request, response: Response):
    data = await read_auth_json(request, '改密信息格式无效')
    service = request.app.state.auth_service
    await run_in_threadpool(service.change_password, request.cookies.get(COOKIE), data)
    response.delete_cookie(COOKIE, path='/api', httponly=True, samesite='strict', secure=service.secure)
    return {'success': True}


@router.post('/logout')
def logout(request: Request, response: Response):
    service = request.app.state.auth_service
    service.logout(request.cookies.get(COOKIE))
    response.delete_cookie(COOKIE, path='/api', httponly=True, samesite='strict', secure=service.secure)
    return {'success': True}
