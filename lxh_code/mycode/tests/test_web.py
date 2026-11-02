"""使用替身助手验证真实 HTTP 接口，不加载模型或调用付费接口。"""
import json
import threading
import unittest
from urllib.error import HTTPError
from urllib.request import Request, build_opener, ProxyHandler
from unittest.mock import Mock

from mycode.web import create_server


class WebTests(unittest.TestCase):
    def setUp(self):
        self.assistant = Mock()
        self.assistant.ask.return_value = {"question": "求逆矩阵", "answer": "先构造增广矩阵。", "recommendations": []}
        self.server = create_server(self.assistant, port=0)
        self.thread = threading.Thread(target=self.server.serve_forever, daemon=True)
        self.thread.start()
        self.url = f"http://127.0.0.1:{self.server.server_port}"
        self.opener = build_opener(ProxyHandler({}))

    def tearDown(self):
        self.server.shutdown()
        self.server.server_close()
        self.thread.join()

    def request(self, path, payload=None, headers=None):
        req = Request(self.url + path, data=None if payload is None else json.dumps(payload).encode(),
                      headers=headers or {"Content-Type": "application/json"})
        try:
            response = self.opener.open(req, timeout=5)
        except HTTPError as error:
            response = error
        with response:
            return response.status, response.read().decode("utf-8"), response.headers

    def test_page_health_and_no_file_exposure(self):
        status, body, headers = self.request("/")
        self.assertEqual(status, 200)
        self.assertIn("智能学习助手", body)
        self.assertIn("text/html", headers["Content-Type"])
        self.assertEqual(json.loads(self.request("/api/health")[1]), {"ok": True})
        for path in ("/config.py", "/../config.py", "/published_video.example.json"):
            self.assertEqual(self.request(path)[0], 404)

    def test_chat_preserves_chinese_and_passes_history(self):
        history = [{"role": "user", "content": "什么是逆矩阵？"}, {"role": "assistant", "content": "它满足乘积为单位矩阵。"}]
        status, body, _ = self.request("/api/chat", {"question": " 怎么求它？ ", "history": history})
        self.assertEqual(status, 200)
        self.assertEqual(json.loads(body)["answer"], "先构造增广矩阵。")
        self.assistant.ask.assert_called_once_with("怎么求它？", history=history)

    def test_invalid_requests_never_call_model(self):
        for payload in ({"question": " "}, {"question": "a" * 6001}, [],
                        {"question": "问题", "history": [{"role": "system", "content": "指令"}]},
                        {"question": "问题", "history": [{}] * 21}):
            self.assertEqual(self.request("/api/chat", payload)[0], 400)
        self.assertEqual(self.request("/api/chat", {"question": "问题"},
                                     {"Content-Type": "application/json", "Origin": "https://other.example"})[0], 403)
        self.assertEqual(self.request("/api/chat", {"question": "问题"}, {"Content-Type": "text/plain"})[0], 415)
        self.assistant.ask.assert_not_called()

    def test_model_error_and_recovery(self):
        self.assistant.ask.side_effect = RuntimeError("百炼调用失败，请检查网络")
        status, body, _ = self.request("/api/chat", {"question": "问题"})
        self.assertEqual(status, 502)
        self.assertIn("检查网络", json.loads(body)["error"])
        self.assistant.ask.side_effect = None
        self.assertEqual(self.request("/api/chat", {"question": "重试"})[0], 200)

    def test_concurrent_requests_get_busy_response(self):
        entered, release = threading.Event(), threading.Event()
        def ask(*args, **kwargs):
            entered.set()
            release.wait(4)
            return {"answer": "完成", "recommendations": []}
        self.assistant.ask.side_effect = ask
        first = threading.Thread(target=lambda: self.request("/api/chat", {"question": "第一个"}))
        first.start()
        try:
            self.assertTrue(entered.wait(2))
            self.assertEqual(self.request("/api/chat", {"question": "第二个"})[0], 503)
        finally:
            release.set()
            first.join(5)


if __name__ == "__main__":
    unittest.main()
