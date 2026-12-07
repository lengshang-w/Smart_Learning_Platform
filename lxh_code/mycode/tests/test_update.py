from dataclasses import replace
from pathlib import Path
import os
import shutil
from tempfile import TemporaryDirectory, gettempdir
import unittest
from unittest.mock import Mock, patch

from filelock import FileLock, Timeout
import numpy as np

from mycode.config import Settings
from mycode.knowledge import atomic_write, paragraphs_text, read_json, write_json
from mycode.knowledge_rag import load_knowledge
from mycode.update import build_pdf, pdf_hash, state_path, update_knowledge
from mycode.vocabulary import assign_point


def paragraph(source, content="向量相加。", point="向量加法"):
    return {"knowledge_point": point, "content": content,
            "sources": [{"source": source, "title": "向量"}]}


class UpdateTests(unittest.TestCase):
    def setUp(self):
        tmp_root = Path(gettempdir()).resolve()
        if os.name == "nt" and not str(tmp_root).startswith("\\\\?\\"):
            # A cache entry nests two SHA-256 names beneath the temporary root.
            raw = str(tmp_root)
            tmp_root = Path("\\\\?\\UNC\\" + raw[2:] if raw.startswith("\\\\") else "\\\\?\\" + raw)
        self.temp = TemporaryDirectory(dir=tmp_root)
        self.addCleanup(self.temp.cleanup)
        self.root = Path(self.temp.name)
        self.settings = replace(Settings(), api_key="test", knowledge_path=self.root / "knowledge_base" / "knowledge.txt",
                                cache_dir=self.root / "cache")
        self.out = self.settings.knowledge_path.parent
        self.out.mkdir()
        self.candidates = [{'point_id': 'vector-add', 'name': '向量加法', 'category_id': 'linear-algebra'}]
        self.embedder = Mock()
        self.embedder.encode.side_effect = lambda texts: np.eye(len(texts), dtype=np.float32)
        self.builder = Mock(side_effect=self.build)
        self.resource = self.root / "published_video.example.json"
        self.resource.write_text('{"unchanged": true}', encoding="utf-8")

    def pdf(self, name, content=b"pdf-original"):
        path = self.root / name
        path.write_bytes(content)
        return path

    def build(self, pdf, workspace):
        (workspace / "input").mkdir(exist_ok=True)
        shutil.copy2(pdf, workspace / "input" / f"{pdf_hash(pdf)[:12]}_{pdf.name}")
        write_json(workspace / "parsed.json", {"documents": [{"source": pdf.name, "chapters": []}]})
        return [paragraph(pdf.name, content=pdf.read_bytes().decode())]

    def update(self, **kwargs):
        return update_knowledge(self.root, self.settings, builder=self.builder, embedder=self.embedder,
                                candidates=self.candidates, **kwargs)

    def old_knowledge(self, pdf, archive=True):
        text = paragraphs_text([assign_point(paragraph(pdf.name), self.candidates)])
        self.settings.knowledge_path.write_text(text, encoding="utf-8")
        if archive:
            (self.out / "input").mkdir(exist_ok=True)
            shutil.copy2(pdf, self.out / "input" / f"{pdf_hash(pdf)[:12]}_{pdf.name}")
        return text

    def test_legacy_adoption_incremental_merge_and_idempotence(self):
        first = self.pdf("线性代数1.pdf")
        self.old_knowledge(first)
        second = self.pdf("线性代数2.pdf", b"second")
        result = self.update()
        self.assertEqual((result["built"], result["adopted"], result["paragraphs"]), (1, 1, 2))
        self.assertEqual(self.builder.call_args.args[0], second)
        self.assertEqual({p["sources"][0]["source"] for p in load_knowledge(self.settings.knowledge_path)},
                         {first.name, second.name})
        self.embedder.encode.assert_called_once_with(["向量加法"])
        for pdf in (first, second):
            saved = read_json(state_path(pdf))
            self.assertTrue(saved["built"])
            self.assertEqual(saved["pdf_sha256"], pdf_hash(pdf))
        before = self.settings.knowledge_path.read_bytes()
        self.assertEqual(self.update()["skipped"], 2)
        self.assertEqual(self.builder.call_count, 1)
        self.assertEqual(self.embedder.encode.call_count, 1)
        self.assertEqual(self.settings.knowledge_path.read_bytes(), before)
        self.assertEqual(self.resource.read_text(encoding="utf-8"), '{"unchanged": true}')
        self.assertTrue(list((self.out / "backups").glob("*/knowledge.txt")))

    def test_build_failure_preserves_existing_library_and_unbuilt_status(self):
        first = self.pdf("A.pdf")
        original = self.old_knowledge(first)
        second = self.pdf("B.pdf")
        self.builder.side_effect = RuntimeError("构建失败")
        with self.assertRaisesRegex(RuntimeError, "构建失败"):
            self.update()
        self.assertEqual(self.settings.knowledge_path.read_text(encoding="utf-8"), original)
        self.assertTrue(read_json(state_path(first))["built"])
        self.assertFalse(read_json(state_path(second))["built"])
        self.embedder.encode.assert_not_called()
        self.builder.side_effect = self.build
        self.assertEqual(self.update()["built"], 1)

    def test_embedding_failure_does_not_publish_or_mark_complete(self):
        first = self.pdf("A.pdf")
        original = self.old_knowledge(first)
        second = self.pdf("B.pdf", b"new")
        self.embedder.encode.side_effect = RuntimeError("embedding failed")
        with self.assertRaisesRegex(RuntimeError, "embedding failed"):
            self.update()
        self.assertEqual(self.settings.knowledge_path.read_text(encoding="utf-8"), original)
        self.assertFalse(read_json(state_path(second))["built"])
        self.embedder.encode.side_effect = lambda texts: np.eye(len(texts), dtype=np.float32)
        self.assertEqual(self.update()["paragraphs"], 2)

    def test_changed_pdf_replaces_only_its_old_paragraphs(self):
        first = self.pdf("A.pdf", b"old")
        self.pdf("B.pdf", b"other")
        self.update()
        first.write_bytes(b"new")
        result = self.update()
        self.assertEqual(result["built"], 1)
        self.assertEqual({p["content"] for p in load_knowledge(self.settings.knowledge_path)}, {"new", "other"})
        self.assertEqual(self.builder.call_count, 3)

    def test_matching_filename_without_original_pdf_proof_is_rebuilt(self):
        first = self.pdf("A.pdf", b"replacement")
        self.old_knowledge(first, archive=False)
        self.assertEqual(self.update()["built"], 1)
        self.assertEqual(load_knowledge(self.settings.knowledge_path)[0]["content"], "replacement")

    def test_missing_library_is_recovered_despite_completed_state(self):
        self.pdf("A.pdf")
        self.update()
        self.settings.knowledge_path.unlink()
        self.assertEqual(self.update()["built"], 1)
        self.assertEqual(len(load_knowledge(self.settings.knowledge_path)), 1)

    def test_image_assets_and_original_formula_are_preserved_without_explanations(self):
        pdf = self.pdf("A.PDF")
        def build_with_image(pdf, workspace):
            self.build(pdf, workspace)
            folder = workspace / "source" / "images"
            folder.mkdir(parents=True)
            (folder / "image.png").write_bytes(b"image")
            return [paragraph(pdf.name, "$v$ source/images/image.png")]
        self.builder.side_effect = build_with_image
        self.update()
        item = load_knowledge(self.settings.knowledge_path)[0]
        self.assertEqual(item["content"], "$v$ source/images/image.png")
        self.assertTrue((self.out / "source/images/image.png").is_file())
        cached = read_json(self.settings.cache_dir / "knowledge_embedding_texts.json")[0]
        for field in ("semantic_text", "formula_description", "image_descriptions"):
            self.assertNotIn(field, cached)

    def test_second_pdf_failure_keeps_all_additions_unpublished(self):
        first, second = self.pdf("A.pdf"), self.pdf("B.pdf")
        self.builder.side_effect = lambda pdf, workspace: self.build(pdf, workspace) if pdf == first else (_ for _ in ()).throw(RuntimeError("fail"))
        with self.assertRaises(RuntimeError):
            self.update()
        self.assertFalse(self.settings.knowledge_path.exists())
        for pdf in (first, second):
            self.assertFalse(read_json(state_path(pdf))["built"])

    def test_concurrent_update_is_rejected(self):
        self.pdf("A.pdf")
        with FileLock(str(self.out / ".update.lock")):
            with self.assertRaises(Timeout):
                self.update()

    def test_pdf_changed_while_building_is_not_published(self):
        pdf = self.pdf("A.pdf")
        def changing(pdf, workspace):
            result = self.build(pdf, workspace)
            pdf.write_bytes(b"changed during build")
            return result
        self.builder.side_effect = changing
        with self.assertRaisesRegex(ValueError, "PDF 已变化"):
            self.update()
        self.assertFalse(self.settings.knowledge_path.exists())
        self.assertFalse(read_json(state_path(pdf))["built"])

    def test_failed_publication_does_not_adopt_copied_pdf_as_completed(self):
        pdf = self.pdf("A.pdf", b"old")
        self.update()
        pdf.write_bytes(b"new")
        def fail_publish(path, text):
            if path == self.settings.knowledge_path:
                raise OSError("publish failed")
            atomic_write(path, text)
        with patch("mycode.update.atomic_write", side_effect=fail_publish):
            with self.assertRaisesRegex(OSError, "publish failed"):
                self.update()
        self.assertEqual(load_knowledge(self.settings.knowledge_path)[0]["content"], "old")
        self.assertTrue((self.out / "input" / f"{pdf_hash(pdf)[:12]}_{pdf.name}").exists())
        self.assertFalse(read_json(state_path(pdf))["built"])
        self.assertEqual(self.update()["built"], 1)
        self.assertEqual(load_knowledge(self.settings.knowledge_path)[0]["content"], "new")

    def test_build_pdf_resumes_completed_artifacts_without_model_calls(self):
        pdf = self.pdf("A.pdf")
        workspace = self.out / "test-build"
        workspace.mkdir()
        def label(out, *args, **kwargs):
            (out / "knowledge.txt").write_text(paragraphs_text([paragraph(pdf.name)]), encoding="utf-8")
        with patch("mycode.knowledge.build_parsed") as parse, patch("mycode.knowledge.build_draft"), \
                patch("mycode.knowledge.refine_draft"), patch("mycode.knowledge.label_knowledge", side_effect=label), \
                patch("mycode.llm.ChatClient") as chat:
            for _ in range(2):
                self.assertEqual(len(build_pdf(pdf, workspace, self.settings, candidates=self.candidates)), 1)
            self.assertEqual(parse.call_count, 1)
            self.assertEqual(chat.call_count, 1)

    def test_old_free_labels_are_regenerated_from_existing_text_then_skipped(self):
        pdf = self.pdf('A.pdf')
        self.old_knowledge(pdf)
        original = paragraphs_text([paragraph(pdf.name, point='旧版自由命名')])
        self.settings.knowledge_path.write_text(original, encoding='utf-8')
        client = Mock()
        client.ask_json.side_effect = lambda system, context, validate: validate({'paragraphs': [
            {'id': p['id'], 'knowledge_point_id': 'vector-add'} for p in context['paragraphs']]})
        with patch('mycode.llm.ChatClient', return_value=client), patch(
                'mycode.knowledge.build_parsed', side_effect=AssertionError('must reuse extracted text')):
            result = update_knowledge(self.root, self.settings, candidates=self.candidates, embedder=self.embedder)
        self.assertEqual(result['built'], 1)
        item = load_knowledge(self.settings.knowledge_path)[0]
        self.assertEqual(item['knowledge_point_id'], 'vector-add')
        self.assertEqual(item['knowledge_point'], '向量加法')
        self.assertEqual(item['content'], '向量相加。')
        self.assertEqual(self.update()['skipped'], 1)
        self.builder.assert_not_called()
        self.assertTrue(any(p.read_text(encoding='utf-8') == original
                            for p in (self.out / 'backups').glob('*/knowledge.txt')))

    def test_uploaded_pdf_uses_its_category_and_preserves_display_filename(self):
        self.pdf('document-id.pdf')
        self.candidates.append({'point_id': 'other-point', 'name': '其他类别知识点', 'category_id': 'other'})
        self.update(document_metadata={'document-id.pdf': {
            'document_id': 'document-id', 'category_id': 'linear-algebra', 'original_filename': '课堂讲义.pdf'}})
        item = load_knowledge(self.settings.knowledge_path)[0]
        self.assertEqual(item['sources'][0]['filename'], '课堂讲义.pdf')
        self.assertEqual(item['category_id'], 'linear-algebra')
        self.assertEqual(item['sources'][0]['document_id'], 'document-id')

    def test_foreign_category_id_is_rejected_without_publishing(self):
        self.pdf('A.pdf')
        self.builder.side_effect = lambda pdf, workspace: [{**paragraph(pdf.name),
            'knowledge_point_id': 'foreign-id'}]
        with self.assertRaisesRegex(ValueError, '正式候选'):
            self.update()
        self.assertFalse(self.settings.knowledge_path.exists())

    def test_registered_update_ignores_stray_pdf_and_removes_its_old_evidence(self):
        self.pdf('registered.pdf')
        self.pdf('stray.pdf')
        self.update()
        self.builder.reset_mock()
        result = self.update(document_metadata={'registered.pdf': {
            'document_id': 'registered', 'category_id': 'linear-algebra',
            'original_filename': '课堂讲义.pdf'}})
        self.builder.assert_not_called()
        self.assertEqual(result['skipped'], 1)
        self.assertTrue((self.root / 'stray.pdf').is_file())
        self.assertEqual(
            [s['source'] for p in load_knowledge(self.settings.knowledge_path) for s in p['sources']],
            ['registered.pdf'])


if __name__ == "__main__":
    unittest.main()
