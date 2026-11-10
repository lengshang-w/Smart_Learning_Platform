"""集中配置：可直接修改，也可用同名环境变量覆盖密钥和服务地址。"""
import os
from dataclasses import dataclass
from pathlib import Path

ROOT = Path(__file__).resolve().parent

# 配置模板不含密钥；复制为 config.py 后填写，或设置环境变量。
API_KEY = os.getenv("DASHSCOPE_API_KEY", "")
# 使用百炼控制台显示的北京业务空间专属 OpenAI 兼容地址。
BASE_URL = os.getenv("DASHSCOPE_BASE_URL", "https://llm-058opqnqzsxkbyq3.cn-beijing.maas.aliyuncs.com/compatible-mode/v1")
CHAT_MODEL = "qwen3.8-flash"

@dataclass(frozen=True)
class Settings:
    api_key: str = API_KEY
    base_url: str = BASE_URL
    chat_model: str = CHAT_MODEL
    knowledge_path: Path = ROOT / "knowledge_base" / "knowledge.txt"
    rag_log_path: Path = ROOT / "RAG.log"
    vision_model: str = CHAT_MODEL
    knowledge_workers: int = 4  # 图片/公式预处理并发数，可设为 1
    knowledge_top_k: int = 1
    knowledge_min_score: float = 0.4
    max_knowledge_candidates: int = 15
    resource_path: Path = ROOT / "published_video.example.json"
    model_id: str = "Qwen/Qwen3-Embedding-0.6B"
    model_revision: str = "main"
    model_dir: Path = ROOT / "models" / "Qwen3-Embedding-0.6B"
    cache_dir: Path = ROOT / "cache"
    # Hugging Face 默认下载；也支持在此填写可访问的兼容 Hub 地址。
    hf_endpoint: str = "https://huggingface.co"
    hf_use_xet: bool = False  # 默认 HTTP 下载，避免 Xet 额外域名导致连接阻塞
    hf_download_timeout: int = 60
    device: str = "auto"  # auto / cpu / cuda
    batch_size: int = 4
    max_length: int = 4096  # 超长文本明确报错，不静默截断
    top_k: int = 1 # 每个学习需求分别检索
    min_score: float = 0.45  # 余弦相似度；需用真实学生问题标定
    max_needs: int = 5
    max_candidates: int = 15
    max_recommendations: int = 10
    timeout_seconds: float = 90
    use_system_proxy: bool = True  # 沿用系统代理；网络排查时可改为 False 直接连接
    max_output_tokens: int = 4096
    query_instruction: str = (
        "Given a student's learning need, retrieve relevant educational video segments "
        "that explain the requested knowledge and match the desired teaching style."
    )

    def validate(self):
        for name in ("batch_size", "max_length", "top_k", "max_needs", "max_candidates",
                     "max_recommendations", "max_output_tokens"):
            if getattr(self, name) < 1:
                raise ValueError(f"config.py 中 {name} 必须大于 0")
        for name in ("knowledge_workers", "knowledge_top_k", "max_knowledge_candidates"):
            if getattr(self, name) < 1:
                raise ValueError(f"{name} 必须大于 0")
        if self.max_knowledge_candidates < self.max_needs:
            raise ValueError("max_knowledge_candidates 必须不小于 max_needs")
        if not -1 <= self.knowledge_min_score <= 1:
            raise ValueError("knowledge_min_score 必须在 [-1, 1] 内")
        if not -1 <= self.min_score <= 1:
            raise ValueError("min_score 必须在 [-1, 1] 内")
        if self.max_candidates < self.max_needs:
            raise ValueError("max_candidates 必须不小于 max_needs，以保留各需求的候选")
        if self.timeout_seconds <= 0:
            raise ValueError("timeout_seconds 必须大于 0")
        if not 1 <= self.max_length <= 32768:
            raise ValueError("max_length 必须在 1 至 32768 之间（模型上下文上限）")
