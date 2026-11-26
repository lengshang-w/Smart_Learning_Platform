import os
from pathlib import Path
import tempfile
from types import SimpleNamespace
import unittest
from unittest.mock import Mock, patch

import numpy as np

from backend.app.core.auth import AuthService
from backend.app.core.config import REPOSITORY_ROOT, Settings
from backend.app.core.database import Database
from backend.tools.register_legacy_documents import completed_record, register_legacy_documents
from lxh_code.mycode.knowledge import atomic_write, paragraphs_text, read_json, write_json
from lxh_code.mycode.knowledge_rag import load_knowledge
from lxh_code.mycode.update import LABEL_POLICY, STATE_VERSION, mark_completed, pdf_hash, state_path, update_knowledge
from test_documents import pdf_bytes


class LegacyDocumentTests(unittest.TestCase):
    def setUp(self):
        temporary = tempfile.TemporaryDirectory(dir=REPOSITORY_ROOT / '.runtime')
        self.addCleanup(temporary.cleanup)
        self.environment = patch.dict(os.environ, {'DOCUMENT_STORAGE': 'local'})
        self.environment.start()
        self.addCleanup(self.environment.stop)
        self.root = Path(temporary.name)
        self.db = Database(Settings(self.root, self.root / 'platform.sqlite3'))
        self.db.initialize()
        AuthService(self.db).initialize()
        self.folder = self.root / 'lxh_code/mycode'
        self.out = self.folder / 'knowledge_base'
        self.out.mkdir(parents=True)
        self.names = ['线性代数1.pdf', '线性代数2.pdf']
        self.candidates = [{'point_id': 'inverse', 'name': '逆矩阵', 'category_id': 'linear-algebra-test'}]
        self.paragraphs = []
        for index, name in enumerate(self.names):
            (self.folder / name).write_bytes(pdf_bytes())
            self.paragraphs.append({'knowledge_point': '逆矩阵', 'knowledge_point_id': 'inverse',
                                    'category_id': 'linear-algebra-test', 'content': f'正文 {index}',
                                    'sources': [{'source': name, 'title': '原章节'}]})
        atomic_write(self.out / 'knowledge.txt', paragraphs_text(self.paragraphs))
        write_json(self.out / 'parsed.json', {'documents': [{'source': n, 'chapters': []} for n in self.names]})
        items = load_knowledge(self.out / 'knowledge.txt')
        for name in self.names:
            pdf = self.folder / name
            mark_completed(pdf, {'version': STATE_VERSION, 'pdf': name, 'pdf_sha256': pdf_hash(pdf),
                                'knowledge_path': 'knowledge_base/knowledge.txt', 'label_policy': LABEL_POLICY}, items)

    def register(self):
        return register_legacy_documents(self.db, self.names, 'linear-algebra-test', 'demo-teacher')

    def test_registration_preserves_content_and_next_update_skips_every_pdf(self):
        result = self.register()
        self.assertEqual(result['registered'], 2)
        self.assertTrue((Path(result['backup']) / 'platform.sqlite3').is_file())
        with self.db.connection() as connection:
            rows = connection.execute('SELECT * FROM documents').fetchall()
        self.assertEqual({r['original_filename'] for r in rows}, set(self.names))
        items = load_knowledge(self.out / 'knowledge.txt')
        self.assertEqual([p['content'] for p in items], [p['content'] for p in self.paragraphs])
        self.assertEqual(len(list(self.folder.glob('*.pdf'))), 2)
        for row in rows:
            pdf = self.folder / (row['document_id'] + '.pdf')
            self.assertEqual(pdf_hash(pdf), row['file_sha256'])
            self.assertTrue(completed_record(pdf, items)['built'])
            original = self.root / '.runtime/resources/document-files' / row['oss_object_key']
            self.assertEqual(original.read_bytes(), pdf.read_bytes())
            self.assertFalse((self.folder / row['original_filename']).exists())
            self.assertEqual((self.folder / 'source_pdfs' / row['original_filename']).read_bytes(), pdf.read_bytes())
            self.assertTrue((Path(result['backup']) / 'lxh_code/mycode' / row['original_filename']).is_file())
        for item in items:
            source = item['sources'][0]
            self.assertEqual(source['source'], source['document_id'] + '.pdf')
            self.assertIn(source['filename'], self.names)
        settings = SimpleNamespace(knowledge_path=self.out / 'knowledge.txt', cache_dir=self.folder / 'cache',
                                   model_id='test', model_revision='main', max_length=128)
        builder = Mock(side_effect=AssertionError('已完成教材不应重新构建'))
        embedder = Mock()
        embedder.encode.side_effect = lambda texts: np.eye(len(texts), dtype=np.float32)
        updated = update_knowledge(self.folder, settings, builder=builder, embedder=embedder,
                                   candidates=self.candidates)
        self.assertEqual((updated['built'], updated['skipped'], updated['paragraphs']), (0, 2, 2))
        builder.assert_not_called()
        self.assertEqual(self.register()['registered'], 0)
        with self.db.connection() as connection:
            self.assertEqual(connection.execute('SELECT count(*) FROM documents').fetchone()[0], 2)

    def test_changed_pdf_is_rejected_before_registration_or_knowledge_changes(self):
        before = (self.out / 'knowledge.txt').read_bytes()
        (self.folder / self.names[0]).write_bytes(pdf_bytes() + b'changed')
        with self.assertRaises(ValueError):
            self.register()
        self.assertEqual((self.out / 'knowledge.txt').read_bytes(), before)
        with self.db.connection() as connection:
            self.assertEqual(connection.execute('SELECT count(*) FROM documents').fetchone()[0], 0)
        self.assertEqual(len(list(self.folder.glob('*.pdf'))), 2)

    def test_unfinished_legacy_pdf_cannot_be_marked_completed_by_registration(self):
        marker = state_path(self.folder / self.names[1])
        state = read_json(marker)
        write_json(marker, {**state, 'built': False})
        with self.assertRaises(ValueError):
            self.register()
        self.assertFalse(read_json(marker)['built'])
        with self.db.connection() as connection:
            self.assertEqual(connection.execute('SELECT count(*) FROM documents').fetchone()[0], 0)


if __name__ == '__main__':
    unittest.main()
