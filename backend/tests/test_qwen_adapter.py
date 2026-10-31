import asyncio
from types import SimpleNamespace
import unittest
from unittest.mock import patch

from backend.app.modules.resources.qwen import QwenClient
from backend.app.modules.resources.analysis_schema import AnalysisFailure


class Stream:
    def __init__(self, delay=0):
        self.delay, self.closed = delay, False
        self.response = SimpleNamespace(headers={'x-request-id': 'local-request-id'})

    def __aiter__(self):
        return self.generate()

    async def generate(self):
        if self.delay:
            await asyncio.sleep(self.delay)
        choice = SimpleNamespace(delta=SimpleNamespace(content='{"status":"ok"}'), finish_reason='stop')
        yield SimpleNamespace(choices=[choice], usage=None, model_dump=lambda **kw: {'choices': []})
        usage = SimpleNamespace(model_dump=lambda **kw: {'total_tokens': 42})
        yield SimpleNamespace(choices=[], usage=usage, model_dump=lambda **kw: {'usage': {'total_tokens': 42}})

    async def close(self):
        self.closed = True


class QwenAdapterTests(unittest.TestCase):
    def client(self, stream):
        class Client:
            def __init__(self, **kwargs):
                self.options = kwargs
                self.chat = SimpleNamespace(completions=SimpleNamespace(create=self.create))
            async def create(self, **kwargs): return stream
            async def __aenter__(self): return self
            async def __aexit__(self, *args): pass
        return Client

    def test_stream_collects_usage_only_last_chunk_and_closes(self):
        stream = Stream()
        with patch.dict('os.environ', {'DASHSCOPE_API_KEY': 'local-test'}), patch(
            'backend.app.modules.resources.qwen.AsyncOpenAI', self.client(stream)):
            raw = QwenClient().analyze('https://example.invalid/signed', 'prompt',
                {'base_url': 'https://example.invalid/v1', 'timeout_ms': 1000, 'model': 'test', 'max_tokens': 8192})
        self.assertTrue(raw['complete'])
        self.assertEqual(raw['usage']['total_tokens'], 42)
        self.assertEqual(raw['provider_request_id'], 'local-request-id')
        self.assertTrue(stream.closed)

    def test_overall_deadline_closes_stream_and_does_not_retry(self):
        stream = Stream(delay=1)
        with patch.dict('os.environ', {'DASHSCOPE_API_KEY': 'local-test'}), patch(
            'backend.app.modules.resources.qwen.AsyncOpenAI', self.client(stream)), self.assertRaises(AnalysisFailure) as caught:
            QwenClient().analyze('https://example.invalid/signed', 'prompt',
                {'base_url': 'https://example.invalid/v1', 'timeout_ms': 10, 'model': 'test', 'max_tokens': 8192})
        self.assertEqual(caught.exception.code, 'MODEL_TIMEOUT')
        self.assertFalse(caught.exception.retryable)
        self.assertTrue(stream.closed)
