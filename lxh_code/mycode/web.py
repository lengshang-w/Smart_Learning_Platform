"""本地网页接口。仅暴露聊天页面，不对外提供配置、模型或资源文件。"""
import json
import sys
import threading
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from pathlib import Path

PAGE = Path(__file__).with_name("index.html")
MAX_BODY = 256 * 1024


def validate_request(data):
    if not isinstance(data, dict):
        raise ValueError("请求必须为 JSON 对象")
    question = data.get("question")
    if not isinstance(question, str) or not question.strip() or len(question) > 6000:
        raise ValueError("请输入 1 至 6000 字的问题")
    history = data.get("history", [])
    if not isinstance(history, list) or len(history) > 20:
        raise ValueError("历史消息最多为 20 条")
    checked = []
    for item in history:
        if (not isinstance(item, dict) or item.get("role") not in ("user", "assistant")
                or not isinstance(item.get("content"), str)
                or not 1 <= len(item["content"]) <= 6000):
            raise ValueError("历史消息格式不正确")
        checked.append({"role": item["role"], "content": item["content"]})
    return question.strip(), checked


def create_server(assistant, port=8000):
    # 一个模型实例复用缓存；避免并发操作同一 Embedding/GPU 实例。
    inference_lock = threading.Lock()

    class Handler(BaseHTTPRequestHandler):
        def log_message(self, format, *args):
            # HTTP 访问日志省略；问答过程由 assistant 写入 RAG.log。
            pass

        def reply(self, status, body, content_type="application/json; charset=utf-8"):
            if isinstance(body, dict):
                body = json.dumps(body, ensure_ascii=False).encode("utf-8")
            self.send_response(status)
            self.send_header("Content-Type", content_type)
            self.send_header("Content-Length", str(len(body)))
            self.send_header("Cache-Control", "no-store")
            self.send_header("X-Content-Type-Options", "nosniff")
            self.send_header("Content-Security-Policy", "default-src 'self'; script-src 'self' 'unsafe-inline'; style-src 'self' 'unsafe-inline'; connect-src 'self'; frame-ancestors 'none'; base-uri 'none'")
            self.end_headers()
            try:
                self.wfile.write(body)
            except (BrokenPipeError, ConnectionResetError):
                pass

        def do_GET(self):
            if self.path in ("/", "/index.html"):
                self.reply(200, PAGE.read_bytes(), "text/html; charset=utf-8")
            elif self.path == "/api/health":
                self.reply(200, {"ok": True})
            else:
                self.reply(404, {"error": "未找到该页面"})

        def do_POST(self):
            if self.path != "/api/chat":
                self.reply(404, {"error": "接口不存在"})
                return
            # 仅接受当前本地页面的 JSON 请求，拒绝其他网站跨源调用。
            expected_origin = f"http://{self.headers.get('Host', '')}"
            origin = self.headers.get("Origin")
            if origin and origin != expected_origin:
                self.reply(403, {"error": "不允许跨来源请求"})
                return
            if self.headers.get("Content-Type", "").split(";")[0].strip() != "application/json":
                self.reply(415, {"error": "请使用 application/json"})
                return
            try:
                length = int(self.headers.get("Content-Length", "0"))
                if not 0 < length <= MAX_BODY:
                    self.reply(413, {"error": "请求为空或超过大小限制"})
                    return
                question, history = validate_request(json.loads(self.rfile.read(length)))
            except (ValueError, UnicodeDecodeError):
                self.reply(400, {"error": "问题或历史格式无效：问题限 6000 字，历史最多 20 条"})
                return
            if not inference_lock.acquire(blocking=False):
                self.reply(503, {"error": "助手正在回答另一个问题，请稍后重试"})
                return
            try:
                self.reply(200, assistant.ask(question, history=history))
            except (ValueError, RuntimeError) as exc:
                self.reply(502, {"error": str(exc)})
            except Exception:
                print("网页问答发生未预期错误，请检查模型与运行环境。", file=sys.stderr)
                self.reply(500, {"error": "回答失败，请检查后端运行环境后重试"})
            finally:
                inference_lock.release()

    server = ThreadingHTTPServer(("127.0.0.1", port), Handler)
    server.daemon_threads = True
    return server


def serve(assistant, port=8000):
    with create_server(assistant, port) as server:
        print(f"网页助手已就绪，请在浏览器打开 http://127.0.0.1:{server.server_port}", flush=True)
        print("按 Ctrl+C 停止服务。", flush=True)
        try:
            server.serve_forever()
        except KeyboardInterrupt:
            print("\n网页服务已停止。", flush=True)
