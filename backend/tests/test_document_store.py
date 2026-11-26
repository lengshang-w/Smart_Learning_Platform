import io
import os
from pathlib import Path
import tempfile
import unittest
from unittest.mock import patch
from urllib.parse import parse_qs, urlsplit

from fastapi.testclient import TestClient

from backend.app.core.config import REPOSITORY_ROOT, Settings
from backend.app.main import create_app
from backend.app.modules.resources.document_store import LOCAL_BUCKET
from test_documents import pdf_bytes, setup_course


class LocalDocumentTests(unittest.TestCase):
    def test_upload_persists_without_oss_and_signed_download_preserves_permissions(self):
        with tempfile.TemporaryDirectory(dir=REPOSITORY_ROOT / '.runtime') as directory, patch.dict(
                os.environ, {'DOCUMENT_STORAGE': 'local', 'OSS_ACCESS_KEY_ID': '', 'OSS_ACCESS_KEY_SECRET': ''}):
            root = Path(directory)
            app = create_app(Settings(root, root / 'test.sqlite3'), start_worker=False)
            with TestClient(app) as client:
                client.post('/api/auth/login', json={'username': 'teacher', 'password': 'Teacher123!', 'role': 'teacher'})
                response = client.post('/api/resources/documents/uploads',
                    data={'categoryId': 'linear-algebra-test', 'title': '本地讲义', 'confirmed': 'true'},
                    files={'file': ('讲义.pdf', pdf_bytes(), 'application/pdf')})
                self.assertEqual(response.status_code, 201, response.text)
                document = response.json()['documentId']
                with app.state.database.connection() as connection:
                    row = connection.execute('SELECT * FROM documents WHERE document_id=?', (document,)).fetchone()
                self.assertEqual(row['oss_bucket'], LOCAL_BUCKET)
                self.assertTrue(app.state.document_service.store.matches({**dict(row), 'upload_id': document}))
                cached = app.state.document_service.cache_pdf(document)
                self.assertEqual(cached.read_bytes(), pdf_bytes())
                download = client.get(f'/api/resources/documents/{document}/download').json()['downloadUrl']
                response = client.get(download)
                self.assertEqual(response.content, pdf_bytes())
                self.assertIn("filename*=utf-8''", response.headers['content-disposition'])
                self.assertEqual(response.headers['cache-control'], 'no-store')
                token = parse_qs(urlsplit(download).query)['token'][0]
                self.assertEqual(client.get('/api/resources/documents/local-file', params={'token': token + '0'}).status_code, 403)
                teaching, course, section = setup_course(app.state.database)
                teaching.set_roster(course, ['demo-student'], 'demo-teacher')
                app.state.document_service.bind(section, [document], 'demo-teacher')
                teaching.publish_course(course, 'demo-teacher')
                client.post('/api/auth/login', json={'username': 'student', 'password': 'Student123!', 'role': 'student'})
                endpoint = f'/api/student/courses/{course}/sections/{section}/documents/{document}/download'
                response = client.get(endpoint)
                self.assertEqual(response.status_code, 200, response.text)
                self.assertEqual(client.get(response.json()['downloadUrl']).content, pdf_bytes())
                teaching.unpublish_course(course, 'demo-teacher')
                self.assertEqual(client.get(endpoint).status_code, 403)


if __name__ == '__main__':
    unittest.main()
