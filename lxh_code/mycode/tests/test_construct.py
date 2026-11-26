"""知识构建回归测试：不依赖 MinerU，不访问收费接口。"""
import json
from pathlib import Path
import tempfile
import unittest
from unittest.mock import patch

from mycode.construct import main
from mycode.knowledge import (build_draft, refine_draft, normalize_document,
                              chapter_batches, write_json, check_mineru_version,
                              validate_refinement, label_knowledge, paragraphs_text, parse_paragraphs)
from mycode.llm import ModelError


class FakeClient:
    def __init__(self):
        self.calls = 0

    def ask_json(self, system, context, validate):
        self.calls += 1
        if "blocks" in context:
            return validate({"paragraphs": [
                {"topic": "单位向量", "content": "非零向量 $v$ 的单位向量为 $v/\\|v\\|$。",
                 "sources": [{"source": context["source"], "title": context["title"]}]},
                {"topic": "单位向量", "content": "当 $v\\ne0$ 时，$v/\\|v\\|$ 长度为一。",
                 "sources": [{"source": context["source"], "title": context["title"]}]},
            ]})
        if "knowledge_point" in system:
            return validate({"paragraphs": [{"id": p["id"], "knowledge_point_id": 'unit-vector'}
                                             for p in context["paragraphs"]]})
        return validate({"paragraphs": [{"content": "对于非零向量 $v$，$u=v/\\|v\\|$ 是与 $v$ 同方向的单位向量，其长度为一。",
                                         "input_ids": [p["id"] for p in context["paragraphs"]]}]})


class ConstructTests(unittest.TestCase):
    def setUp(self):
        fake = patch('mycode.vocabulary.load_candidates', return_value=[
            {'point_id': 'unit-vector', 'name': '单位向量', 'category_id': 'linear-algebra'}])
        fake.start()
        self.addCleanup(fake.stop)

    def test_mineru_version_requires_ocr_fix(self):
        for installed in ("4.1.0", "4.1.7"):
            check_mineru_version(installed)
        for installed in ("4.0.12", "3.4.5", "4.2.0", "4.1.0rc1"):
            with self.assertRaisesRegex(ValueError, "pip install --upgrade mineru==4.1.7"):
                check_mineru_version(installed)

    def test_normalize_assets_headings_and_formula(self):
        with tempfile.TemporaryDirectory() as temp:
            root = Path(temp)
            raw, out = root / "raw", root / "out"
            (raw / "images").mkdir(parents=True)
            (raw / "images/a.png").write_bytes(b"fake-image")
            doc = normalize_document([
                {"type": "header", "text": "页眉", "page_idx": 0},
                {"type": "text", "text": "第一章", "text_level": 1},
                {"type": "text", "text": "向量", "text_level": 2},
                {"type": "text", "text": "非零向量", "page_idx": 2},
                {"type": "equation", "text": r"u=v/\|v\|", "page_idx": 2},
                {"type": "image", "img_path": "images/a.png", "page_idx": 2,
                 "image_caption": ["单位向量"]},
                {"type": "table", "table_body": '<table><tr><td rowspan="2">x</td></tr></table>', "page_idx": 3},
            ], "A.pdf", raw, out, "a")
            chapter = doc["chapters"][0]
            self.assertEqual(chapter["title"], "第一章 / 向量")
            self.assertEqual(chapter["blocks"][0]["page"], 3)
            self.assertEqual(chapter["blocks"][1]["type"], "formula")
            self.assertTrue((out / chapter["blocks"][2]["path"]).exists())
            self.assertIn('rowspan="2"', chapter["blocks"][3]["html"])

    def test_missing_formula_or_asset_fails(self):
        with tempfile.TemporaryDirectory() as temp:
            root = Path(temp)
            for item in ({"type": "equation", "text": ""},
                         {"type": "image", "img_path": "../outside.png"}):
                with self.assertRaises(ValueError):
                    normalize_document([item], "A.pdf", root, root, "a")

    def test_batching_does_not_truncate_math(self):
        chapter = {"blocks": [{"type": "formula", "latex": "x" * 2000}]}
        with self.assertRaises(ValueError):
            chapter_batches(chapter, 1000)
        chapter = {"blocks": [{"type": "text", "content": "这是正文。" * 1000}]}
        batches = chapter_batches(chapter, 1000)
        self.assertEqual("".join(b["content"] for batch in batches for b in batch), chapter["blocks"][0]["content"])
        self.assertTrue(all(sum(len(json.dumps(b, ensure_ascii=False)) for b in batch) <= 1000 for batch in batches))

    def test_three_pass_and_resume_cache(self):
        with tempfile.TemporaryDirectory() as temp:
            out = Path(temp)
            write_json(out / "parsed.json", {"documents": [{"source": "A.pdf", "chapters": [
                {"title": "向量", "blocks": [{"type": "text", "content": "单位向量的定义", "page": 1}]}]}]})
            client = FakeClient()
            identity = {"model": "fake"}
            for _ in range(2):
                build_draft(out, client, identity)
                refine_draft(out, client, identity)
                label_knowledge(out, client, identity)
            self.assertEqual(client.calls, 3)
            self.assertEqual(len((out / "draft.txt").read_text(encoding="utf-8").strip().split("\n\n")), 2)
            knowledge = (out / "knowledge.txt").read_text(encoding="utf-8")
            self.assertIn("非零", knowledge)
            self.assertNotIn("source_ids", knowledge)
            self.assertNotIn("topic", knowledge)
            self.assertIn("知识点：单位向量\n", knowledge)
            self.assertEqual(parse_paragraphs(knowledge, True)[0]["sources"],
                             [{"source": "A.pdf", "title": "向量"}])

    def test_exact_duplicates_and_semantic_merge_keep_all_sources(self):
        with tempfile.TemporaryDirectory() as temp:
            out = Path(temp)
            sources = [{"source": name, "title": title} for name, title in
                       (("A.pdf", "1.1 向量"), ("B.pdf", "单位向量"), ("A.pdf", "主要观念复习"))]
            paragraphs = [{"content": text, "sources": [source]} for text, source in
                          zip(("定义一。", "定义一。", "同一定义的另一表述。"), sources)]
            (out / "draft.txt").write_text(paragraphs_text(paragraphs), encoding="utf-8")
            client = FakeClient()
            refine_draft(out, client, {"model": "fake"})
            label_knowledge(out, client, {"model": "fake"})
            result = parse_paragraphs((out / "knowledge.txt").read_text(encoding="utf-8"), True)
            self.assertEqual(result[0]["sources"], sources)

    def test_refine_rejects_missing_and_unknown_inputs(self):
        records = [{"id": "p_0", "content": "定义", "sources": [{"source": "A.pdf", "title": "原始title"}]}]
        for value in ([], "正文", [{"content": ""}], [{"content": "结果", "input_ids": ["p_fake"]}],
                      [{"content": "结果", "input_ids": []}]):
            with self.assertRaises(ValueError):
                validate_refinement({"paragraphs": value}, records)
        with self.assertRaisesRegex(ValueError, "遗漏"):
            validate_refinement({"paragraphs": [{"content": "结果", "input_ids": ["p_0"]}]},
                                records + [{**records[0], "id": "p_1"}])

    def test_refine_network_error_is_reported(self):
        class OfflineClient:
            def ask_json(self, system, context, validate):
                raise ModelError("无法连接百炼服务")
        with tempfile.TemporaryDirectory() as temp:
            out = Path(temp)
            (out / "draft.txt").write_text(paragraphs_text([{"content": "矩阵乘法的定义。",
                "sources": [{"source": "A.pdf", "title": "矩阵"}]}]), encoding="utf-8")
            with self.assertRaisesRegex(ModelError, "无法连接"):
                refine_draft(out, OfflineClient(), {"model": "fake"})
            self.assertFalse((out / "knowledge.txt").exists())

    def test_changed_draft_does_not_use_old_metadata(self):
        with tempfile.TemporaryDirectory() as temp:
            out = Path(temp)
            (out / "draft.txt").write_text(paragraphs_text([{"content": "新的非零向量定义。",
                "sources": [{"source": "A.pdf", "title": "自定义title / 不推测章号"}]}]), encoding="utf-8")
            write_json(out / "draft.meta.json", {"text_sha256": "old", "paragraphs": []})
            refine_draft(out, FakeClient(), {"model": "fake"})
            self.assertEqual(parse_paragraphs((out / "refined.txt").read_text(encoding="utf-8"))[0]["sources"],
                             [{"source": "A.pdf", "title": "自定义title / 不推测章号"}])

    def test_old_text_requires_rebuild_instead_of_guessing_sources(self):
        with self.assertRaisesRegex(ValueError, "旧版"):
            parse_paragraphs("旧版无来源正文。")

    def test_source_format_round_trips_punctuation_and_newlines(self):
        records = [{"knowledge_point": "自由命名的知识点", "content": "数学正文。",
                    "sources": [{"source": "A；B.pdf", "title": "原始 / title\n第二行"}]}]
        self.assertEqual(parse_paragraphs(paragraphs_text(records), True), records)

    def test_label_keeps_content_and_sources_and_rejects_missing_ids(self):
        class BadClient:
            def ask_json(self, system, context, validate):
                return validate({"paragraphs": []})
        with tempfile.TemporaryDirectory() as temp:
            out = Path(temp)
            records = [{"content": "不可改写的正文。", "sources": [{"source": "A.pdf", "title": "title原文"}]}]
            (out / "refined.txt").write_text(paragraphs_text(records), encoding="utf-8")
            with self.assertRaisesRegex(ValueError, "覆盖"):
                label_knowledge(out, BadClient(), {"model": "fake"})
            label_knowledge(out, FakeClient(), {"model": "fake"})
            result = parse_paragraphs((out / "knowledge.txt").read_text(encoding="utf-8"), True)[0]
            self.assertEqual(result, {**records[0], "knowledge_point": "单位向量",
                                     'knowledge_point_id': 'unit-vector', 'category_id': 'linear-algebra'})

    def test_draft_rejects_invented_source_or_rewritten_title(self):
        class InventingClient:
            def ask_json(self, system, context, validate):
                return validate({"paragraphs": [{"topic": "单位向量", "content": "单位向量定义。",
                    "sources": [{"source": context["source"], "title": "模型猜测的第一章"}]}]})
        with tempfile.TemporaryDirectory() as temp:
            out = Path(temp)
            write_json(out / "parsed.json", {"documents": [{"source": "A.pdf", "chapters": [
                {"title": "1.1 原始title", "blocks": [{"type": "text", "content": "定义", "page": 1}]}]}]})
            with self.assertRaisesRegex(ValueError, "逐字保留"):
                build_draft(out, InventingClient(), {"model": "fake"})
            self.assertFalse((out / "draft.txt").exists())

    def test_cli_help(self):
        with self.assertRaises(SystemExit) as result:
            main(["--help"])
        self.assertEqual(result.exception.code, 0)


if __name__ == "__main__":
    unittest.main()
