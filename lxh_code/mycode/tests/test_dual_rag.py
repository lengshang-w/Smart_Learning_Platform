import json
from dataclasses import replace
from pathlib import Path
from tempfile import TemporaryDirectory
import unittest
from unittest.mock import Mock

import numpy as np

from mycode.assistant import LearningAssistant
from mycode.config import Settings
from mycode.knowledge_rag import load_knowledge, prepare_knowledge
from mycode.llm import ChatClient, ModelError
from mycode.resources import load_resources
from mycode.retrieval import VectorIndex


class DualRagTests(unittest.TestCase):
    def setUp(self):
        self.temp = TemporaryDirectory(dir=Path(__file__).resolve().parents[1] / "tmp")
        self.addCleanup(self.temp.cleanup)
        self.root = Path(self.temp.name)
        self.settings = replace(Settings(), api_key="test", cache_dir=self.root / "cache",
            knowledge_path=self.root / "knowledge.txt", rag_log_path=self.root / "RAG.log",
            top_k=2, min_score=.5, knowledge_min_score=.5)
        self.resources = load_resources(Path(__file__).resolve().parents[1] / "published_video.example.json")
        self.k = [{"knowledge_id": "k_a", "content": "方阵可逆的条件。"},
                  {"knowledge_id": "k_b", "content": "逆矩阵的计算方法。"}]
        self.embedder = Mock()
        self.embedder.encode.side_effect = lambda texts, **kw: np.array(
            [[1., 0.] if "条件" in t else [0., 1.] for t in texts], dtype=np.float32)
        self.client = Mock()
        self.assistant = LearningAssistant(self.resources,
            np.array([[1, 0], [.8, .6], [0, 1], [-1, 0], [0, -1]], dtype=np.float32),
            self.embedder, self.client, self.settings, self.k, np.eye(2, dtype=np.float32))

    def test_two_libraries_history_context_and_jsonl(self):
        calls = []
        def respond(system, context, validate):
            calls.append(context)
            if "max_sub_questions" in context:
                return validate({"sub_questions": ["可逆条件", "计算逆矩阵"]})
            if "max_learning_needs" in context:
                self.assertEqual(len(context["knowledge_hits"]), 2)
                return validate({"knowledge_points": ["可逆条件", "逆矩阵"],
                                 "learning_needs": ["可逆条件", "计算示例"]})
            self.assertEqual(len(context["knowledge_hits"]), 2)
            self.assertEqual(len(context["sub_questions"]), 2)
            self.assertTrue(context["resource_candidates"])
            return validate({"answer": "先判断可逆，再计算。[k_a]", "recommendations": [
                {"segment_id": context["resource_candidates"][0]["segment_id"]}]})
        self.client.ask_json.side_effect = respond
        history = [{"role": "user", "content": "逆矩阵"}]
        for _ in range(2):
            result = self.assistant.ask("它的条件及计算？", history)
            self.assertEqual(set(result), {"question", "answer", "recommendations"})
        records = [json.loads(line) for line in self.settings.rag_log_path.read_text(encoding="utf-8").splitlines()]
        self.assertEqual(len(records), 2)
        self.assertNotEqual(records[0]["request_id"], records[1]["request_id"])
        self.assertEqual(records[0]["status"], "success")
        self.assertEqual(len(records[0]["knowledge_queries"]), 2)
        self.assertEqual(len(records[0]["resource_queries"]), 2)
        self.assertIn(records[0]["resource_hits"][0]["knowledge_id"], ["k_a", "k_b"])
        self.assertTrue(all(c["conversation_history"] == history for c in calls))

    def test_failure_is_logged_with_stage(self):
        self.client.ask_json.side_effect = ModelError("连接失败")
        with self.assertRaisesRegex(ModelError, "子问题拆分"):
            self.assistant.ask("问题")
        record = json.loads(self.settings.rag_log_path.read_text(encoding="utf-8"))
        self.assertEqual(record["status"], "error")
        self.assertEqual(record["stage"], "子问题拆分")

    def test_images_formula_cache_and_invalidation(self):
        folder = self.root / "source" / "images"
        folder.mkdir(parents=True)
        asset = folder / "a.png"
        asset.write_bytes(b"image-one")
        self.settings.knowledge_path.write_text("向量 $v$ 与 source/images/a.png\n\n向量加法。", encoding="utf-8")
        vision, formula, embedder = Mock(), Mock(), Mock()
        vision.ask_json.return_value = "图中两个向量构成平行四边形。"
        formula.ask_json.return_value = "v 表示向量。"
        embedder.encode.return_value = np.eye(2, dtype=np.float32)
        for _ in range(2):
            items = load_knowledge(self.settings.knowledge_path)
            prepare_knowledge(items, embedder, formula, vision, self.settings)
            self.assertNotIn("source/images/", items[0]["embedding_text"])
            self.assertIn("source/images/", items[0]["content"])
            self.assertIn("v 表示向量", items[0]["embedding_text"])
        self.assertEqual(vision.ask_json.call_count, 1)
        self.assertEqual(formula.ask_json.call_count, 1)
        self.assertEqual(embedder.encode.call_count, 1)
        asset.write_bytes(b"image-two")
        prepare_knowledge(load_knowledge(self.settings.knowledge_path), embedder, formula, vision, self.settings)
        self.assertEqual(vision.ask_json.call_count, 2)

    def test_exhaustive_search_top_k_and_threshold(self):
        vectors = np.eye(4, dtype=np.float32)
        index = VectorIndex(vectors)
        rows = index.search(vectors, 10, .5)
        self.assertEqual(rows, [[(i, 1.0)] for i in range(4)])
        self.assertEqual(index.search(np.zeros((1, 4), dtype=np.float32), 2, .5), [[]])

    def test_multimodal_request_contains_actual_image_bytes(self):
        path = self.root / "image.png"
        path.write_bytes(b"actual-image-bytes")
        client = ChatClient(self.settings)
        client._complete = Mock(return_value='{"description":"图片说明"}')
        client.ask_json("JSON", {"knowledge": "内容"}, lambda value: value, images=[path])
        content = client._complete.call_args.args[0][1]["content"]
        self.assertTrue(content[1]["image_url"]["url"].startswith("data:image/png;base64,"))

    def test_reject_unknown_knowledge_citation(self):
        for citation in ("[k_fake]", "[knowledge_id: k_fake]", "[knowledge_id：k_fake]"):
            with self.subTest(citation=citation), self.assertRaisesRegex(ValueError, "knowledge_id"):
                self.assistant._validate_answer({"answer": "引用" + citation, "recommendations": []}, [], self.k)

    def test_labelled_citations_are_checked_and_normalized(self):
        result = self.assistant._validate_answer({
            "answer": "条件[knowledge_id: k_a]，计算[knowledge_id：k_b]。", "recommendations": [],
        }, [], self.k)
        self.assertEqual(result["answer"], "条件[k_a]，计算[k_b]。")
        with self.assertRaisesRegex(ValueError, "knowledge_id"):
            self.assistant._validate_answer({
                "answer": "引用[knowledge_id: k_a]", "recommendations": [],
            }, [], [])

    def test_combined_citation_cannot_hide_unknown_id(self):
        with self.assertRaisesRegex(ValueError, "知识引用"):
            self.assistant._validate_answer({
                "answer": "引用[k_a, k_fake]", "recommendations": [],
            }, [], self.k)

    def test_no_evidence_still_answers_and_logs_empty_hits(self):
        self.embedder.encode.side_effect = lambda texts, **kw: np.zeros((len(texts), 2), dtype=np.float32)
        def respond(system, context, validate):
            if "max_sub_questions" in context:
                return validate({"sub_questions": ["无关问题"]})
            if "max_learning_needs" in context:
                return validate({"learning_needs": ["无关需求"], "knowledge_points": ["无关知识"]})
            self.assertEqual(context["knowledge_hits"], [])
            self.assertEqual(context["resource_candidates"], [])
            return validate({"answer": "本站暂无匹配知识和资源。", "recommendations": []})
        self.client.ask_json.side_effect = respond
        self.assistant.ask("无关问题")
        record = json.loads(self.settings.rag_log_path.read_text(encoding="utf-8"))
        self.assertEqual(record["status"], "success")
        self.assertEqual(record["knowledge_hits"], [])
        self.assertEqual(record["resource_hits"], [])

    def test_empty_missing_images_and_invalid_plan(self):
        self.settings.knowledge_path.write_text("\n", encoding="utf-8")
        with self.assertRaises(ValueError):
            load_knowledge(self.settings.knowledge_path)
        with self.assertRaises(ValueError):
            prepare_knowledge([{"knowledge_id": "k", "content": "source/images/missing.png"}],
                self.embedder, self.client, self.client, self.settings)
        with self.assertRaises(ValueError):
            self.assistant._validate_sub_questions({"sub_questions": []})


if __name__ == "__main__":
    unittest.main()
