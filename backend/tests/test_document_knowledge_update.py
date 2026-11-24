import io
import os
from pathlib import Path
import tempfile
import threading
import unittest
from unittest.mock import Mock, patch

from backend.app.core.auth import AuthService
from backend.app.core.config import Settings
from backend.app.core.database import Database
from backend.app.modules.assistant.service import AssistantService, AssistantError
from backend.app.modules.resources.documents import DocumentService
from backend.app.modules.resources.knowledge_update import KnowledgeUpdateService
from backend.app.modules.resources.uploads import UploadError
from test_documents import PdfStore, pdf_bytes


class KnowledgeUpdateTests(unittest.TestCase):
    def setUp(self):
        temp=tempfile.TemporaryDirectory(); self.addCleanup(temp.cleanup)
        root=Path(temp.name)
        db=Database(Settings(root,root/'test.sqlite3')); db.initialize(); AuthService(db).initialize()
        self.store=PdfStore(); self.docs=DocumentService(db,self.store)
        self.document=self.docs.upload(io.BytesIO(pdf_bytes()),'test.pdf','PDF','demo-teacher','linear-algebra-test')['documentId']
        self.assistant=AssistantService(factory=Mock())

    def controller(self, enabled=False, updater=None):
        with patch.dict(os.environ,{'DOCUMENT_KNOWLEDGE_ASSISTANT_ENABLED':str(enabled).lower()}):
            service=KnowledgeUpdateService(self.docs,self.assistant,updater=updater or Mock(return_value={}))
        self.addCleanup(service.stop)
        return service

    def finish(self, service):
        service.thread.join(timeout=10)
        self.assertFalse(service.thread.is_alive())
        return service.status()

    def test_disabled_downloads_and_reuses_cache_without_loading_assistant(self):
        updater=Mock(side_effect=AssertionError('must not call D'))
        service=self.controller(updater=updater)
        with patch('backend.app.modules.resources.knowledge_update.import_module',side_effect=AssertionError('must not import D')):
            service.start(); result=self.finish(service)
            self.assertEqual(result['status'],'succeeded')
            self.assertEqual(result['readyCount'],1)
            self.assertFalse(result['knowledgeUpdated'])
            self.assertEqual(result['mode'],'sync_only')
            self.assertTrue((self.docs.db.settings.repository_root/'lxh_code/mycode'/f'{self.document}.pdf').is_file())
            service.start(); self.finish(service)
        updater.assert_not_called(); self.assistant.factory.assert_not_called()
        self.assertEqual(self.store.downloads,1)

    def test_enabled_updates_after_sync_and_invalidates_loaded_assistant(self):
        old=object(); self.assistant.instance=old
        def update(root):
            self.assertTrue((root/f'{self.document}.pdf').is_file())
            self.assertEqual(self.assistant.phase,'updating_knowledge')
            with self.assertRaises(AssistantError):self.assistant.ask('question',[])
            return {'built':1,'paragraphs':3,'knowledge_path':'private-path'}
        service=self.controller(True,update)
        service.start(); result=self.finish(service)
        self.assertTrue(result['knowledgeUpdated'])
        self.assertEqual(result['result'],{'built':1,'paragraphs':3})
        self.assertIsNone(self.assistant.instance)
        self.assertEqual(self.assistant.phase,'idle')
        self.assistant.factory.assert_not_called()

    def test_sync_failure_never_invokes_updater(self):
        updater=Mock(); service=self.controller(True,updater); self.store.corrupt=True
        service.start(); result=self.finish(service)
        self.assertEqual(result['status'],'failed')
        self.assertEqual(result['failedDocumentIds'],[self.document])
        self.assertFalse(result['knowledgeUpdated']); updater.assert_not_called()

    def test_assistant_failure_keeps_pdf_and_previous_instance_and_allows_retry(self):
        old=object(); self.assistant.instance=old
        updater=Mock(side_effect=ModuleNotFoundError('private credentials must not leak'))
        service=self.controller(True,updater)
        service.start(); result=self.finish(service)
        self.assertEqual(result['status'],'failed'); self.assertIs(self.assistant.instance,old)
        self.assertNotIn('private credentials',str(result)); self.assertEqual(result['readyCount'],1)
        updater.side_effect=None; updater.return_value={'skipped':1}
        service.start(); self.assertTrue(self.finish(service)['knowledgeUpdated'])
        self.assertEqual(self.store.downloads,1)

    def test_repeated_and_other_worker_requests_are_rejected(self):
        entered,release=threading.Event(),threading.Event()
        def slow(_): entered.set(); release.wait(timeout=5); return {}
        service=self.controller(True,slow); other=self.controller()
        service.start()
        try:
            self.assertTrue(entered.wait(timeout=5))
            for target in [service,other]:
                with self.assertRaises(UploadError) as e:target.start()
                self.assertEqual(e.exception.status,409)
        finally:release.set(); self.finish(service)
        other.start(); self.assertEqual(self.finish(other)['status'],'succeeded')

    def test_busy_assistant_is_preserved_and_not_updated(self):
        service=self.controller(True)
        with self.assistant.lock:
            service.start(); result=self.finish(service)
        self.assertEqual(result['status'],'failed')
        self.assertFalse(result['knowledgeUpdated'])

    def test_invalid_switch_fails_explicitly(self):
        with patch.dict(os.environ,{'DOCUMENT_KNOWLEDGE_ASSISTANT_ENABLED':'typo'}):
            with self.assertRaises(ValueError):KnowledgeUpdateService(self.docs,self.assistant)


if __name__=='__main__':unittest.main()
