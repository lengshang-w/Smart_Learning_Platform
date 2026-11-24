"""Bound multipart request size before the framework spools unbounded data."""
import json
import os

from starlette.exceptions import HTTPException


class UploadLimitMiddleware:
    def __init__(self, app):
        self.app = app

    async def __call__(self, scope, receive, send):
        paths = {'/api/resources/uploads': ('UPLOAD_MAX_BYTES', 500 * 1024 * 1024),
                 '/api/resources/documents/uploads': ('DOCUMENT_UPLOAD_MAX_BYTES', 50 * 1024 * 1024)}
        if scope['type'] != 'http' or scope['path'].rstrip('/') not in paths or scope['method'] != 'POST':
            return await self.app(scope, receive, send)
        setting, default = paths[scope['path'].rstrip('/')]
        maximum = int(os.getenv(setting, str(default))) + 1024 * 1024
        headers = dict(scope['headers'])
        try:
            length = int(headers.get(b'content-length', b'0'))
        except ValueError:
            length = maximum + 1
        if length > maximum or length < 0:
            body = json.dumps({'code': 'FILE_TOO_LARGE', 'message': '上传请求超过大小上限'}, ensure_ascii=False).encode()
            await send({'type': 'http.response.start', 'status': 413, 'headers': [(b'content-type', b'application/json; charset=utf-8')]})
            await send({'type': 'http.response.body', 'body': body})
            return
        received = 0

        async def bounded_receive():
            nonlocal received
            message = await receive()
            received += len(message.get('body', b''))
            if received > maximum:
                raise HTTPException(413, '上传请求超过大小上限')
            return message

        return await self.app(scope, bounded_receive, send)
