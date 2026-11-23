"""知识库构建入口：python mycode/construct.py。"""
import argparse
from dataclasses import replace
from pathlib import Path
import sys

if __package__ in (None, ""):
    sys.path.insert(0, str(Path(__file__).resolve().parent.parent))

ROOT = Path(__file__).resolve().parent


def main(argv=None):
    for stream in (sys.stdout, sys.stderr):
        if hasattr(stream, "reconfigure"):
            stream.reconfigure(encoding="utf-8")
    parser = argparse.ArgumentParser(description="PDF 解析 → 带来源提炼 → 合并并保留来源 → 分配知识点 → knowledge.txt")
    parser.add_argument("--input", nargs="+", type=Path, help="一个或多个 PDF / PDF 目录；默认本目录的 PDF")
    parser.add_argument("--output-dir", type=Path, default=ROOT / "knowledge_base")
    parser.add_argument("--stage", choices=("all", "parse", "draft", "refine", "label"), default="all")
    parser.add_argument("--pages", default="", help="PDF 物理页码，从 1 开始，如 7-20；默认全书")
    parser.add_argument("--ocr-mode", choices=("auto", "txt", "ocr"), default="auto")
    parser.add_argument("--batch-chars", type=int, default=6000, help="每批正文字符上限，默认 6000")
    parser.add_argument("--max-output-tokens", type=int, help="覆盖现有配置的单次模型输出限制")
    parser.add_argument("--rebuild", action="store_true", help="忽略当前阶段的缓存")
    args = parser.parse_args(argv)
    if args.batch_chars < 1000:
        parser.error("--batch-chars 至少为 1000")
    if args.max_output_tokens is not None and args.max_output_tokens < 512:
        parser.error("--max-output-tokens 至少为 512")
    try:
        from mycode.knowledge import build_parsed, build_draft, refine_draft, label_knowledge
        out = args.output_dir.resolve()
        if args.stage in ("all", "parse"):
            paths = args.input or [ROOT]
            pdfs = sorted({p.resolve() for path in paths for p in
                           (sorted(path.glob("*.pdf")) if path.is_dir() else [path])})
            if not pdfs or any(not p.is_file() or p.suffix.lower() != ".pdf" for p in pdfs):
                raise ValueError("输入必须是存在的 PDF 文件或含 PDF 的目录")
            build_parsed(pdfs, out, args.pages, args.ocr_mode, args.rebuild)
        if args.stage != "parse":
            from mycode.config import Settings
            from mycode.llm import ChatClient
            settings = Settings()
            if args.max_output_tokens is not None:
                settings = replace(settings, max_output_tokens=args.max_output_tokens)
            settings.validate()
            client = ChatClient(settings)
            # 模型标识参与缓存；凭证不写入任何文件。
            identity = {"model": settings.chat_model, "base_url": settings.base_url,
                        "max_output_tokens": settings.max_output_tokens}
            if args.stage in ("all", "draft"):
                build_draft(out, client, identity, args.batch_chars, args.rebuild)
            if args.stage in ("all", "refine"):
                refine_draft(out, client, identity, args.batch_chars, args.rebuild)
            if args.stage in ("all", "label"):
                label_knowledge(out, client, identity, args.batch_chars, args.rebuild)
        print(f"阶段 {args.stage} 完成：{out}")
        return 0
    except ImportError as exc:
        print(f"缺少依赖 {exc.name}；请安装：python -m pip install -r mycode/requirements-construct.txt", file=sys.stderr)
    except (ValueError, RuntimeError, OSError) as exc:
        print(f"构建失败：{exc}", file=sys.stderr)
    except KeyboardInterrupt:
        print("已中断。已完成的解析/模型批次会在下次运行时复用。", file=sys.stderr)
    return 1


if __name__ == "__main__":
    raise SystemExit(main())
