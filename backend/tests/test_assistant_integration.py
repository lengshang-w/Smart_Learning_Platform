import tempfile
import threading
import unittest
from pathlib import Path
from unittest.mock import Mock, patch
import httpx

from fastapi.testclient import TestClient
from backend.app.core.config import Settings
from backend.app.main import create_app
from backend.app.modules.assistant.service import AssistantError, AssistantService, load_assistant
from lxh_code.mycode.llm import ModelError


class AssistantIntegrationTests(unittest.TestCase):
    def test_default_factory_embeds_knowledge_without_a_vision_client(self):
        modules = {name: Mock() for name in ("config", "resources", "embedding", "knowledge_rag", "llm", "assistant")}
        settings = modules["config"].Settings.return_value
        with patch("backend.app.modules.assistant.service.import_module",
                   side_effect=lambda name: modules[name.rsplit(".", 1)[1]]):
            load_assistant()
        modules["llm"].ChatClient.assert_called_once_with(settings)
        modules["knowledge_rag"].prepare_knowledge.assert_called_once_with(
            modules["knowledge_rag"].load_knowledge.return_value,
            modules["embedding"].QwenEmbedder.return_value, settings)

    def test_original_model_error_keeps_actionable_stage_and_http_status(self):
        original = '子问题拆分阶段失败：百炼调用失败（HTTP 401），请检查密钥、地域和模型权限'
        service = AssistantService(Mock(side_effect=ModelError(original)))
        with self.assertLogs('backend.app.modules.assistant.service', level='ERROR'):
            with self.assertRaises(AssistantError) as error:
                service.ask('什么是逆矩阵？', [])
        self.assertEqual(error.exception.message, original)
        self.assertEqual(error.exception.status, 502)

    def test_missing_local_data_is_distinguished_from_network_failure(self):
        service = AssistantService(Mock(side_effect=FileNotFoundError('private/local/path')))
        with self.assertLogs('backend.app.modules.assistant.service', level='ERROR'):
            with self.assertRaises(AssistantError) as error:
                service.ask('什么是逆矩阵？', [])
        self.assertEqual(error.exception.status, 503)
        self.assertIn('文件缺失', error.exception.message)
        self.assertNotIn('private', error.exception.message)

    def test_lazy_factory_and_reuse(self):
        assistant = Mock()
        assistant.ask.return_value = {'question': '问题', 'answer': '回答', 'recommendations': []}
        factory = Mock(return_value=assistant)
        service = AssistantService(factory)
        factory.assert_not_called()
        service.ask('问题', [{'role': 'user', 'content': '前文'}])
        service.ask('追问', [])
        factory.assert_called_once()
        self.assertEqual(assistant.ask.call_count, 2)
        self.assertEqual(service.status()['status'], 'ready')

    def test_busy_and_initialization_failure_are_retryable(self):
        started, release = threading.Event(), threading.Event()
        def load():
            started.set(); release.wait(5)
            return Mock()
        service = AssistantService(load)
        thread = threading.Thread(target=lambda: service.ask('问题', []))
        thread.start(); self.addCleanup(thread.join)
        try:
            self.assertTrue(started.wait(2))
            with self.assertRaises(AssistantError) as error:
                service.ask('另一个问题', [])
            self.assertEqual(error.exception.status, 503)
        finally:
            release.set(); thread.join(5)
        failure = AssistantService(Mock(side_effect=ImportError('missing')))
        for _ in range(2):
            with self.assertLogs('backend.app.modules.assistant.service', level='ERROR'):
                with self.assertRaises(AssistantError):
                    failure.ask('问题', [])
            self.assertEqual(failure.status()['status'], 'idle')

    def test_authenticated_api_forwards_history_without_loading_on_startup(self):
        with tempfile.TemporaryDirectory() as directory:
            root = Path(directory)
            assistant = Mock()
            assistant.ask.return_value = {'question': '矩阵', 'answer': '回答', 'recommendations': [{'segment_id': 's1', 'title': '学习片段'}]}
            factory = Mock(return_value=assistant)
            app = create_app(Settings(root, root / 'db.sqlite3'), start_worker=False, assistant_factory=factory)
            with TestClient(app) as client:
                factory.assert_not_called()
                self.assertEqual(client.post('/api/assistant/ask', json={'question': '矩阵'}).status_code, 401)
                client.post('/api/auth/login', json={'username': 'teacher', 'password': 'Teacher123!', 'role': 'teacher'})
                self.assertEqual(client.get('/api/assistant/status').status_code, 403)
                client.post('/api/auth/login', json={'username': 'student', 'password': 'Student123!', 'role': 'student'})
                self.assertEqual(client.get('/api/assistant/status').json()['status'], 'idle')
                self.assertEqual(client.post('/api/assistant/ask', json={'question': ' '}).status_code, 422)
                self.assertEqual(client.post('/api/assistant/ask', json={'question': '矩阵', 'history': [{'role': 'system', 'content': 'bad'}]}).status_code, 422)
                history = [{'role': 'user', 'content': '前文'}]
                result = client.post('/api/assistant/ask', json={'question': '矩阵', 'history': history})
                self.assertEqual(result.status_code, 200)
                self.assertEqual(result.json()['recommendations'][0]['segment_id'], 's1')
                assistant.ask.assert_called_once_with('矩阵', history=history)

    def test_download_transport_failure_is_retryable_and_does_not_leak_details(self):
        assistant = Mock()
        assistant.ask.side_effect = [httpx.RemoteProtocolError('private/path/upstream-details'),
                                     {'question': '问题', 'answer': '恢复后的回答', 'recommendations': []}]
        service = AssistantService(lambda: assistant)
        with self.assertLogs('backend.app.modules.assistant.service', level='ERROR'):
            with self.assertRaises(AssistantError) as error:
                service.ask('问题', [])
        self.assertEqual(error.exception.status, 502)
        self.assertNotIn('private', error.exception.message)
        self.assertEqual(service.ask('问题', [])['answer'], '恢复后的回答')
