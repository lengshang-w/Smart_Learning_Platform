import json
from pathlib import Path
import tempfile
from types import SimpleNamespace
import unittest

from fastapi import HTTPException
from fastapi.testclient import TestClient

from backend.app.admin_routes import AccountStatus, change_account_status
from backend.app.core.auth import AuthService, COOKIE, DEMO_ACCOUNTS
from backend.app.core.config import Settings
from backend.app.core.database import Database
from backend.app.main import create_app


class AccountStatusTests(unittest.TestCase):
    def test_admin_disable_and_reenable_preserves_account_and_invalidates_old_sessions(self):
        with tempfile.TemporaryDirectory() as directory:
            root = Path(directory)
            database = Database(Settings(root, root / 'platform.sqlite3'))
            database.initialize()
            auth = AuthService(database)
            auth.initialize()
            request = SimpleNamespace(app=SimpleNamespace(state=SimpleNamespace(auth_service=auth)))
            login = {'username': 'student', 'password': 'Student123!', 'role': 'student'}
            _, first_token = auth.login(login, 'first-client')
            _, second_token = auth.login(login, 'second-client')

            def change(actor, target='demo-student', status='disabled'):
                return change_account_status(target, AccountStatus(status=status), request, admin={'id': actor})['account']

            for actor, target, code in [('demo-teacher', 'demo-student', 403),
                                        ('demo-admin', 'demo-admin', 409), ('demo-admin', 'missing', 404)]:
                with self.subTest(actor=actor, target=target), self.assertRaises(HTTPException) as failure:
                    change(actor, target)
                self.assertEqual(failure.exception.status_code, code)

            self.assertEqual(change('demo-admin')['status'], 'disabled')
            with self.assertRaises(HTTPException):
                auth.login(login, 'first-client')
            self.assertEqual(change('demo-admin', status='active')['status'], 'active')
            for token in (first_token, second_token):
                with self.assertRaises(HTTPException):
                    auth.user(token)
            user, new_token = auth.login(login, 'first-client')
            self.assertEqual(user['id'], 'demo-student')
            self.assertEqual(auth.user(new_token), user)


class PasswordChangeTests(unittest.TestCase):
    def test_student_and_teacher_can_change_password_and_revoke_only_their_sessions(self):
        with tempfile.TemporaryDirectory() as directory:
            root = Path(directory)
            database = Database(Settings(root, root / 'platform.sqlite3'))
            database.initialize()
            auth = AuthService(database)
            auth.initialize()

            def login(role, password=None):
                return auth.login({'username': role, 'role': role, 'password': password or role.capitalize() + '123!'}, role)[1]

            admin_token = login('admin')
            for role in ('student', 'teacher'):
                with self.subTest(role=role):
                    token, other_token = login(role), login(role)
                    old, new = role.capitalize() + '123!', 'NewPass456!'
                    for rejected in ({'currentPassword': 'incorrect', 'newPassword': new},
                                     {'currentPassword': old, 'newPassword': 'short'},
                                     {'currentPassword': old, 'newPassword': old}):
                        with self.assertRaises(HTTPException) as failure:
                            auth.change_password(token, rejected)
                        self.assertEqual(failure.exception.status_code, 400)
                    self.assertEqual(auth.user(token)['role'], role)
                    auth.change_password(token, {'currentPassword': old, 'newPassword': new})
                    for revoked in (token, other_token):
                        with self.assertRaises(HTTPException) as failure:
                            auth.user(revoked)
                        self.assertEqual(failure.exception.status_code, 401)
                    with self.assertRaises(HTTPException):
                        login(role)
                    self.assertEqual(auth.user(login(role, new))['id'], 'demo-' + role)
            with self.assertRaises(HTTPException) as failure:
                auth.change_password(admin_token, {'currentPassword': 'Admin123!', 'newPassword': 'NewPass456!'})
            self.assertEqual(failure.exception.status_code, 403)
            self.assertEqual(auth.user(admin_token)['role'], 'admin')


class AuthTests(unittest.TestCase):
    def setUp(self):
        self.temp = tempfile.TemporaryDirectory()
        self.addCleanup(self.temp.cleanup)
        self.root = Path(self.temp.name)
        self.settings = Settings(self.root, self.root / 'platform.sqlite3')
        self.app = create_app(self.settings, start_worker=False)
        self.client = self.enterContext(TestClient(self.app))

    def login(self, role='student', **changes):
        return self.client.post('/api/auth/login', json={
            'username': role, 'password': role.capitalize() + '123!', 'role': role, **changes})

    def test_three_roles_cookie_session_logout_and_server_authorization(self):
        self.assertEqual(self.client.get('/api/auth/session').status_code, 401)
        for role in ('student', 'teacher', 'admin'):
            with self.subTest(role=role):
                response = self.login(role)
                self.assertEqual(response.status_code, 200, response.text)
                self.assertEqual(set(response.json()['user']), {'id', 'username', 'role', 'name'})
                cookie = response.headers['set-cookie'].lower()
                for attribute in ('httponly', 'samesite=strict', 'path=/api', 'max-age=28800'):
                    self.assertIn(attribute, cookie)
                self.assertNotIn('secure', cookie)
                self.assertEqual(self.client.get('/api/auth/session').json()['user']['role'], role)
                self.assertEqual(self.client.get('/api/resources/videos').status_code, 200 if role == 'teacher' else 403)
                old = self.client.cookies.get(COOKIE)
                self.assertEqual(self.client.post('/api/auth/logout').json(), {'success': True})
                self.assertEqual(self.client.get('/api/auth/session', headers={'Cookie': f'{COOKIE}={old}'}).status_code, 401)

    def test_bad_credentials_role_forgery_and_untrusted_user_headers(self):
        self.assertEqual(self.login(password='wrong').status_code, 401)
        self.assertEqual(self.login(role='admin', username='student', password='Student123!').status_code, 401)
        self.assertEqual(self.login(username='missing').status_code, 401)
        response = self.client.get('/api/resources/videos', headers={'Cookie': f'{COOKIE}=forged', 'X-User-Role': 'teacher'})
        self.assertEqual(response.status_code, 401)
        self.assertIn('message', self.client.get('/api/auth/session').json())

    def test_admin_creates_accounts_for_each_role(self):
        body = {'username': 'new-user', 'name': '新用户', 'role': 'student', 'password': 'Password123!'}
        self.assertEqual(self.client.post('/api/admin/accounts', json=body).status_code, 401)
        self.login('teacher')
        self.assertEqual(self.client.post('/api/admin/accounts', json=body).status_code, 403)
        self.assertEqual(self.client.get('/api/admin/accounts').status_code, 403)
        for role in ('student', 'teacher', 'admin'):
            self.login('admin')
            payload = {**body, 'username': 'new-' + role, 'role': role}
            response = self.client.post('/api/admin/accounts', json=payload)
            self.assertEqual(response.status_code, 201, response.text)
            self.assertNotIn('password', response.text)
            self.assertEqual(self.client.post('/api/admin/accounts', json=payload).status_code, 409)
            self.assertTrue(any(user['username'] == payload['username'] for user in self.client.get('/api/admin/accounts').json()['accounts']))
            response = self.login(role, username=payload['username'], password=payload['password'])
            self.assertEqual(response.status_code, 200, response.text)
            self.assertEqual(response.json()['user']['role'], role)
        self.login('admin')
        for changes in ({'role': 'invalid'}, {'password': 'short'}, {'username': ' '}, {'name': ''}):
            self.assertEqual(self.client.post('/api/admin/accounts', json={**body, **changes}).status_code, 400)

    def test_input_limits_and_invalid_json(self):
        for body in (None, [], {}, {'username': 'a', 'password': 1, 'role': 'student'},
                     {'username': 'a' * 81, 'password': 'x', 'role': 'student'},
                     {'username': 'a', 'password': 'x' * 129, 'role': 'student'}):
            with self.subTest(body=body):
                response = self.client.post('/api/auth/login', content=json.dumps(body), headers={'Content-Type': 'application/json'})
                self.assertEqual(response.status_code, 400)
        for body in ('{', 'x' * 4097):
            self.assertEqual(self.client.post('/api/auth/login', content=body, headers={'Content-Type': 'application/json'}).status_code, 400)
        self.assertEqual(self.client.post('/api/auth/login', content='test').status_code, 415)

    def test_origin_checks_cover_auth_and_resource_writes(self):
        for path in ('/api/auth/login', '/api/auth/logout', '/api/resources/uploads', '/api/resources/analysis-results/x/publish'):
            for headers in ({'Origin': 'https://evil.invalid'}, {'Origin': 'null'}, {'Sec-Fetch-Site': 'cross-site'}):
                self.assertEqual(self.client.post(path, json={}, headers=headers).status_code, 403)
        response = self.client.post('/api/auth/login', json=DEMO_ACCOUNTS[0], headers={'Origin': 'http://127.0.0.1:5188'})
        self.assertEqual(response.status_code, 200)

    def test_expiration_rotation_and_restart(self):
        clock = [1000]
        self.app.state.auth_service.now = lambda: clock[0]
        self.login()
        old = self.client.cookies.get(COOKIE)
        self.login()
        self.assertNotEqual(old, self.client.cookies.get(COOKIE))
        self.assertEqual(self.client.get('/api/auth/session', headers={'Cookie': f'{COOKIE}={old}'}).status_code, 401)
        clock[0] += 28801
        self.assertEqual(self.client.get('/api/auth/session').status_code, 401)
        self.login()
        old = self.client.cookies.get(COOKIE)
        with TestClient(create_app(self.settings, start_worker=False)) as restarted:
            self.assertEqual(restarted.get('/api/auth/session', headers={'Cookie': f'{COOKIE}={old}'}).status_code, 401)
            self.assertEqual(restarted.post('/api/auth/login', json=DEMO_ACCOUNTS[0]).status_code, 200)

    def test_rate_limit_expires_and_does_not_trust_forwarded_ip(self):
        clock = [1000]
        self.app.state.auth_service.now = lambda: clock[0]
        for _ in range(10):
            self.assertEqual(self.login(password='bad').status_code, 401)
        response = self.client.post('/api/auth/login', json=DEMO_ACCOUNTS[0], headers={'X-Forwarded-For': '1.2.3.4'})
        self.assertEqual(response.status_code, 429)
        clock[0] += 301
        self.assertEqual(self.login().status_code, 200)

    def test_account_hashes_persist_without_plaintext_and_are_not_reset(self):
        with self.app.state.database.transaction() as connection:
            rows = connection.execute('SELECT * FROM users').fetchall()
            self.assertEqual(len(rows), 3)
            for row in rows:
                self.assertEqual(len(row['password_hash']), 128)
                self.assertNotIn('123!', str(dict(row)))
            connection.execute("UPDATE users SET name='保留名称' WHERE username='student'")
        self.app.state.auth_service.initialize()
        self.assertEqual(self.login().json()['user']['name'], '保留名称')

    def test_secure_cookie_and_api_cache_headers(self):
        self.app.state.auth_service.secure = True
        self.assertIn('Secure', self.login().headers['set-cookie'])
        self.assertIn('Secure', self.client.post('/api/auth/logout').headers['set-cookie'])
        for path in ('/api/health', '/api/auth/session', '/api/nonexistent'):
            self.assertEqual(self.client.get(path).headers['cache-control'], 'no-store')


class LegacyAccountTests(unittest.TestCase):
    def test_import_and_repeated_initialization_preserve_old_passwords(self):
        with tempfile.TemporaryDirectory() as directory:
            root = Path(directory)
            path = root / 'web1028/.runtime/auth/users.json'
            path.parent.mkdir(parents=True)
            user = dict(id='existing', username='custom', role='teacher', name='旧账号', salt='a' * 32,
                        # Independent fixture from node:crypto.scryptSync('OldPassword!', 'a'.repeat(32), 64).
                        hash='01e357513bc87afa2b9fea1d7d94ebd7e2b88ee53ba48791105e34a79fa28e744f38fc3e2fef51e0bb96ab476cdff21434b26a3204fa2d34663b00973ddca1ea')
            path.write_text(json.dumps([user]), encoding='utf-8')
            database = Database(Settings(root, root / 'db.sqlite3'))
            database.initialize()
            auth = AuthService(database)
            auth.initialize()
            result, token = auth.login(dict(username='custom', password='OldPassword!', role='teacher'), 'local')
            self.assertEqual(result['id'], 'existing')
            self.assertEqual(auth.user(token), result)
            with database.connection() as connection:
                self.assertEqual(connection.execute('SELECT password_hash FROM users').fetchone()[0], user['hash'])
                self.assertEqual(connection.execute('SELECT count(*) FROM users').fetchone()[0], 1)
            self.assertTrue(path.is_file())

    def test_conflicting_legacy_files_fail_without_partial_import(self):
        with tempfile.TemporaryDirectory() as directory:
            root = Path(directory)
            for file, value in [('web1028/.runtime/auth/users.json', [{'id': 'one'}]), ('.runtime/auth/users.json', [{'id': 'two'}])]:
                path = root / file
                path.parent.mkdir(parents=True)
                path.write_text(json.dumps(value), encoding='utf-8')
            database = Database(Settings(root, root / 'db.sqlite3'))
            database.initialize()
            with self.assertRaisesRegex(ValueError, 'conflict'):
                AuthService(database).initialize()
            with database.connection() as connection:
                self.assertEqual(connection.execute('SELECT count(*) FROM users').fetchone()[0], 0)


class StaticServingTests(unittest.TestCase):
    def test_python_serves_only_build_and_never_turns_api_errors_into_html(self):
        with tempfile.TemporaryDirectory() as directory:
            root = Path(directory)
            dist = root / 'web1028/dist'
            dist.mkdir(parents=True)
            (dist / 'index.html').write_text('<html>Vue build</html>', encoding='utf-8')
            (dist / 'asset.js').write_text('const app = 1', encoding='utf-8')
            (root / '.env').write_text('SECRET=hidden', encoding='utf-8')
            with TestClient(create_app(Settings(root, root / 'db.sqlite3'), start_worker=False)) as client:
                self.assertIn('Vue build', client.get('/').text)
                self.assertIn('const app', client.get('/asset.js').text)
                self.assertEqual(client.head('/').content, b'')
                for path in ('/.env', '/.runtime/auth/users.json', '/backend/app/main.py', '/%2e%2e/.env', '/api/missing'):
                    response = client.get(path)
                    self.assertEqual(response.status_code, 404, path)
                    self.assertNotIn('SECRET', response.text)
                self.assertEqual(client.get('/api/missing').headers['content-type'], 'application/json')

    def test_missing_build_does_not_prevent_api_startup(self):
        with tempfile.TemporaryDirectory() as directory:
            root = Path(directory)
            with TestClient(create_app(Settings(root, root / 'db.sqlite3'), start_worker=False)) as client:
                self.assertEqual(client.get('/').status_code, 503)
                self.assertEqual(client.get('/api/health').status_code, 200)
