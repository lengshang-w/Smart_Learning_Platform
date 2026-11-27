"""拆分子问题、双库全量遍历检索、生成回答与资源推荐，记录 JSONL 日志。"""
import numpy as np
import json
import re
import threading
from pathlib import Path
from datetime import datetime, timezone
from uuid import uuid4

from .retrieval import VectorIndex, retrieve_groups, retrieve_knowledge

_LOG_LOCK = threading.Lock()

from .prompts import ANSWER_PROMPT, PLAN_PROMPT, KNOWLEDGE_PLAN_PROMPT
from .llm import ModelError
from .resources import public_resource
from .vocabulary import load_candidates


class LearningAssistant:
    def __init__(self, resources, vectors, embedder, client, settings, knowledge=None, knowledge_vectors=None,
                 *, knowledge_candidates=None):
        self.resources = resources
        self.vectors = vectors
        self.embedder = embedder
        self.client = client
        self.settings = settings
        self.knowledge = knowledge
        self.candidate_provider = load_candidates if knowledge_candidates is None else None
        self.knowledge_candidates = knowledge_candidates or []
        self.resource_index = None
        self.knowledge_index = None
        if knowledge is not None:
            self.resource_index = VectorIndex(vectors, settings)
            self.knowledge_index = VectorIndex(knowledge_vectors, settings)

    def _validate_plan(self, plan):
        values = plan.get("learning_needs")
        if not isinstance(values, list) or not all(isinstance(x, str) and x.strip() for x in values):
            raise ValueError("learning_needs 必须为字符串数组")
        needs = list(dict.fromkeys(x.strip() for x in values))
        if not 1 <= len(needs) <= self.settings.max_needs:
            raise ValueError(f"learning_needs 必须为 1 至 {self.settings.max_needs} 个需求")
        result = {"learning_needs": needs}
        if self.knowledge is not None:
            points = plan.get("knowledge_points")
            if (not isinstance(points, list) or not 1 <= len(points) <= self.settings.max_needs
                    or not all(isinstance(p, str) and p.strip() for p in points)):
                raise ValueError("knowledge_points 必须为有界非空字符串数组")
            result["knowledge_points"] = list(dict.fromkeys(p.strip() for p in points))
            self._check_points(result['knowledge_points'])
        return result

    def retrieve(self, needs):
        if self.resource_index is not None:
            hits, self.resource_groups = retrieve_groups(needs,
                [public_resource(r) for r in self.resources], self.resource_index, self.embedder,
                self.settings.top_k, self.settings.min_score, self.settings.max_candidates, "segment_id")
            return hits
        # 兼容资源库单独调用。
        queries = self.embedder.encode(needs, query=True)
        if queries.shape[1] != self.vectors.shape[1]:
            raise ValueError("查询与资源向量维度不一致，请使用 --rebuild 重建缓存")
        scores = queries @ self.vectors.T  # 已归一化，内积就是余弦相似度
        per_need, merged = [], {}
        for need, row in zip(needs, scores):
            indices = np.argsort(-row, kind="stable")[:self.settings.top_k]
            hits = []
            for index in indices:
                score = float(row[index])
                if score < self.settings.min_score:
                    continue
                resource = self.resources[int(index)]
                segment_id = resource["segment_id"]
                hit = merged.setdefault(segment_id, {
                    **public_resource(resource), "score": score, "matched_needs": [],
                })
                hit["score"] = max(hit["score"], score)
                hit["matched_needs"].append({"need": need, "score": score})
                hits.append(segment_id)
            per_need.append(hits)
        # 先各取第一名，保证多个需求都有机会进入最终上下文，再按相似度补齐。
        selected = list(dict.fromkeys(hits[0] for hits in per_need if hits))
        for segment_id in sorted(merged, key=lambda sid: -merged[sid]["score"]):
            if segment_id not in selected:
                selected.append(segment_id)
        return [merged[sid] for sid in selected[:self.settings.max_candidates]]

    def _validate_answer(self, result, candidates, knowledge_hits=None):
        answer = result.get("answer")
        recommendations = result.get("recommendations")
        if not isinstance(answer, str) or not answer.strip():
            raise ValueError("answer 必须是非空字符串")
        if not isinstance(recommendations, list) or len(recommendations) > self.settings.max_recommendations:
            raise ValueError(f"recommendations 必须是最多 {self.settings.max_recommendations} 项的数组")
        if knowledge_hits is not None:
            allowed = {item["knowledge_id"] for item in knowledge_hits}
            citation_pattern = r"\[(?:knowledge_id\s*[:：]\s*)?(k_[A-Za-z0-9_]+)\]"
            # 模型偶尔会输出 [knowledge_id: k_x]；不能让带标签或组合引用绕过 ID 校验。
            for citation in re.findall(r"\[[^\]\n]*\bk_[A-Za-z0-9_]+[^\]\n]*\]", answer):
                match = re.fullmatch(citation_pattern, citation)
                if match is None:
                    raise ValueError("知识引用须逐个使用 [k_实际ID] 格式")
                if match.group(1) not in allowed:
                    raise ValueError("回答引用的 knowledge_id 必须来自本轮知识命中")
            answer = re.sub(citation_pattern, lambda match: f"[{match.group(1)}]", answer)
            # PDF 与 title 从本轮证据回填，保证展示全部来源且不依赖模型抄写。
            cited = list(dict.fromkeys(re.findall(r"\[(k_[A-Za-z0-9_]+)\]", answer)))
            if knowledge_hits and not cited:
                raise ValueError('基于知识库的回答必须引用本轮 knowledge_id，以生成参考资料')
            evidence = {item["knowledge_id"]: item for item in knowledge_hits}
            references = []
            for key in cited:
                sources = evidence[key].get("sources", [])
                if sources:
                    references.append(f"[{key}] " + "；".join(
                        f"{source.get('filename', source['source'])} / {source['title']}"
                        + (f"（PDF 第 {source['pdf_page']} 页）" if 'pdf_page' in source else '')
                        for source in sources))
            if references:
                answer = answer.rstrip() + "\n\n参考资料：\n" + "\n".join(references)
        sources = {item["segment_id"]: item for item in candidates}
        checked, seen = [], set()
        for item in recommendations:
            if not isinstance(item, dict):
                raise ValueError("每条推荐必须为对象")
            sid = item.get("segment_id")
            if not isinstance(sid, str) or sid not in sources:
                raise ValueError("推荐的 segment_id 必须属于本轮候选资源")
            if sid in seen:
                raise ValueError("同一片段不可重复推荐")
            reason = item.get("reason")
            seen.add(sid)
            # 所有展示元数据回填原始 JSON；推荐原因为可选字段。
            recommendation = public_resource(sources[sid])
            if isinstance(reason, str) and reason.strip():
                recommendation["reason"] = reason.strip()
            checked.append(recommendation)
        return {"answer": answer.strip(), "recommendations": checked}

    def _validate_query_points(self, result):
        values = result.get("knowledge_points")
        if (not isinstance(values, list) or not 1 <= len(values) <= self.settings.max_needs
                or not all(isinstance(v, str) and v.strip() for v in values)):
            raise ValueError("knowledge_points 必须为有界非空字符串数组")
        points = list(dict.fromkeys(v.strip() for v in values))
        self._check_points(points)
        return points

    def _check_points(self, points):
        allowed = {p['name'] for p in self.knowledge_candidates}
        if any(point not in allowed for point in points):
            raise ValueError('knowledge_points 必须逐字选自 knowledge_candidates 中的正式名称')

    def ask(self, question, history=None):
        if not isinstance(question, str) or not question.strip():
            raise ValueError("学生问题不能为空")
        record = {"request_id": "req_" + uuid4().hex, "question": question,
                  "timestamp": datetime.now(timezone.utc).isoformat(),
                  "query_knowledge_points": [], "knowledge_hits": [], "knowledge_points": [],
                  "learning_needs": [], "resource_hits": [], "status": "started"}
        stage = "需求分解"
        context = {"question": question}
        if history:
            context["conversation_history"] = history
        try:
            if self.knowledge is not None:
                if self.candidate_provider:
                    self.knowledge_candidates = self.candidate_provider()
                context['knowledge_candidates'] = self.knowledge_candidates
                record['knowledge_candidate_ids'] = [p['point_id'] for p in self.knowledge_candidates]
                record['knowledge_retrieval'] = 'knowledge_point_only'
                stage = "知识点分解"
                query_points = self.client.ask_json(KNOWLEDGE_PLAN_PROMPT,
                    {**context, "max_knowledge_points": self.settings.max_needs}, self._validate_query_points)
                record["query_knowledge_points"] = query_points
                stage = "知识库检索"
                hits, groups = retrieve_knowledge(query_points, self.knowledge, self.knowledge_index,
                    self.embedder, self.settings.knowledge_top_k, self.settings.knowledge_min_score,
                    self.settings.max_knowledge_candidates)
                record.update(knowledge_hits=hits, knowledge_queries=groups)
                context.update(query_knowledge_points=query_points, knowledge_hits=hits)
            stage = "需求分解"
            plan = self.client.ask_json(PLAN_PROMPT, {
                **context, "max_learning_needs": self.settings.max_needs,
            }, self._validate_plan)
            record.update(plan)
            stage = "资源库检索"
            candidates = self.retrieve(plan["learning_needs"])
            record["resource_hits"] = []
            knowledge_positions = {item["knowledge_id"]: i for i, item in enumerate(self.knowledge or [])}
            resource_positions = {item["segment_id"]: i for i, item in enumerate(self.resources)}
            for hit in candidates:
                association = {"knowledge_id": None}
                if record["knowledge_hits"]:
                    # 同一嵌入空间中选最相近的本轮知识，关联分数与检索分数分别记录。
                    related = [(k["knowledge_id"], float(self.vectors[resource_positions[hit["segment_id"]]] @
                        self.knowledge_index.vectors[knowledge_positions[k["knowledge_id"]]]))
                        for k in record["knowledge_hits"]]
                    key, score = max(related, key=lambda pair: pair[1])
                    association = {"knowledge_id": key, "knowledge_match_score": score,
                                   "knowledge_link_method": "nearest_retrieved_knowledge"}
                record["resource_hits"].append({**hit, **association})
            if self.resource_index is not None:
                record["resource_queries"] = self.resource_groups
            stage = "汇总回答"
            result = self.client.ask_json(ANSWER_PROMPT, {
                **context, **plan, "resource_candidates": candidates,
                "max_recommendations": self.settings.max_recommendations,
            }, lambda response: self._validate_answer(response, candidates, context.get("knowledge_hits")))
            record.update(status="success", answer=result["answer"], recommendations=result["recommendations"])
            return {"question": question, **result}
        except Exception as exc:
            record.update(status="error", stage=stage, error_type=type(exc).__name__)
            if isinstance(exc, ModelError):
                raise ModelError(f"{stage}阶段失败：{exc}") from None
            raise
        finally:
            path = Path(self.settings.rag_log_path)
            path.parent.mkdir(parents=True, exist_ok=True)
            with _LOG_LOCK, path.open("a", encoding="utf-8") as stream:
                stream.write(json.dumps(record, ensure_ascii=False, allow_nan=False) + "\n")
