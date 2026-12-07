"""Synchronize uploaded PDFs and incrementally publish the assistant knowledge base."""
from dataclasses import replace
from importlib import import_module
import logging
import threading

from filelock import FileLock, Timeout

from ...core.database import utc_now
from .uploads import UploadError
from lxh_code.mycode.llm import ModelError


def registered_documents(database):
    with database.connection() as connection:
        return {row['document_id'] + '.pdf': dict(row) for row in connection.execute(
            'SELECT document_id,category_id,original_filename,file_sha256 FROM documents ORDER BY document_id')}


def update_assistant_knowledge(root, database, metadata, progress=None):
    settings = replace(import_module('lxh_code.mycode.config').Settings(),
                       knowledge_path=root / 'knowledge_base/knowledge.txt', cache_dir=root / 'cache')
    settings.validate()
    candidates = import_module('lxh_code.mycode.vocabulary').load_candidates(
        database.settings.database_path)
    return import_module('lxh_code.mycode.update').update_knowledge(
        root, settings, candidates=candidates, document_metadata=metadata, progress=progress)


class KnowledgeUpdateService:
    def __init__(self, documents, assistant, updater=None):
        self.documents, self.assistant = documents, assistant
        self.updater = updater
        self.guard = threading.Lock()
        self.thread = None
        self.stopping = threading.Event()
        self.state = dict(status='idle', phase='idle', totalCount=0, readyCount=0,
                          failedDocumentIds=[], startedAt=None, finishedAt=None,
                          knowledgeUpdated=False, message='尚未执行')
        self.lock_path = documents.db.settings.resources_path / 'knowledge-update.lock'

    def status(self):
        with self.guard:
            return {**self.state, 'failedDocumentIds': list(self.state['failedDocumentIds']),
                    'assistantEnabled': True, 'mode': 'full', 'scope': 'all_pdfs'}

    def _set(self, **values):
        with self.guard:
            self.state.update(values)

    def start(self):
        with self.guard:
            if self.stopping.is_set():
                raise UploadError('SERVICE_STOPPING', '服务正在关闭，请稍后重试', 503)
            if self.state['status'] == 'running':
                raise UploadError('KNOWLEDGE_UPDATE_BUSY', '已有知识库更新正在执行，请勿重复提交', 409)
            # Acquire before accepting the request; release in the worker's finally.
            lock = FileLock(str(self.lock_path), timeout=0, thread_local=False)
            try:
                lock.acquire()
            except Timeout as error:
                raise UploadError('KNOWLEDGE_UPDATE_BUSY', '已有其他进程正在更新，请稍后重试', 409) from error
            self.state.pop('result', None)
            self.state.update(status='running', phase='syncing_pdfs', totalCount=0, readyCount=0,
                              pendingCount=0, processedCount=0,
                              failedDocumentIds=[], startedAt=utc_now(), finishedAt=None,
                              knowledgeUpdated=False, message='正在同步平台全部已保存 PDF')
            self.thread = threading.Thread(target=self._run, args=(lock,), daemon=True,
                                           name='document-knowledge-update')
            try:
                self.thread.start()
            except Exception:
                lock.release()
                self.state.update(status='failed',phase='failed',finishedAt=utc_now(),message='无法启动更新，请重试')
                raise
            return {**self.state, 'failedDocumentIds': [], 'assistantEnabled': True,
                    'mode': 'full', 'scope': 'all_pdfs'}

    def _run(self, lock):
        try:
            metadata = registered_documents(self.documents.db)
            ids = [record['document_id'] for record in metadata.values()]
            self._set(totalCount=len(ids))
            ready, failed = 0, []
            for document_id in ids:
                if self.stopping.is_set():
                    raise InterruptedError()
                try:
                    self.documents.cache_pdf(document_id)
                    ready += 1
                except Exception:
                    # SDK errors can contain signed URLs; expose only resource IDs.
                    failed.append(document_id)
                self._set(readyCount=ready, failedDocumentIds=list(failed))
            if failed:
                self._set(status='failed',phase='syncing_pdfs',message='部分 PDF 同步失败；未执行助手更新，请检查 OSS 权限、网络或文件完整性')
                return
            if self.stopping.is_set():
                raise InterruptedError()
            self._set(phase='updating_knowledge', message='PDF 已就绪，正在执行助手知识库更新')
            root = self.documents.db.settings.repository_root / 'lxh_code/mycode'
            def update(path):
                return update_assistant_knowledge(
                    path, self.documents.db, metadata, lambda done, total, name: self._set(
                        pendingCount=total, processedCount=done,
                        message=f'正在更新知识库：{done + 1}/{total} 份 PDF'))

            result = self.assistant.update_knowledge(root, self.updater or update)
            # Only whitelisted counters leave the backend, never local config/paths.
            counters = {key:result[key] for key in ('built','adopted','skipped','paragraphs','knowledge_points')
                        if isinstance(result,dict) and key in result}
            self._set(status='succeeded',phase='completed',knowledgeUpdated=True,result=counters,
                      message=f"知识库更新完成：处理 {counters.get('built', 0)} 份，跳过 {counters.get('skipped', 0)} 份；助手将在下次问答加载最新数据")
        except InterruptedError:
            self._set(status='interrupted',message='服务关闭，同步已中断；可重新执行并复用已完成文件')
        except ModelError as error:
            self._set(status='failed', message=f'知识库更新失败：{error}')
        except Exception as error:
            logging.getLogger(__name__).exception('Knowledge update failed')
            self._set(status='failed',message='更新失败，请检查数据库、助手配置、解析依赖及模型服务；已同步 PDF 保留')
        finally:
            self._set(finishedAt=utc_now())
            lock.release()

    def stop(self):
        self.stopping.set()
        thread = self.thread
        if thread and thread.is_alive():
            thread.join(timeout=1)
