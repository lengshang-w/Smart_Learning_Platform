"""Qwen3 Embedding：官方 last-token pooling + L2 归一化。"""
import hashlib
import json
import os
import sys
from pathlib import Path

import numpy as np

from .resources import embedding_text


def download_model(settings, force=False):
    # 在导入 Hub 之前配置 endpoint；所有模型文件落在 mycode/models 下。
    os.environ["HF_ENDPOINT"] = settings.hf_endpoint
    hub_cache = Path(settings.cache_dir) / "huggingface"
    os.environ["HF_HOME"] = str(hub_cache)
    os.environ["HF_HUB_CACHE"] = str(hub_cache / "hub")
    os.environ["HF_XET_CACHE"] = str(hub_cache / "xet")
    os.environ["HF_HUB_DISABLE_XET"] = "0" if settings.hf_use_xet else "1"
    os.environ["HF_HUB_DOWNLOAD_TIMEOUT"] = str(settings.hf_download_timeout)
    from huggingface_hub import snapshot_download

    model_dir = Path(settings.model_dir)
    marker = model_dir / "download_complete.json"
    identity = {"model_id": settings.model_id, "revision": settings.model_revision}
    weights = model_dir / "model.safetensors"
    complete_weights = False
    if weights.is_file():
        from safetensors import safe_open, SafetensorError
        try:
            with safe_open(str(weights), framework="numpy") as tensors:
                complete_weights = bool(tensors.keys())
        except (OSError, SafetensorError):
            pass
    if not force and marker.exists() and complete_weights:
        try:
            if json.loads(marker.read_text(encoding="utf-8")) == identity:
                return model_dir
        except (ValueError, OSError):
            pass
    model_dir.mkdir(parents=True, exist_ok=True)
    snapshot_download(
        repo_id=settings.model_id, revision=settings.model_revision, local_dir=str(model_dir),
        cache_dir=str(hub_cache / "hub"),
        allow_patterns=["*.json", "*.safetensors", "*.txt", "*.model", "merges.txt", "vocab.json"],
        force_download=force or (weights.exists() and not complete_weights),
    )
    marker.write_text(json.dumps(identity), encoding="utf-8")
    return model_dir


class QwenEmbedder:
    def __init__(self, settings):
        self.settings = settings
        self.model = None
        self.tokenizer = None

    def _load(self):
        if self.model is not None:
            return
        model_path = download_model(self.settings)
        import torch
        from transformers import AutoModel, AutoTokenizer
        device = self.settings.device
        if device == "auto":
            device = "cuda" if torch.cuda.is_available() else "cpu"
        self.tokenizer = AutoTokenizer.from_pretrained(model_path, padding_side="left", local_files_only=True)
        self.model = AutoModel.from_pretrained(model_path, local_files_only=True).to(device).eval()

    def encode(self, texts, query=False, instruction=None):
        import torch
        import torch.nn.functional as F

        self._load()
        if query:
            texts = [f"Instruct: {(instruction or self.settings.query_instruction)}\nQuery: {text}" for text in texts]
        vectors = []
        for start in range(0, len(texts), self.settings.batch_size):
            batch = self.tokenizer(texts[start:start + self.settings.batch_size], padding=True,
                                   truncation=False, return_tensors="pt")
            if batch["input_ids"].shape[1] > self.settings.max_length:
                raise ValueError("嵌入文本超过 max_length，请拆分资源或增大 config.py 中的限制")
            batch = {key: value.to(self.model.device) for key, value in batch.items()}
            with torch.inference_mode():
                # 左侧补齐，因此每条输入的最后一个位置都是最后一个有效 token。
                hidden = self.model(**batch).last_hidden_state[:, -1]
                vectors.append(F.normalize(hidden.float(), p=2, dim=1).cpu().numpy())
            if len(texts) > self.settings.batch_size:
                print(f"向量生成：{min(start + self.settings.batch_size, len(texts))}/{len(texts)}", file=sys.stderr)
        return np.concatenate(vectors, axis=0).astype(np.float32)


def resource_vectors(resources, embedder, settings, rebuild=False):
    """缓存资源向量矩阵和文本，查询时全量遍历。"""
    texts = [embedding_text(resource) for resource in resources]
    identity = {
        "resources": resources, "model": settings.model_id, "revision": settings.model_revision,
        "max_length": settings.max_length, "format": "five-fields-last-token-l2-v1",
    }
    fingerprint = hashlib.sha256(json.dumps(identity, ensure_ascii=False, sort_keys=True).encode()).hexdigest()
    cache_dir = Path(settings.cache_dir)
    cache_path = cache_dir / f"resources-{fingerprint}.npz"
    if not rebuild and cache_path.exists():
        try:
            with np.load(cache_path, allow_pickle=False) as cached:
                vectors = cached["vectors"]
            if (vectors.ndim == 2 and vectors.shape[0] == len(resources) and vectors.shape[1] > 0
                    and np.isfinite(vectors).all()
                    and np.allclose(np.linalg.norm(vectors, axis=1), 1, atol=1e-4)):
                return vectors
        except (ValueError, OSError, KeyError):
            pass  # 损坏缓存重新生成
    vectors = embedder.encode(texts)
    cache_dir.mkdir(parents=True, exist_ok=True)
    temporary = cache_path.with_suffix(".tmp")
    with temporary.open("wb") as stream:
        np.savez_compressed(stream, vectors=vectors)
    temporary.replace(cache_path)
    # 用于人工检查嵌入输入，不包含学生问题、检索过程或密钥。
    (cache_dir / "embedding_texts.json").write_text(json.dumps([
        {"segment_id": resource["segment_id"], "text": text}
        for resource, text in zip(resources, texts)
    ], ensure_ascii=False, indent=2), encoding="utf-8")
    return vectors
