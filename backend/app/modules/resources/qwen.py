"""Streaming Qwen adapter with an overall deadline and no SDK retries."""
import asyncio
import os

from openai import AsyncOpenAI, APIConnectionError, APIStatusError, APITimeoutError

from .analysis_schema import AnalysisFailure


class QwenClient:
    def configured(self):
        return bool(os.getenv('DASHSCOPE_API_KEY') and os.getenv('DASHSCOPE_BASE_URL'))

    def analyze(self, url, prompt, snapshot):
        # Preserve immutable snapshots from the first validation attempt.
        timeout_seconds = snapshot.get('timeout_ms', snapshot.get('timeout_seconds', 600) * 1000) / 1000
        raw = {'answer_text': '', 'chunks': [], 'usage': None, 'finish_reason': None,
               'provider_request_id': None, 'complete': False}

        async def collect():
            async with AsyncOpenAI(api_key=os.environ['DASHSCOPE_API_KEY'],
                                   base_url=snapshot['base_url'], timeout=timeout_seconds,
                                   max_retries=0) as client:
                stream = await client.chat.completions.create(
                    model=snapshot['model'],
                    messages=[{'role': 'user', 'content': [
                        {'type': 'video_url', 'video_url': {'url': url}},
                        {'type': 'text', 'text': prompt},
                    ]}], modalities=['text'], reasoning_effort='none',
                    max_tokens=snapshot['max_tokens'], stream=True,
                    stream_options={'include_usage': True},
                )
                try:
                    headers = stream.response.headers
                    raw['provider_request_id'] = headers.get('x-request-id') or headers.get('x-dashscope-request-id')
                    async for chunk in stream:
                        raw['chunks'].append(chunk.model_dump(mode='json'))
                        if chunk.usage:
                            raw['usage'] = chunk.usage.model_dump(mode='json')
                        if chunk.choices:
                            choice = chunk.choices[0]
                            raw['answer_text'] += choice.delta.content or ''
                            if choice.finish_reason:
                                raw['finish_reason'] = choice.finish_reason
                finally:
                    await stream.close()

        async def bounded():
            return await asyncio.wait_for(collect(), timeout=timeout_seconds)

        try:
            asyncio.run(bounded())
        except (asyncio.TimeoutError, APITimeoutError):
            raise AnalysisFailure('MODEL_TIMEOUT', '模型请求超时，结果不明；不自动重试，可能已经产生费用', raw=raw, interrupted=True)
        except APIStatusError as error:
            message = ('模型鉴权或访问失败，请检查 API Key 与对应工作空间端点' if error.status_code in (401, 403)
                       else '模型服务返回请求错误，原始正文不作为成功结果')
            raise AnalysisFailure(f'MODEL_HTTP_{error.status_code}', message,
                                  retryable=error.status_code in (429, 503), raw=raw)
        except APIConnectionError:
            raise AnalysisFailure('MODEL_CONNECTION_ERROR', '模型连接中断，结果不明；不自动重试', raw=raw, interrupted=True)
        except Exception:
            raise AnalysisFailure('MODEL_STREAM_ERROR', '模型响应读取失败，保留已收到的内容供核查', raw=raw, interrupted=True)
        raw['complete'] = True
        if raw['finish_reason'] != 'stop':
            raise AnalysisFailure('MODEL_TRUNCATED', '模型未正常结束，可能输出截断，禁止生成成功草稿', raw=raw)
        if not raw['answer_text'].strip():
            raise AnalysisFailure('MODEL_EMPTY', '模型未返回分析正文', raw=raw)
        return raw
