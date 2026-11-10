"""双库共用的全量遍历余弦检索。"""
import numpy as np


class VectorIndex:
    def __init__(self, vectors, settings=None):
        self.vectors = np.asarray(vectors, dtype=np.float32)
        if (self.vectors.ndim != 2 or not self.vectors.shape[0]
                or not np.isfinite(self.vectors).all()):
            raise ValueError("检索需要非空有限向量矩阵")

    def search(self, queries, top_k, threshold):
        queries = np.asarray(queries, dtype=np.float32)
        if queries.ndim != 2 or queries.shape[1] != self.vectors.shape[1]:
            raise ValueError("查询与库向量维度不一致，请使用 --rebuild 重建缓存")
        if not np.isfinite(queries).all():
            raise ValueError("查询向量存在非有限值")
        count = min(top_k, len(self.vectors))
        rows = []
        scores = queries @ self.vectors.T
        for row in scores:
            indices = np.argsort(-row, kind="stable")[:count]
            rows.append([(int(i), float(row[i])) for i in indices if row[i] >= threshold])
        return rows


def retrieve_groups(queries, items, index, embedder, top_k, threshold, limit, id_key, instruction=None):
    kwargs = {"instruction": instruction} if instruction else {}
    rows = index.search(embedder.encode(queries, query=True, **kwargs), top_k, threshold)
    merged, firsts, groups = {}, [], []
    for query, row in zip(queries, rows):
        hits = []
        for position, score in row:
            item = items[position]
            key = item[id_key]
            hit = merged.setdefault(key, {**item, "score": score, "matched_queries": []})
            hit["score"] = max(hit["score"], score)
            hit["matched_queries"].append({"query": query, "score": score})
            hits.append({id_key: key, "score": score})
        groups.append({"query": query, "hits": hits})
        if hits:
            firsts.append(hits[0][id_key])
    selected = list(dict.fromkeys(firsts))
    selected += [key for key in sorted(merged, key=lambda key: -merged[key]["score"]) if key not in selected]
    return [merged[key] for key in selected[:limit]], groups
