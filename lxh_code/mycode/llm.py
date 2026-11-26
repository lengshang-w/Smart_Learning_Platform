"""通过百炼 OpenAI 兼容 HTTP 接口调用，不依赖 OpenAI SDK。"""
import base64
import mimetypes
from pathlib import Path
import json
import socket
import ssl
import time
from http.client import HTTPException
from urllib.error import HTTPError, URLError
from urllib.parse import urlsplit
from urllib.request import ProxyHandler, Request, build_opener


class ModelError(RuntimeError):
    pass


class ChatClient:
    def __init__(self, settings):
        if not settings.api_key.strip():
            raise ValueError("请在 mycode/config.py 中填写 API_KEY")
        address = urlsplit(settings.base_url)
        if address.scheme not in ('http', 'https') or not address.hostname:
            raise ModelError('百炼服务地址无效，请检查 DASHSCOPE_BASE_URL 或 config.py 中的 BASE_URL')
        self.settings = settings
        self.opener = build_opener(ProxyHandler() if settings.use_system_proxy else ProxyHandler({}))

    def _network_error(self, exc):
        reason = exc.reason if isinstance(exc, URLError) else exc
        if isinstance(reason, ssl.SSLCertVerificationError):
            detail = "TLS 证书验证失败，请检查当前 Python 环境的证书及代理配置"
        elif isinstance(reason, ssl.SSLError):
            detail = "TLS 连接被中断，请检查系统代理是否能访问该域名"
        elif isinstance(reason, socket.gaierror):
            detail = "域名解析失败，请检查 BASE_URL 拼写和 DNS"
        elif isinstance(reason, TimeoutError):
            detail = f"连接或读取超时（单次限制 {self.settings.timeout_seconds:g} 秒），请检查网络或调整 timeout_seconds"
        elif isinstance(reason, ConnectionRefusedError):
            detail = "连接被拒绝，请检查服务地址及系统代理是否正在运行"
        else:
            detail = "网络连接中断，请检查网络及系统代理"
        proxy_mode = "使用系统代理设置" if self.settings.use_system_proxy else "直接连接"
        # 不显示任意异常全文，其中可能包含代理凭证等敏感信息。
        return ModelError(f"无法连接百炼服务：{detail}（{type(reason).__name__}；"
                          f"主机 {urlsplit(self.settings.base_url).hostname}；{proxy_mode}）")

    def _complete(self, messages):
        payload = {
            "model": self.settings.chat_model, "messages": messages,
            "temperature": 0.2, "max_tokens": self.settings.max_output_tokens,
            "response_format": {"type": "json_object"}, "enable_thinking": False,
        }
        request = Request(self.settings.base_url.rstrip("/") + "/chat/completions",
                          data=json.dumps(payload, ensure_ascii=False).encode("utf-8"),
                          headers={"Authorization": f"Bearer {self.settings.api_key}",
                                   "Content-Type": "application/json"}, method="POST")
        for attempt in range(3):
            try:
                with self.opener.open(request, timeout=self.settings.timeout_seconds) as response:
                    body = json.load(response)
                choice = body["choices"][0]
                if choice.get("finish_reason") == "length":
                    raise ModelError("模型输出被截断，请增大 config.py 中的 max_output_tokens")
                content = choice["message"]["content"]
                if not isinstance(content, str) or not content.strip():
                    raise ModelError("模型未返回有效文本")
                return content
            except HTTPError as exc:
                if exc.code in (429, 500, 502, 503, 504) and attempt < 2:
                    time.sleep(attempt + 1)
                    continue
                # 不转储请求、响应全文或密钥。状态码足以指导基础排查。
                raise ModelError(f"百炼调用失败（HTTP {exc.code}），请检查 config.py 中的密钥、地域、服务地址和模型权限") from None
            except (URLError, TimeoutError, ssl.SSLError, ConnectionError, HTTPException) as exc:
                reason = exc.reason if isinstance(exc, URLError) else exc
                if isinstance(reason, ssl.SSLCertVerificationError):
                    raise self._network_error(exc) from None
                if attempt < 2:
                    time.sleep(attempt + 1)
                    continue
                raise self._network_error(exc) from None
            except (KeyError, IndexError, TypeError, json.JSONDecodeError):
                raise ModelError("百炼响应格式异常，没有可读取的回答") from None

    def ask_json(self, system, context, validate, images=None):
        content = json.dumps(context, ensure_ascii=False)
        if images:
            content = [{"type": "text", "text": content}]
            for path in images:
                path = Path(path)
                mime = mimetypes.guess_type(path.name)[0]
                if mime not in ("image/png", "image/jpeg", "image/webp", "image/gif", "image/bmp"):
                    raise ValueError("不支持的图片格式")
                encoded = base64.b64encode(path.read_bytes()).decode("ascii")
                content.append({"type": "image_url", "image_url": {
                    "url": f"data:{mime};base64,{encoded}"}})
        messages = [{"role": "system", "content": system},
                    {"role": "user", "content": content}]
        for attempt in range(2):
            content = self._complete(messages)
            try:
                text = content.strip()
                if text.startswith("```") and text.endswith("```"):
                    text = text.split("\n", 1)[1].rsplit("```", 1)[0].strip()
                result = json.loads(text)
                if not isinstance(result, dict):
                    raise ValueError("顶层必须是 JSON 对象")
                return validate(result)
            except (ValueError, KeyError, TypeError) as exc:
                if attempt:
                    raise ModelError(f"模型连续两次未返回合规结果：{exc}") from None
                messages.extend([
                    {"role": "assistant", "content": content},
                    {"role": "user", "content": f"请修复输出结构，重新返回完整 JSON。校验失败：{exc}"},
                ])
