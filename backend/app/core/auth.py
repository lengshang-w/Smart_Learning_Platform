"""Local authentication shared by every module; one Uvicorn worker required."""
import hashlib
import hmac
import json
import re
import secrets
import threading
import time

from fastapi import HTTPException, Request
from .database import utc_now

COOKIE = 'zhixue_session'
ROLES = ('student', 'teacher', 'admin')
DEMO_ACCOUNTS = (
    dict(id='demo-student', username='student', password='Student123!', role='student', name='演示学生'),
    dict(id='demo-teacher', username='teacher', password='Teacher123!', role='teacher', name='演示教师'),
    dict(id='demo-admin', username='admin', password='Admin123!', role='admin', name='演示管理员'),
)


def password_hash(password, salt):
    # Same parameters and UTF-8 salt encoding as Node's scryptSync(password, salt, 64).
    return hashlib.scrypt(password.encode('utf-8'), salt=salt.encode('utf-8'), n=16384, r=8, p=1, dklen=64).hex()


def public_user(user):
    return {key: user[key] for key in ('id', 'username', 'role', 'name')}


class AuthService:
    def __init__(self, database, *, now=time.monotonic, session_seconds=28800, secure=False):
        self.database = database
        self.now = now
        self.session_seconds = session_seconds
        self.secure = secure
        self.sessions = {}
        self.failures = {}
        self.lock = threading.RLock()

    def initialize(self):
        """Import legacy hashes once, or create local demo accounts on a fresh DB."""
        with self.database.transaction() as connection:
            if connection.execute('SELECT 1 FROM users LIMIT 1').fetchone():
                return
            root = self.database.settings.repository_root
            paths = (root / 'web1028/.runtime/auth/users.json', root / '.runtime/auth/users.json')
            sources = [json.loads(path.read_text(encoding='utf-8-sig')) for path in paths if path.is_file()]
            if len(sources) > 1 and sources[0] != sources[1]:
                raise ValueError('Legacy account files conflict; reconcile them before starting')
            if sources:
                users = sources[0]
            else:
                users = []
                for account in DEMO_ACCOUNTS:
                    salt = secrets.token_hex(16)
                    users.append({**public_user(account), 'salt': salt, 'hash': password_hash(account['password'], salt)})
            if not isinstance(users, list) or not users:
                raise ValueError('Invalid legacy account file')
            for user in users:
                if (not isinstance(user, dict) or
                    any(not isinstance(user.get(key), str) or not user[key] for key in ('id', 'username', 'role', 'name', 'salt', 'hash')) or
                    user['role'] not in ROLES or not re.fullmatch(r'[a-f0-9]{128}', user['hash'])):
                    raise ValueError('Invalid legacy account file')
                connection.execute('''INSERT INTO users (user_id,username,role,name,password_salt,password_hash,created_at_source,created_at,updated_at)
                    VALUES (?,?,?,?,?,?,?,?,?)''',
                    (*tuple(user[key] for key in ('id', 'username', 'role', 'name', 'salt', 'hash')),
                     'legacy_import' if sources else 'account_created', utc_now(), utc_now()))

    def prune(self):
        now = self.now()
        self.sessions = {key: value for key, value in self.sessions.items() if value[1] > now}
        self.failures = {key: value for key, value in self.failures.items() if value[1] > now}

    def login(self, body, address, old_token=None):
        if (not isinstance(body, dict) or not isinstance(body.get('username'), str) or
            not isinstance(body.get('password'), str) or body.get('role') not in ROLES or
            not 1 <= len(body['username']) <= 80 or not 1 <= len(body['password']) <= 128):
            raise HTTPException(400, '请填写账号、密码并选择身份')
        with self.lock:
            self.prune()
            count, until = self.failures.get(address, (0, self.now() + 300))
            if count >= 10:
                raise HTTPException(429, '尝试次数过多，请在 5 分钟后重试')
            with self.database.connection() as connection:
                user = connection.execute('SELECT *,user_id AS id,password_salt AS salt,password_hash AS hash FROM users WHERE username=?', (body['username'].strip(),)).fetchone()
            candidate = password_hash(body['password'], user['salt'] if user else 'unknown-account')
            matches = hmac.compare_digest(candidate, user['hash'] if user else '0' * 128)
            if not user or not matches or user['role'] != body['role'] or user['status'] != 'active':
                self.failures[address] = (count + 1, until)
                raise HTTPException(401, '账号、密码或所选身份不匹配')
            self.failures.pop(address, None)
            self.sessions.pop(old_token, None)
            token = secrets.token_hex(32)
            self.sessions[token] = (user['id'], self.now() + self.session_seconds)
            return public_user(user), token

    def user(self, token):
        with self.lock:
            self.prune()
            session = self.sessions.get(token)
            if not session:
                raise HTTPException(401, '登录已失效，请重新登录')
            with self.database.connection() as connection:
                user = connection.execute('SELECT *,user_id AS id FROM users WHERE user_id=?', (session[0],)).fetchone()
            if not user or user['status'] != 'active':
                self.sessions.pop(token, None)
                raise HTTPException(401, '登录已失效，请重新登录')
            return public_user(user)

    def logout(self, token):
        with self.lock:
            self.sessions.pop(token, None)

    def _revoke_account_sessions(self, account_id):
        self.sessions = {token: session for token, session in self.sessions.items() if session[0] != account_id}

    def change_password(self, token, body):
        if not isinstance(body, dict):
            raise HTTPException(400, '请填写当前密码和新密码')
        current, new = body.get('currentPassword'), body.get('newPassword')
        if not isinstance(current, str) or not 1 <= len(current) <= 128:
            raise HTTPException(400, '请填写当前密码')
        if not isinstance(new, str) or not 8 <= len(new) <= 128 or not new.strip():
            raise HTTPException(400, '新密码须为 8–128 个字符')

        with self.lock:
            user = self.user(token)
            if user['role'] not in ('student', 'teacher'):
                raise HTTPException(403, '当前账号无权使用此功能')
            account_id = user['id']
            failure_key = ('password-change', account_id)
            count, until = self.failures.get(failure_key, (0, self.now() + 300))
            if count >= 10:
                raise HTTPException(429, '尝试次数过多，请在 5 分钟后重试')
            with self.database.connection() as connection:
                record = connection.execute('SELECT password_salt, password_hash FROM users WHERE user_id=?', (account_id,)).fetchone()
            if not hmac.compare_digest(password_hash(current, record['password_salt']), record['password_hash']):
                self.failures[failure_key] = (count + 1, until)
                raise HTTPException(400, '当前密码不正确')
            if current == new:
                raise HTTPException(400, '新密码须与当前密码不同')

            salt = secrets.token_hex(16)
            hashed = password_hash(new, salt)
            with self.database.transaction() as connection:
                connection.execute('UPDATE users SET password_salt=?, password_hash=?, updated_at=? WHERE user_id=?',
                                   (salt, hashed, utc_now(), account_id))
            self.failures.pop(failure_key, None)
            self._revoke_account_sessions(account_id)

    def set_account_status(self, admin_id, account_id, status):
        with self.lock:
            with self.database.transaction() as connection:
                if not connection.execute("SELECT 1 FROM users WHERE user_id=? AND role='admin' AND status='active'", (admin_id,)).fetchone():
                    raise HTTPException(403, '当前账号无权管理账号状态')
                if account_id == admin_id and status == 'disabled':
                    raise HTTPException(409, '不能停用当前登录的管理员账号')
                account = connection.execute('SELECT user_id AS id, username, name, role, status FROM users WHERE user_id=?', (account_id,)).fetchone()
                if account is None:
                    raise HTTPException(404, '账号不存在')
                if account['status'] != status:
                    connection.execute('UPDATE users SET status=?, updated_at=? WHERE user_id=?', (status, utc_now(), account_id))
            if status == 'disabled':
                self._revoke_account_sessions(account_id)
            return {**public_user(account), 'status': status}


def session_user(request: Request):
    return request.app.state.auth_service.user(request.cookies.get(COOKIE))


def require_roles(*roles):
    def dependency(request: Request):
        user = session_user(request)
        if user['role'] not in roles:
            raise HTTPException(403, '当前账号无权访问')
        return user
    return dependency
