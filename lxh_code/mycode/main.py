"""从项目根目录运行：python mycode/main.py。"""
import argparse
import json
from dataclasses import replace
from pathlib import Path
import sys

if __package__ in (None, ""):
    sys.path.insert(0, str(Path(__file__).resolve().parent.parent))

from mycode.config import Settings


def main(argv=None):
    # Windows 控制台及重定向均统一 UTF-8，便于中文 JSON 被后续程序读取。
    for stream in (sys.stdout, sys.stderr):
        if hasattr(stream, "reconfigure"):
            stream.reconfigure(encoding="utf-8")
    parser = argparse.ArgumentParser(description="智能学习助手：双库向量化、全量遍历检索、Qwen 回答与 RAG 日志")
    parser.add_argument("--question", "-q", help="单次提问；不传则进入交互模式")
    parser.add_argument("--resources", type=Path, help="指定另一个资源 JSON 文件")
    parser.add_argument("--knowledge", type=Path, help="指定已构建的 knowledge.txt")
    parser.add_argument("--download-only", action="store_true", help="仅下载 Embedding 模型")
    parser.add_argument("--embed-only", action="store_true", help="构造双库向量缓存；首次知识预处理会调用大模型")
    parser.add_argument("--check-api", action="store_true", help="仅测试百炼接口，不加载 Embedding 模型")
    parser.add_argument("--rebuild", action="store_true", help="强制重建双库向量与知识预处理缓存")
    parser.add_argument("--output", type=Path, help="单次问答时将最终结果另存为 JSON（可选）")
    parser.add_argument("--web", action="store_true", help="启动网页聊天界面")
    parser.add_argument("--port", type=int, default=8000, help="网页服务端口，默认 8000")
    args = parser.parse_args(argv)
    if args.web and (args.question or args.output or args.download_only or args.embed_only or args.check_api):
        parser.error("--web 不能与单次提问、输出或分步检查参数同时使用")
    if not 1 <= args.port <= 65535:
        parser.error("--port 必须为 1 至 65535")
    if args.output and not args.question:
        parser.error("--output 需要配合 --question")
    settings = Settings()
    if args.resources:
        settings = replace(settings, resource_path=args.resources.resolve())
    if args.knowledge:
        settings = replace(settings, knowledge_path=args.knowledge.resolve())
    try:
        settings.validate()
        if args.check_api:
            from mycode.llm import ChatClient
            # 一次很短的真实请求，同时验证网络、密钥和模型权限。
            probe_settings = replace(settings, max_output_tokens=32)
            def validate_probe(result):
                if result.get("ok") is not True:
                    raise ValueError("ok 必须为 true")
                return result
            ChatClient(probe_settings).ask_json(
                "Return JSON only.", {"task": "Reply with a JSON object containing ok: true."},
                validate_probe,
            )
            print("百炼接口测试成功：网络、API Key 和模型调用正常。")
            return 0
        from mycode.embedding import QwenEmbedder, download_model, resource_vectors
        if args.download_only:
            print(f"模型下载完成：{download_model(settings)}", file=sys.stderr)
            return 0
        from mycode.resources import load_resources
        from mycode.llm import ChatClient
        resources = load_resources(settings.resource_path)
        client = ChatClient(settings)
        print(f"已读取 {len(resources)} 个资源片段，正在准备向量……", file=sys.stderr)
        embedder = QwenEmbedder(settings)
        vectors = resource_vectors(resources, embedder, settings, rebuild=args.rebuild)
        from mycode.knowledge_rag import load_knowledge, prepare_knowledge
        knowledge = load_knowledge(settings.knowledge_path)
        print(f"已读取 {len(knowledge)} 个知识段，准备图片与公式说明（首次会调用模型）……", file=sys.stderr)
        vision_client = ChatClient(replace(settings, chat_model=settings.vision_model))
        knowledge_vectors = prepare_knowledge(knowledge, embedder, client, vision_client, settings, rebuild=args.rebuild)
        print(f"双库向量就绪：资源 {vectors.shape}，知识 {knowledge_vectors.shape}；检索使用全量遍历。", file=sys.stderr)
        from mycode.assistant import LearningAssistant
        assistant = LearningAssistant(resources, vectors, embedder, client, settings, knowledge, knowledge_vectors)
        if args.embed_only:
            return 0
        if args.web:
            from mycode.web import serve
            serve(assistant, port=args.port)
            return 0
        if args.question:
            result = assistant.ask(args.question)
            serialized = json.dumps(result, ensure_ascii=False, indent=2)
            print(serialized)
            if args.output:
                args.output.parent.mkdir(parents=True, exist_ok=True)
                args.output.write_text(serialized + "\n", encoding="utf-8")
            return 0
        print("请输入学生问题，输入 exit / quit / 退出 结束。", file=sys.stderr)
        while True:
            try:
                question = input("\n学生问题> ").strip()
            except EOFError:
                break
            if question.lower() in ("exit", "quit", "退出"):
                break
            if not question:
                continue
            try:
                result = assistant.ask(question)
                print(json.dumps(result, ensure_ascii=False, indent=2))
            except (ValueError, RuntimeError) as exc:
                print(f"本次提问失败：{exc}", file=sys.stderr)
        return 0
    except ImportError as exc:
        print(f"缺少依赖 {exc.name}，请安装 mycode/requirements.txt 或使用 environment.yml 创建环境", file=sys.stderr)
        return 1
    except (ValueError, OSError, RuntimeError) as exc:
        print(f"运行失败：{exc}", file=sys.stderr)
        return 1


if __name__ == "__main__":
    raise SystemExit(main())
