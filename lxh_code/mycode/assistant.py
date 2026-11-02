"""分解需求、穷举向量检索、去重汇总、生成有来源的资源推荐。"""
import numpy as np

from .prompts import ANSWER_PROMPT, PLAN_PROMPT
from .llm import ModelError
from .resources import public_resource


class LearningAssistant:
    def __init__(self, resources, vectors, embedder, client, settings):
        self.resources = resources
        self.vectors = vectors
        self.embedder = embedder
        self.client = client
        self.settings = settings

    def _validate_plan(self, plan):
        values = plan.get("learning_needs")
        if not isinstance(values, list) or not all(isinstance(x, str) and x.strip() for x in values):
            raise ValueError("learning_needs 必须为字符串数组")
        needs = list(dict.fromkeys(x.strip() for x in values))
        if not 1 <= len(needs) <= self.settings.max_needs:
            raise ValueError(f"learning_needs 必须为 1 至 {self.settings.max_needs} 个需求")
        return {"learning_needs": needs}

    def retrieve(self, needs):
        # 查询批量嵌入，但每个需求独立遍历全部资源并取 Top-K。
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

    def _validate_answer(self, result, candidates):
        answer = result.get("answer")
        recommendations = result.get("recommendations")
        if not isinstance(answer, str) or not answer.strip():
            raise ValueError("answer 必须是非空字符串")
        if not isinstance(recommendations, list) or len(recommendations) > self.settings.max_recommendations:
            raise ValueError(f"recommendations 必须是最多 {self.settings.max_recommendations} 项的数组")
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

    def ask(self, question, history=None):
        if not question.strip():
            raise ValueError("学生问题不能为空")
        context = {"question": question}
        if history:
            context["conversation_history"] = history
        try:
            plan = self.client.ask_json(PLAN_PROMPT, {
                **context, "max_learning_needs": self.settings.max_needs,
            }, self._validate_plan)
        except ModelError as exc:
            raise ModelError(f"需求分解阶段失败：{exc}") from None
        candidates = self.retrieve(plan["learning_needs"])
        try:
            result = self.client.ask_json(ANSWER_PROMPT, {
                **context, **plan, "resource_candidates": candidates,
                "max_recommendations": self.settings.max_recommendations,
            }, lambda response: self._validate_answer(response, candidates))
        except ModelError as exc:
            raise ModelError(f"汇总回答阶段失败：{exc}") from None
        # 不写 RAG.log，也不持久化学生问题及检索过程。
        return {"question": question, **result}
