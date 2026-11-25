import json
import socket
import ssl
import os
import runpy
from dataclasses import replace
from pathlib import Path
from tempfile import TemporaryDirectory
import unittest
from unittest.mock import Mock, patch
from urllib.error import URLError

import numpy as np

from mycode.assistant import LearningAssistant
from mycode.config import Settings
from mycode.embedding import resource_vectors
from mycode.llm import ChatClient, ModelError
from mycode.resources import embedding_text, load_resources


SAMPLE = Path(__file__).resolve().parents[1] / "published_video.example.json"


class PipelineTests(unittest.TestCase):
    def test_empty_environment_endpoint_uses_template_default(self):
        with patch.dict(os.environ, {'DASHSCOPE_BASE_URL': ''}):
            settings = runpy.run_path(str(SAMPLE.parent / 'config.example.py'))['Settings']()
        self.assertTrue(settings.base_url.startswith('https://'))

    def test_invalid_endpoint_is_reported_before_sending_a_request(self):
        with self.assertRaisesRegex(ModelError, '服务地址无效'):
            ChatClient(replace(self.settings, base_url=''))

    def setUp(self):
        self.temp = TemporaryDirectory()
        self.addCleanup(self.temp.cleanup)
        self.resources = load_resources(SAMPLE)
        self.settings = replace(Settings(), api_key="test-key", top_k=2, min_score=0.5, rag_log_path=Path(self.temp.name) / "RAG.log")
        self.embedder = Mock()
        self.client = Mock()
        vectors = np.array([[1, 0], [0.8, 0.6], [0, 1], [-1, 0], [0, -1]], dtype=np.float32)
        self.assistant = LearningAssistant(self.resources, vectors, self.embedder, self.client, self.settings)

    def load_temp(self, data):
        with TemporaryDirectory(dir=SAMPLE.parent) as folder:
            path = Path(folder) / "resources.json"
            path.write_text(json.dumps(data, ensure_ascii=False), encoding="utf-8")
            return load_resources(path)

    def test_actual_published_schema(self):
        self.assertEqual(len(self.resources), 5)
        for item in self.resources:
            self.assertEqual(item["duration_ms"], item["end_ms"] - item["start_ms"])

    def test_embedding_uses_exactly_five_fields(self):
        item = {**self.resources[0], "video_title": "不得嵌入的父标题"}
        text = embedding_text(item)
        self.assertEqual(len(text.splitlines()), 5)
        for key in ("video_id", "segment_id", "start_ms", "video_title"):
            self.assertNotIn(key, text)
        self.assertIn(item["summary"], text)

    def test_parent_video_id_and_legacy_alias(self):
        item = dict(self.resources[0])
        video_id = item.pop("video_id")
        self.assertEqual(self.load_temp({"video_id": video_id, "segments": [item]})[0]["video_id"], video_id)
        self.assertEqual(self.load_temp([{**item, "vedio_id": video_id}])[0]["video_id"], video_id)

    def test_multiple_published_videos(self):
        data = [{"video_id": r["video_id"], "segments": [r]} for r in self.resources]
        self.assertEqual(len(self.load_temp(data)), 5)

    def test_reject_invalid_times_and_duplicate_ids(self):
        for data in ([{**self.resources[0], "duration_ms": 1}],
                     [{**self.resources[0], "start_ms": True}],
                     [self.resources[0], self.resources[0]], []):
            with self.subTest(data_type=str(type(data))), self.assertRaises(ValueError):
                self.load_temp(data)

    def test_retrieve_each_need_and_merge_without_losing_matches(self):
        self.embedder.encode.return_value = np.array([[1, 0], [0, 1]], dtype=np.float32)
        hits = self.assistant.retrieve(["求逆原理", "不可逆判定"])
        self.assertEqual([h["segment_id"] for h in hits[:2]],
                         [self.resources[0]["segment_id"], self.resources[2]["segment_id"]])
        middle = next(h for h in hits if h["segment_id"] == self.resources[1]["segment_id"])
        self.assertEqual(len(middle["matched_needs"]), 2)
        self.embedder.encode.assert_called_once_with(["求逆原理", "不可逆判定"], query=True)

    def test_threshold_allows_no_candidates(self):
        self.embedder.encode.return_value = np.array([[0, 0]], dtype=np.float32)
        self.assertEqual(self.assistant.retrieve(["无关问题"]), [])

    def test_no_candidates_still_answers_without_recommending(self):
        self.embedder.encode.return_value = np.array([[0, 0]], dtype=np.float32)
        def ask_json(system, context, validate):
            if "max_learning_needs" in context:
                return validate({"learning_needs": ["量子力学入门"]})
            self.assertEqual(context["resource_candidates"], [])
            return validate({"answer": "可以先了解波函数。目前本站暂无匹配资源。", "recommendations": []})
        self.client.ask_json.side_effect = ask_json
        self.assertEqual(self.assistant.ask("如何入门量子力学？")["recommendations"], [])

    def test_recommendation_fields_are_from_source(self):
        source = self.resources[0]
        result = self.assistant._validate_answer({"answer": "解答", "recommendations": [{
            "segment_id": source["segment_id"], "start_ms": 999999,
            "title": "模型编造的标题", "reason": "适合原理学习",
        }]}, [source])
        item = result["recommendations"][0]
        self.assertEqual(item["title"], source["title"])
        self.assertEqual(item["start_ms"], source["start_ms"])
        self.assertEqual(item["vedio_id"], source["video_id"])

    def test_reject_fabricated_or_duplicate_recommendations(self):
        source = self.resources[0]
        good = {"segment_id": source["segment_id"], "reason": "讲解原理"}
        for items in ([{"segment_id": "fake", "reason": "错误"}], [good, good]):
            with self.assertRaises(ValueError):
                self.assistant._validate_answer({"answer": "解答", "recommendations": items}, [source])

    def test_full_orchestration_without_external_calls(self):
        self.embedder.encode.return_value = np.array([[1, 0]], dtype=np.float32)
        def ask_json(system, context, validate):
            if "max_learning_needs" in context:
                return validate({"learning_needs": ["初等行变换求逆原理"]})
            self.assertEqual(context["question"], "怎么求逆矩阵？")
            self.assertNotIn("knowledge_points", context)
            self.assertTrue(context["resource_candidates"])
            return validate({"answer": "将(A|I)化为(I|A^{-1})。", "recommendations": [{
                "segment_id": context["resource_candidates"][0]["segment_id"],
            }]})
        self.client.ask_json.side_effect = ask_json
        result = self.assistant.ask("怎么求逆矩阵？")
        self.assertEqual(len(result["recommendations"]), 1)
        self.assertNotIn("reason", result["recommendations"][0])
        self.assertEqual(self.client.ask_json.call_count, 2)

    def test_cache_reuse_and_resource_change_invalidates_cache(self):
        with TemporaryDirectory(dir=SAMPLE.parent) as folder:
            settings = replace(self.settings, cache_dir=Path(folder))
            self.embedder.encode.return_value = np.tile([[1., 0.]], (5, 1))
            resource_vectors(self.resources, self.embedder, settings)
            resource_vectors(self.resources, self.embedder, settings)
            self.assertEqual(self.embedder.encode.call_count, 1)
            edited = [{**r, "title": r["title"] + "修订"} for r in self.resources]
            resource_vectors(edited, self.embedder, settings)
            self.assertEqual(self.embedder.encode.call_count, 2)
            self.assertFalse((Path(folder) / "RAG.log").exists())

    def test_history_reaches_planning_and_answering(self):
        history = [{"role": "user", "content": "什么是逆矩阵？"},
                   {"role": "assistant", "content": "矩阵 A 的逆记为 A^{-1}。"}]
        self.embedder.encode.return_value = np.array([[1, 0]], dtype=np.float32)
        def ask_json(system, context, validate):
            self.assertEqual(context["conversation_history"], history)
            if "max_learning_needs" in context:
                return validate({"learning_needs": ["求逆矩阵的方法"]})
            return validate({"answer": "可以使用初等行变换。", "recommendations": []})
        self.client.ask_json.side_effect = ask_json
        self.assistant.ask("怎么求它？", history=history)
        self.assertEqual(self.client.ask_json.call_count, 2)

    def test_llm_repairs_bad_json_and_rejects_repeated_bad_output(self):
        client = ChatClient(self.settings)
        client._complete = Mock(side_effect=["not json", '{"ok":true}'])
        self.assertEqual(client.ask_json("JSON", {}, lambda x: x), {"ok": True})
        client._complete = Mock(return_value="[]")
        with self.assertRaises(ModelError):
            client.ask_json("JSON", {}, lambda x: x)

    def test_plan_requires_nonempty_bounded_needs(self):
        for needs in ([], [""], ["需求"] * 0, [str(i) for i in range(6)]):
            with self.assertRaises(ValueError):
                self.assistant._validate_plan({"learning_needs": needs})

    def test_network_error_keeps_tls_cause_without_exposing_secret(self):
        client = ChatClient(self.settings)
        client.opener.open = Mock(side_effect=URLError(ssl.SSLEOFError(8, self.settings.api_key)))
        with patch("mycode.llm.time.sleep"), self.assertRaises(ModelError) as error:
            client._complete([])
        self.assertIn("TLS", str(error.exception))
        self.assertIn("SSLEOFError", str(error.exception))
        self.assertNotIn(self.settings.api_key, str(error.exception))
        self.assertEqual(client.opener.open.call_count, 3)

    def test_certificate_failure_is_explicit_and_not_retried(self):
        client = ChatClient(self.settings)
        client.opener.open = Mock(side_effect=URLError(ssl.SSLCertVerificationError(1, "invalid cert")))
        with self.assertRaisesRegex(ModelError, "证书验证失败"):
            client._complete([])
        self.assertEqual(client.opener.open.call_count, 1)

    def test_timeout_and_dns_diagnostics(self):
        client = ChatClient(self.settings)
        for exception, message in [(TimeoutError(), "超时"),
                                   (socket.gaierror(-2, "unknown host"), "域名解析失败")]:
            self.assertIn(message, str(client._network_error(URLError(exception))))

    def test_direct_connection_disables_inherited_proxy(self):
        with patch("mycode.llm.build_opener") as factory:
            ChatClient(replace(self.settings, use_system_proxy=False))
        self.assertEqual(factory.call_args.args[0].proxies, {})

    def test_error_identifies_pipeline_stage(self):
        self.client.ask_json.side_effect = ModelError("测试连接失败")
        with self.assertRaisesRegex(ModelError, "需求分解阶段失败"):
            self.assistant.ask("如何求逆矩阵？")
        self.embedder.encode.return_value = np.array([[1, 0]], dtype=np.float32)
        self.client.ask_json.side_effect = [
            {"learning_needs": ["求逆矩阵"]},
            ModelError("测试连接失败"),
        ]
        with self.assertRaisesRegex(ModelError, "汇总回答阶段失败"):
            self.assistant.ask("如何求逆矩阵？")


if __name__ == "__main__":
    unittest.main()
