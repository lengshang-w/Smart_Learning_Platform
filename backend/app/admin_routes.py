import secrets
import sqlite3
from typing import Literal
from uuid import uuid4

from fastapi import APIRouter, Depends, HTTPException, Request
from pydantic import BaseModel, StrictStr

from .core.auth import ROLES, password_hash, require_roles
from .core.database import utc_now

router = APIRouter(prefix='/api/admin', tags=['admin'], dependencies=[Depends(require_roles('admin'))])


class NewAccount(BaseModel):
    username: StrictStr
    name: StrictStr
    role: StrictStr
    password: StrictStr


class AccountStatus(BaseModel):
    status: Literal['active', 'disabled']


@router.get('/accounts')
def accounts(request: Request):
    with request.app.state.database.connection() as connection:
        rows = connection.execute('SELECT user_id AS id, username, name, role, status FROM users ORDER BY created_at DESC, user_id').fetchall()
    return {'accounts': [dict(row) for row in rows]}


@router.post('/accounts', status_code=201)
def create_account(body: NewAccount, request: Request):
    username, name = body.username.strip(), body.name.strip()
    if not 1 <= len(username) <= 80 or any(char.isspace() for char in username):
        raise HTTPException(400, '账号须为 1–80 个字符，且不能含空白字符')
    if not 1 <= len(name) <= 80:
        raise HTTPException(400, '姓名须为 1–80 个字符')
    if body.role not in ROLES:
        raise HTTPException(400, '请选择学生、教师或管理员身份')
    if not 8 <= len(body.password) <= 128 or not body.password.strip():
        raise HTTPException(400, '密码须为 8–128 个字符')
    salt = secrets.token_hex(16)
    hashed = password_hash(body.password, salt)
    user = {'id': 'user-' + uuid4().hex, 'username': username, 'name': name, 'role': body.role, 'status': 'active'}
    now = utc_now()
    try:
        with request.app.state.database.transaction() as connection:
            connection.execute('''INSERT INTO users
                (user_id, username, name, role, password_salt, password_hash, created_at_source, created_at, updated_at)
                VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?)''',
                (user['id'], username, name, body.role, salt, hashed, 'account_created', now, now))
    except sqlite3.IntegrityError:
        with request.app.state.database.connection() as connection:
            exists = connection.execute('SELECT 1 FROM users WHERE username=?', (username,)).fetchone()
        if exists:
            raise HTTPException(409, '账号已存在，请使用其他账号')
        raise
    return {'account': user}


@router.patch('/accounts/{account_id}/status')
def change_account_status(account_id: str, body: AccountStatus, request: Request, admin=Depends(require_roles('admin'))):
    account = request.app.state.auth_service.set_account_status(admin['id'], account_id, body.status)
    return {'account': account}


@router.get('/activity')
def activity(request: Request):
    with request.app.state.database.connection() as connection:
        tasks = connection.execute("""
            SELECT t.task_id AS id, v.title, t.status, t.created_at AS time, t.error_code AS error
            FROM video_analysis_tasks t JOIN videos v USING(video_id)
            ORDER BY t.created_at DESC, t.task_id DESC LIMIT 100
        """).fetchall()
        calls = connection.execute("""
            SELECT c.call_id AS id, c.task_id AS taskId, c.model, c.status,
                   c.started_at AS time, c.elapsed_ms AS elapsedMs, c.error_code AS error
            FROM model_calls c ORDER BY c.started_at DESC, c.call_id DESC LIMIT 100
        """).fetchall()
    return {'tasks': [dict(row) for row in tasks], 'calls': [dict(row) for row in calls]}
