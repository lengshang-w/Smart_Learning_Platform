"""Lazy, single-instance integration of knowledge-point RAG and resource retrieval."""
from importlib import import_module
import logging
import threading

from lxh_code.mycode.llm import ModelError


def load_assistant():
    package = 'lxh_code.mycode'
    settings = import_module(f'{package}.config').Settings()
    settings.validate()
    resources_module = import_module(f'{package}.resources')
    embedding = import_module(f'{package}.embedding')
    knowledge_module = import_module(f'{package}.knowledge_rag')
    client_class = import_module(f'{package}.llm').ChatClient
    resources = resources_module.load_resources(settings.resource_path)
    client = client_class(settings)
    embedder = embedding.QwenEmbedder(settings)
    vectors = embedding.resource_vectors(resources, embedder, settings)
    knowledge = knowledge_module.load_knowledge(settings.knowledge_path)
    knowledge_module.attach_pdf_pages(knowledge, settings.knowledge_path.with_name('parsed.json'))
    knowledge_vectors = knowledge_module.prepare_knowledge(knowledge, embedder, settings)
    return import_module(f'{package}.assistant').LearningAssistant(
        resources, vectors, embedder, client, settings, knowledge, knowledge_vectors)


class AssistantError(Exception):
    def __init__(self, message, status=502):
        self.message, self.status = message, status


class AssistantService:
    def __init__(self, factory=load_assistant):
        self.factory = factory
        self.instance = None
        self.lock = threading.Lock()
        self.phase = 'idle'

    def status(self):
        return {'status': self.phase, 'ready': self.instance is not None}

    def update_knowledge(self, root, updater):
        """Serialize construction with answers; reload the new data on the next ask."""
        if not self.lock.acquire(blocking=False):
            raise AssistantError('助手正在处理问题，请稍后重试知识库更新。', 503)
        try:
            self.phase = 'updating_knowledge'
            result = updater(root)
            self.instance = None
            return result
        finally:
            self.phase = 'ready' if self.instance is not None else 'idle'
            self.lock.release()

    def ask(self, question, history):
        if not self.lock.acquire(blocking=False):
            raise AssistantError('助手正在处理问题，请稍后重试。', 503)
        try:
            if self.instance is None:
                self.phase = 'loading'
                self.instance = self.factory()
            self.phase = 'answering'
            return self.instance.ask(question, history=history)
        except ImportError as error:
            logging.getLogger(__name__).exception('Assistant dependency unavailable')
            raise AssistantError('智能助手依赖尚未安装，请按根目录 environment.yml 配置 learning 环境。', 503) from error
        except ModelError as error:
            # The original client already removes credentials and upstream bodies
            # and identifies the pipeline stage, HTTP status, TLS/DNS or timeout.
            logging.getLogger(__name__).exception('Assistant model request failed')
            raise AssistantError(str(error)) from error
        except FileNotFoundError as error:
            logging.getLogger(__name__).exception('Assistant local data unavailable')
            raise AssistantError('智能助手的知识库、资源库或本地模型文件缺失，请检查 lxh_code/mycode 中的原始文件。', 503) from error
        except Exception as error:
            # Includes download transport errors, which need a JSON response so
            # the existing conversation can be retried after installing weights.
            # Do not expose paths, upstream payloads or credentials to browsers.
            logging.getLogger(__name__).exception('Assistant request failed')
            raise AssistantError('助手回答失败，请检查助手配置、模型及网络后重试。') from error
        finally:
            self.phase = 'ready' if self.instance is not None else 'idle'
            self.lock.release()
