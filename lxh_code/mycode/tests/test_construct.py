"""知识构建回归测试：不依赖 MinerU，不访问收费接口。"""
import json
from pathlib import Path
import tempfile
import unittest

from mycode.construct import main
from mycode.knowledge import (build_draft, refine_draft, normalize_document,
                              chapter_batches, write_json, check_mineru_version,
                              validate_refinement)
from mycode.llm import ModelError


class FakeClient:
    def __init__(self):
        self.calls = 0

    def ask_json(self, system, context, validate):
        self.calls += 1
        if "blocks" in context:
            return validate({"paragraphs": [
                {"topic": "单位向量", "content": "非零向量 $v$ 的单位向量为 $v/\\|v\\|$。"},
                {"topic": "单位向量", "content": "当 $v\\ne0$ 时，$v/\\|v\\|$ 长度为一。"},
            ]})
        return validate({"paragraphs": [{"content": "对于非零向量 $v$，$u=v/\\|v\\|$ 是与 $v$ 同方向的单位向量，其长度为一。"}]})


class ConstructTests(unittest.TestCase):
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

    def test_two_pass_and_resume_cache(self):
        with tempfile.TemporaryDirectory() as temp:
            out = Path(temp)
            write_json(out / "parsed.json", {"documents": [{"source": "A.pdf", "chapters": [
                {"title": "向量", "blocks": [{"type": "text", "content": "单位向量的定义", "page": 1}]}]}]})
            client = FakeClient()
            identity = {"model": "fake"}
            for _ in range(2):
                build_draft(out, client, identity)
                refine_draft(out, client, identity)
            self.assertEqual(client.calls, 2)
            self.assertEqual(len((out / "draft.txt").read_text(encoding="utf-8").strip().split("\n\n")), 2)
            knowledge = (out / "knowledge.txt").read_text(encoding="utf-8")
            self.assertIn("非零", knowledge)
            self.assertNotIn("source_ids", knowledge)
            self.assertNotIn("topic", knowledge)

    def test_refine_accepts_model_output_without_id_mapping(self):
        class SimpleClient:
            def ask_json(self, system, context, validate):
                self_records = context["paragraphs"]
                assert all("id" not in p for p in self_records)
                assert "source_ids" not in system
                return validate({"paragraphs": [{"content": "模型直接返回的合并结果。"}]})
        with tempfile.TemporaryDirectory() as temp:
            out = Path(temp)
            (out / "draft.txt").write_text("输入段一。\n\n输入段二。\n", encoding="utf-8")
            refine_draft(out, SimpleClient(), {"model": "fake"})
            self.assertEqual((out / "knowledge.txt").read_text(encoding="utf-8").strip(), "模型直接返回的合并结果。")
            self.assertFalse((out / "refine_recovery.json").exists())

    def test_refine_only_checks_basic_format(self):
        result = validate_refinement({"paragraphs": [
            {"content": "模型正文一", "source_ids": [99, 99]},
            {"content": "模型正文二"},
        ]})
        self.assertEqual(result, [{"content": "模型正文一"}, {"content": "模型正文二"}])
        for value in ([], "正文", [{"content": ""}]):
            with self.assertRaises(ValueError):
                validate_refinement({"paragraphs": value})

    def test_refine_network_error_is_reported(self):
        class OfflineClient:
            def ask_json(self, system, context, validate):
                raise ModelError("无法连接百炼服务")
        with tempfile.TemporaryDirectory() as temp:
            out = Path(temp)
            (out / "draft.txt").write_text("矩阵乘法的定义。", encoding="utf-8")
            with self.assertRaisesRegex(ModelError, "无法连接"):
                refine_draft(out, OfflineClient(), {"model": "fake"})
            self.assertFalse((out / "knowledge.txt").exists())

    def test_changed_draft_does_not_use_old_metadata(self):
        with tempfile.TemporaryDirectory() as temp:
            out = Path(temp)
            (out / "draft.txt").write_text("新的非零向量定义。", encoding="utf-8")
            write_json(out / "draft.meta.json", {"text_sha256": "old", "paragraphs": []})
            refine_draft(out, FakeClient(), {"model": "fake"})
            self.assertTrue((out / "knowledge.txt").exists())

    def test_cli_help(self):
        with self.assertRaises(SystemExit) as result:
            main(["--help"])
        self.assertEqual(result.exception.code, 0)


if __name__ == "__main__":
    unittest.main()
