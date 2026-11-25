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


def retrieve_knowledge(queries, items, index, embedder, top_k, threshold, limit):
    """Top-K/总量限制针对不同知识点，选中后展开该知识点下的全部知识段。"""
    vectors = embedder.encode(queries, query=True,
        instruction="Given an educational knowledge point, retrieve matching educational knowledge points.")
    by_point, positions = {}, []
    for position, item in enumerate(items):
        point = item.get('knowledge_point_id', item['knowledge_point'])
        if point not in by_point:
            positions.append(position)
        by_point.setdefault(point, []).append(item)
    # Search one vector per formal point, then expand every paragraph of a hit.
    # Paragraph bodies never participate in the similarity calculation.
    point_keys = list(by_point)
    point_index = VectorIndex(index.vectors[positions])
    rows = point_index.search(vectors, len(point_keys), threshold)
    merged, firsts, groups = {}, [], []
    for query, row in zip(queries, rows):
        exact = [(i, 1.0) for i, point in enumerate(point_keys)
                 if by_point[point][0]['knowledge_point'] == query]
        if exact:
            row = exact
        points = {}
        for position, score in row:
            point = point_keys[position]
            if point not in points and len(points) < top_k:
                points[point] = score
        hits = []
        for point, score in points.items():
            entry = merged.setdefault(point, {"score": score, "matched_queries": []})
            entry["score"] = max(entry["score"], score)
            entry["matched_queries"].append({"query": query, "score": score})
            hits.extend({"knowledge_id": item["knowledge_id"], "knowledge_point": item['knowledge_point'], "score": score}
                        for item in by_point[point])
        groups.append({"query": query, "hits": hits})
        if points:
            firsts.append(next(iter(points)))
    selected = list(dict.fromkeys(firsts))
    selected += [point for point in sorted(merged, key=lambda point: -merged[point]["score"])
                 if point not in selected]
    return [{**item, **merged[point]} for point in selected[:limit] for item in by_point[point]], groups
