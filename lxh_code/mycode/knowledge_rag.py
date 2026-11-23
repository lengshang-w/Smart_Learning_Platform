"""读取知识点、正文与来源；只编码知识点，不生成图片或公式说明。"""
import json
from pathlib import Path

import numpy as np

from .knowledge import atomic_write, digest, parse_paragraphs


def load_knowledge(path):
    paragraphs = parse_paragraphs(Path(path).read_text(encoding="utf-8-sig"), require_point=True)
    items, seen = [], set()
    for paragraph in paragraphs:
        key = digest(paragraph)
        if key in seen:
            continue
        seen.add(key)
        items.append({"knowledge_id": "k_" + key[:16], **paragraph})
    if not items:
        raise ValueError("knowledge.txt 没有知识段，请先运行 construct.py")
    return items


def prepare_knowledge(items, embedder, settings, rebuild=False):
    """同名知识点只编码一次，再映射回各知识段，保持现有检索接口。"""
    texts = []
    for item in items:
        point = item.get("knowledge_point")
        if not isinstance(point, str) or not point.strip():
            raise ValueError("知识段缺少 knowledge_point，请重新执行知识库 label 阶段")
        # 即使调用方传入旧缓存对象，也不把历史生成说明送入回答上下文。
        for field in ("semantic_text", "image_descriptions", "formula_description"):
            item.pop(field, None)
        item["embedding_text"] = point
        texts.append(point)
    if not texts:
        raise ValueError("知识库为空，无法生成知识点向量")
    points = list(dict.fromkeys(texts))
    identity = {"texts": points, "model": settings.model_id, "revision": settings.model_revision,
                "max_length": settings.max_length, "format": "knowledge-point-only-last-token-l2-v3"}
    Path(settings.cache_dir).mkdir(parents=True, exist_ok=True)
    path = Path(settings.cache_dir) / ("knowledge-" + digest(identity) + ".npz")
    vectors = None
    if path.exists() and not rebuild:
        try:
            with np.load(path, allow_pickle=False) as data:
                candidate = data["vectors"]
            if (candidate.ndim == 2 and candidate.shape[0] == len(points) and candidate.shape[1] > 0
                    and np.isfinite(candidate).all()
                    and np.allclose(np.linalg.norm(candidate, axis=1), 1, atol=1e-4)):
                vectors = candidate
        except (ValueError, OSError, KeyError):
            pass
    if vectors is None:
        vectors = embedder.encode(points)
        temporary = path.with_suffix(".tmp")
        with temporary.open("wb") as stream:
            np.savez_compressed(stream, vectors=vectors)
        temporary.replace(path)
    atomic_write(Path(settings.cache_dir) / "knowledge_embedding_texts.json",
                 json.dumps(items, ensure_ascii=False, indent=2))
    positions = {point: index for index, point in enumerate(points)}
    return vectors[[positions[point] for point in texts]]
