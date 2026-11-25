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
from mycode.knowledge import paragraphs_text
from mycode.llm import ChatClient, ModelError
from mycode.resources import load_resources
from mycode.retrieval import VectorIndex, retrieve_knowledge


class DualRagTests(unittest.TestCase):
    def setUp(self):
        self.temp = TemporaryDirectory(dir=Path(__file__).resolve().parents[1] / "tmp")
        self.addCleanup(self.temp.cleanup)
        self.root = Path(self.temp.name)
        self.settings = replace(Settings(), api_key="test", cache_dir=self.root / "cache",
            knowledge_path=self.root / "knowledge.txt", rag_log_path=self.root / "RAG.log",
            top_k=2, min_score=.5, knowledge_min_score=.5)
        self.resources = load_resources(Path(__file__).resolve().parents[1] / "published_video.example.json")
        self.k = [{"knowledge_id": "k_a", "knowledge_point": "可逆条件", "content": "方阵可逆的条件。",
                   "sources": [{"source": "A.pdf", "title": "可逆性"}, {"source": "B.pdf", "title": "矩阵"}]},
                  {"knowledge_id": "k_b", "knowledge_point": "逆矩阵", "content": "逆矩阵的计算方法。",
                   "sources": [{"source": "A.pdf", "title": "逆矩阵"}]}]
        self.embedder = Mock()
        self.embedder.encode.side_effect = lambda texts, **kw: np.array(
            [[1., 0.] if "条件" in t else [0., 1.] for t in texts], dtype=np.float32)
        self.client = Mock()
        self.assistant = LearningAssistant(self.resources,
            np.array([[1, 0], [.8, .6], [0, 1], [-1, 0], [0, -1]], dtype=np.float32),
            self.embedder, self.client, self.settings, self.k, np.eye(2, dtype=np.float32),
            knowledge_candidates=[{'point_id': str(i), 'name': name, 'category_id': 'test'} for i, name in enumerate(
                ['可逆条件', '逆矩阵', '计算逆矩阵', '无关知识点', '无关知识'])])

    def test_two_libraries_history_context_and_jsonl(self):
        calls = []
        def respond(system, context, validate):
            calls.append(context)
            if "max_knowledge_points" in context:
                return validate({"knowledge_points": ["可逆条件", "计算逆矩阵"]})
            if "max_learning_needs" in context:
                self.assertEqual(len(context["knowledge_hits"]), 2)
                return validate({"knowledge_points": ["可逆条件", "逆矩阵"],
                                 "learning_needs": ["可逆条件", "计算示例"]})
            self.assertEqual(len(context["knowledge_hits"]), 2)
            self.assertEqual(len(context["query_knowledge_points"]), 2)
            self.assertTrue(context["resource_candidates"])
            return validate({"answer": "先判断可逆，再计算。[k_a]", "recommendations": [
                {"segment_id": context["resource_candidates"][0]["segment_id"]}]})
        self.client.ask_json.side_effect = respond
        history = [{"role": "user", "content": "逆矩阵"}]
        for _ in range(2):
            result = self.assistant.ask("它的条件及计算？", history)
            self.assertEqual(set(result), {"question", "answer", "recommendations"})
            self.assertIn("A.pdf / 可逆性；B.pdf / 矩阵", result["answer"])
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
        with self.assertRaisesRegex(ModelError, "知识点分解"):
            self.assistant.ask("问题")
        record = json.loads(self.settings.rag_log_path.read_text(encoding="utf-8"))
        self.assertEqual(record["status"], "error")
        self.assertEqual(record["stage"], "知识点分解")

    def test_point_only_embedding_ignores_images_and_old_generated_descriptions(self):
        self.settings.knowledge_path.write_text(paragraphs_text([
            {"knowledge_point": "向量图示", "content": "向量 $v$ 与 source/images/a.png",
             "sources": [{"source": "A.pdf", "title": "向量"}]},
            {"knowledge_point": "向量加法", "content": "向量加法。",
             "sources": [{"source": "B.pdf", "title": "加法"}]}]), encoding="utf-8")
        embedder = Mock()
        embedder.encode.return_value = np.eye(2, dtype=np.float32)
        for _ in range(2):
            items = load_knowledge(self.settings.knowledge_path)
            items[0].update(semantic_text="旧说明", image_descriptions=["旧图片说明"], formula_description="旧公式说明")
            prepare_knowledge(items, embedder, self.settings)
            self.assertNotIn("source/images/", items[0]["embedding_text"])
            self.assertIn("source/images/", items[0]["content"])
            self.assertEqual(items[0]["embedding_text"], "向量图示")
            for field in ("semantic_text", "image_descriptions", "formula_description"):
                self.assertNotIn(field, items[0])
            self.assertEqual(embedder.encode.call_args.args[0], ["向量图示", "向量加法"])
        self.assertEqual(embedder.encode.call_count, 1)
        self.assertFalse((self.settings.cache_dir / "knowledge_prepared").exists())
        saved = json.loads((self.settings.cache_dir / "knowledge_embedding_texts.json").read_text(encoding="utf-8"))
        self.assertNotIn("semantic_text", saved[0])

    def test_repeated_points_encode_once_and_keep_all_paragraph_rows(self):
        items = [self.k[0], {**self.k[0], "knowledge_id": "k_c", "content": "第二段。"}, self.k[1]]
        vectors = prepare_knowledge(items, self.embedder, self.settings)
        self.embedder.encode.assert_called_once_with(["可逆条件", "逆矩阵"])
        np.testing.assert_array_equal(vectors, [[1, 0], [1, 0], [0, 1]])
        items[0]["content"] = "正文变化不改变知识点向量。"
        prepare_knowledge(items, self.embedder, self.settings)
        self.assertEqual(self.embedder.encode.call_count, 1)
        prepare_knowledge(items, self.embedder, self.settings, rebuild=True)
        self.assertEqual(self.embedder.encode.call_count, 2)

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
        self.assertTrue(result["answer"].startswith("条件[k_a]，计算[k_b]。"))
        self.assertIn("A.pdf / 可逆性；B.pdf / 矩阵", result["answer"])
        self.assertIn("A.pdf / 逆矩阵", result["answer"])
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
            if "max_knowledge_points" in context:
                return validate({"knowledge_points": ["无关知识点"]})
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

    def test_empty_missing_points_and_invalid_plan(self):
        self.settings.knowledge_path.write_text("\n", encoding="utf-8")
        with self.assertRaises(ValueError):
            load_knowledge(self.settings.knowledge_path)
        with self.assertRaises(ValueError):
            prepare_knowledge([{"knowledge_id": "k", "content": "正文"}], self.embedder, self.settings)
        with self.assertRaises(ValueError):
            self.assistant._validate_query_points({"knowledge_points": []})

    def test_planning_rejects_free_names_and_unknown_formal_points(self):
        for values in (['模型自由命名'], ['可逆条件', '不存在的名称']):
            with self.assertRaisesRegex(ValueError, '正式名称'):
                self.assistant._validate_query_points({'knowledge_points': values})
        with self.assertRaisesRegex(ValueError, '正式名称'):
            self.assistant._validate_plan({'learning_needs': ['讲解'], 'knowledge_points': ['自由命名']})

    def test_reference_list_uses_registered_original_pdf_name(self):
        evidence = [{**self.k[0], 'sources': [{'source': 'uuid.pdf', 'filename': '教师补充讲义.pdf',
                                             'document_id': 'uuid', 'title': '原始章节'}]}]
        result = self.assistant._validate_answer({'answer': '定义[k_a]。', 'recommendations': []}, [], evidence)
        self.assertIn('参考资料：', result['answer'])
        self.assertIn('教师补充讲义.pdf / 原始章节', result['answer'])
        self.assertNotIn('uuid.pdf', result['answer'])
        with self.assertRaisesRegex(ValueError, '必须引用'):
            self.assistant._validate_answer({'answer': '没有引用的回答', 'recommendations': []}, [], evidence)

    def test_exact_formal_point_returns_all_its_paragraphs(self):
        items = [{**self.k[0], 'knowledge_point_id': 'formal-a'},
                 {**self.k[0], 'knowledge_id': 'k_c', 'knowledge_point_id': 'formal-a',
                  'content': '与学生问题字面毫不相似的完整第二段。'},
                 {**self.k[1], 'knowledge_point_id': 'formal-b'}]
        index = VectorIndex(np.array([[0, 1], [0, 1], [1, 0]], dtype=np.float32))
        hits, _ = retrieve_knowledge(['可逆条件'], items, index, self.embedder, 1, .9, 1)
        self.assertEqual([h['knowledge_id'] for h in hits], ['k_a', 'k_c'])

    def test_same_point_expands_all_paragraphs_despite_candidate_limits(self):
        items = [self.k[0], {**self.k[0], "knowledge_id": "k_c", "content": "同一知识点的第二段。"}, self.k[1]]
        index = VectorIndex(np.array([[1, 0], [1, 0], [0, 1]], dtype=np.float32))
        hits, groups = retrieve_knowledge(["可逆条件"], items, index, self.embedder, 1, .5, 1)
        self.assertEqual([h["knowledge_id"] for h in hits], ["k_a", "k_c"])
        self.assertEqual([h["knowledge_id"] for h in groups[0]["hits"]], ["k_a", "k_c"])
        self.assertEqual(hits[1]["sources"], self.k[0]["sources"])

    def test_repeated_points_do_not_crowd_out_other_top_k_points(self):
        items = [self.k[0], {**self.k[0], "knowledge_id": "k_c"}, self.k[1]]
        index = VectorIndex(np.array([[1, 0], [1, 0], [.8, .6]], dtype=np.float32))
        hits, _ = retrieve_knowledge(["可逆性的条件", "可逆性的条件"], items, index, self.embedder, 2, .5, 2)
        self.assertEqual([h["knowledge_id"] for h in hits], ["k_a", "k_c", "k_b"])
        self.assertEqual(len(hits[0]["matched_queries"]), 2)

    def test_old_unlabelled_knowledge_is_not_embedded_as_body(self):
        self.settings.knowledge_path.write_text("只有正文，没有知识点和来源。", encoding="utf-8")
        with self.assertRaisesRegex(ValueError, "旧版"):
            load_knowledge(self.settings.knowledge_path)

    def test_loader_keeps_same_point_and_body_with_different_sources(self):
        paragraphs = [{"knowledge_point": "单位向量", "content": "同一正文。",
                       "sources": [{"source": source, "title": "向量"}]} for source in ("A.pdf", "B.pdf")]
        self.settings.knowledge_path.write_text(paragraphs_text(paragraphs), encoding="utf-8")
        items = load_knowledge(self.settings.knowledge_path)
        self.assertEqual(len(items), 2)
        self.assertNotEqual(items[0]["knowledge_id"], items[1]["knowledge_id"])
        self.assertEqual([item["sources"][0]["source"] for item in items], ["A.pdf", "B.pdf"])


if __name__ == "__main__":
    unittest.main()
