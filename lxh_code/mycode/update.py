"""增量更新教材知识库：在本目录执行 python update.py。"""
import argparse
from dataclasses import replace
from datetime import datetime, timezone
import hashlib
import os
from pathlib import Path
import shutil
import sys
from uuid import uuid4

if __package__ in (None, ""):
    sys.path.insert(0, str(Path(__file__).resolve().parent.parent))
    __package__ = "mycode"

from filelock import FileLock, Timeout

from .knowledge import (VERSION, IMAGE_RE, atomic_write, digest, paragraphs_text,
                              parse_paragraphs, read_json, write_json)
from .knowledge_rag import load_knowledge, prepare_knowledge
from .vocabulary import load_candidates, assign_point, is_canonical

ROOT = Path(__file__).resolve().parent
STATE_VERSION = 2
LABEL_POLICY = 'canonical-table-points-v1'


def pdf_hash(pdf):
    with pdf.open("rb") as stream:
        return hashlib.file_digest(stream, "sha256").hexdigest()


def state_path(pdf):
    return pdf.with_name(pdf.name + ".knowledge.json")


def build_pdf(pdf, out, settings, batch_chars=6000, ocr_mode="auto", *, candidates=None,
              existing_paragraphs=None):
    """每个 PDF 独立构建并缓存；失败重试不改写现有完整知识库。"""
    from .knowledge import build_parsed, build_draft, refine_draft, label_knowledge
    from .llm import ChatClient

    candidates = load_candidates() if candidates is None else candidates
    identity = {"model": settings.chat_model, "base_url": settings.base_url,
                "max_output_tokens": settings.max_output_tokens}
    build_id = digest({"pdf": pdf_hash(pdf), "name": pdf.name, "version": VERSION,
                       "identity": identity, "batch_chars": batch_chars, "ocr_mode": ocr_mode,
                       "label_policy": LABEL_POLICY, "candidates": candidates,
                       "existing_paragraphs": existing_paragraphs})
    marker = out / "update_complete.json"
    if not marker.exists() or read_json(marker).get("build_id") != build_id:
        client = ChatClient(settings)
        if existing_paragraphs:
            # Byte-identical archived PDFs already have complete extracted text.
            # Re-label that text under the new policy without another OCR pass.
            atomic_write(out / 'refined.txt', paragraphs_text(existing_paragraphs))
        else:
            build_parsed([pdf], out, ocr_mode=ocr_mode)
            build_draft(out, client, identity, batch_chars)
            refine_draft(out, client, identity, batch_chars)
        label_knowledge(out, client, identity, batch_chars, candidates=candidates)
        # 验证完成后才缓存整份文档的完成状态。
        load_knowledge(out / "knowledge.txt")
        write_json(marker, {"build_id": build_id})
    return parse_paragraphs((out / "knowledge.txt").read_text(encoding="utf-8-sig"), require_point=True)


def merge_paragraphs(existing, additions, replaced_sources):
    """保留不同知识段；只去掉完全重复项，更新的同名 PDF 替换自己的旧来源。"""
    result, seen = [], set()
    for item in existing:
        sources = [source for source in item["sources"] if source["source"] not in replaced_sources]
        if sources:
            result.append({key: value for key, value in {**item, 'sources': sources}.items()
                           if key in ('knowledge_point', 'knowledge_point_id', 'category_id', 'content', 'sources')})
    merged = []
    for paragraph in result + additions:
        key = digest(paragraph)
        if key not in seen:
            seen.add(key)
            merged.append(paragraph)
    return merged


def legacy_ids(pdf, fingerprint, out, existing):
    """只凭来源和字节一致的已归档 PDF 接管旧库，不根据文件名猜测完成。"""
    archived = out / "input" / f"{fingerprint[:12]}_{pdf.name}"
    ids = [item["knowledge_id"] for item in existing
           if any(source["source"] == pdf.name for source in item["sources"])]
    return ids if ids and archived.is_file() and pdf_hash(archived) == fingerprint else []


def mark_completed(pdf, record, items):
    ids = [item["knowledge_id"] for item in items
           if any(source["source"] == pdf.name for source in item["sources"])]
    if not ids:
        raise ValueError(f"完整知识库中找不到该 PDF 的知识段：{pdf.name}")
    write_json(state_path(pdf), {**record, "built": True, "knowledge_ids": ids,
               "completed_at": datetime.now(timezone.utc).isoformat()})


def publish_assets(workspace, out, paragraphs):
    """复制原 PDF、解析 JSON 和图片；相对图片路径在合并后保持有效。"""
    for paragraph in paragraphs:
        for ref in IMAGE_RE.findall(paragraph["content"]):
            source = (workspace / ref).resolve()
            if not source.is_relative_to((workspace / "source" / "images").resolve()) or not source.is_file():
                raise ValueError(f"新增知识段引用的图片缺失或越界：{ref}")
    for name in ("input", "documents", "source/images"):
        folder = workspace / name
        if folder.exists():
            for source in folder.iterdir():
                if source.is_file():
                    target = out / name / source.name
                    target.parent.mkdir(parents=True, exist_ok=True)
                    shutil.copy2(source, target)


def update_knowledge(root, settings, *, builder=None, embedder=None, batch_chars=6000,
                     ocr_mode="auto", rebuild_embeddings=False, candidates=None,
                     document_metadata=None, progress=None):
    """扫描 root 的 PDF；向量生成成功后才发布完整知识库并标记完成。"""
    root = Path(root).resolve()
    out = Path(settings.knowledge_path).resolve().parent
    out.mkdir(parents=True, exist_ok=True)
    with FileLock(str(out / ".update.lock"), timeout=0):
        return _update_locked(root, settings, builder, embedder, batch_chars,
                              ocr_mode, rebuild_embeddings,
                              load_candidates() if candidates is None else candidates,
                              document_metadata, progress)


def _update_locked(root, settings, builder, embedder, batch_chars, ocr_mode, rebuild_embeddings,
                   candidates, document_metadata, progress):
    knowledge_path = Path(settings.knowledge_path).resolve()
    out = knowledge_path.parent
    metadata_by_name = document_metadata or {}
    if document_metadata is None:
        pdfs = sorted(p for p in root.iterdir() if p.is_file() and p.suffix.lower() == ".pdf")
    else:
        pdfs = [root / name for name in sorted(metadata_by_name)]
        for pdf in pdfs:
            expected = metadata_by_name[pdf.name].get("file_sha256")
            if not pdf.is_file() or (expected and pdf_hash(pdf) != expected):
                raise ValueError(f"已登记 PDF 缺失或哈希不符：{pdf.name}")
    if not pdfs:
        raise ValueError("没有可用于更新的 PDF")
    existing = load_knowledge(knowledge_path) if knowledge_path.exists() else []
    existing_ids = {item["knowledge_id"] for item in existing}
    target_name = Path(os.path.relpath(knowledge_path, root)).as_posix()
    records, pending, adopted = [], [], 0
    for pdf in pdfs:
        metadata = metadata_by_name.get(pdf.name, {})
        scoped = [p for p in candidates if p['category_id'] == metadata['category_id']] if metadata.get('category_id') else candidates
        if not scoped:
            raise ValueError(f'{pdf.name} 所属类别没有正式知识点')
        fingerprint = pdf_hash(pdf)
        path = state_path(pdf)
        saved = read_json(path) if path.exists() else {}
        if not isinstance(saved, dict):
            raise ValueError(f"PDF 状态文件格式错误：{path.name}")
        ids = saved.get("knowledge_ids", [])
        ready = (saved.get("version") == STATE_VERSION and saved.get("built") is True
                 and saved.get('label_policy') == LABEL_POLICY
                 and saved.get("pdf_sha256") == fingerprint and saved.get("knowledge_path") == target_name
                 and isinstance(ids, list) and bool(ids) and all(isinstance(key, str) for key in ids)
                 and set(ids) <= existing_ids
                 and all(is_canonical(p, scoped) for p in existing if p['knowledge_id'] in ids))
        # 只接管首次发现的旧库，或继续此前已确认的旧库接管。
        # 新 PDF 的未完成发布可能已经复制原件，不能用它推断 TXT 也已发布。
        can_adopt = not path.exists() or (saved.get("built") is not True and saved.get("adopted_existing") is True
                    and saved.get("pdf_sha256") == fingerprint and saved.get("knowledge_path") == target_name)
        archived_ids = legacy_ids(pdf, fingerprint, out, existing)
        legacy = archived_ids if not ready and can_adopt and all(
            is_canonical(p, scoped) for p in existing if p['knowledge_id'] in archived_ids) else []
        record = {"version": STATE_VERSION, "pdf": pdf.name, "pdf_sha256": fingerprint,
                  "knowledge_path": target_name, "built": False, "knowledge_ids": [],
                  "label_policy": LABEL_POLICY,
                  "adopted_existing": bool(legacy) or (ready and saved.get("adopted_existing", False))}
        records.append((pdf, record))
        if ready:
            print(f"跳过已构建：{pdf.name}", file=sys.stderr)
        elif legacy:
            adopted += 1
            print(f"接管已有知识库：{pdf.name}", file=sys.stderr)
            # 原库中的资料已经构建成功，新增文档失败不应抹掉这个事实。
            mark_completed(pdf, record, existing)
        else:
            reusable = [{"content": p['content'], "sources": [s for s in p['sources'] if s['source'] == pdf.name]}
                        for p in existing if p['knowledge_id'] in archived_ids]
            pending.append((pdf, record, scoped, reusable))
            write_json(path, record)
    additions, workspaces = [], []
    for index, (pdf, record, scoped, reusable) in enumerate(pending):
        if progress:
            progress(index, len(pending), pdf.name)
        print(f"构建新增/变化 PDF：{pdf.name}", file=sys.stderr)
        key = digest({"name": pdf.name, "sha256": record["pdf_sha256"]})
        workspace = out / ".updates" / key
        # Preserve full content-addressed cache keys in deeply nested Windows checkouts.
        if os.name == "nt":
            location = str(workspace)
            if not location.startswith("\\\\?\\"):
                workspace = Path("\\\\?\\UNC\\" + location[2:] if location.startswith("\\\\")
                                 else "\\\\?\\" + location)
        workspace.mkdir(parents=True, exist_ok=True)
        if builder is None:
            paragraphs = build_pdf(pdf, workspace, settings, batch_chars, ocr_mode,
                                   candidates=scoped, existing_paragraphs=reusable)
        else:
            paragraphs = builder(pdf, workspace)
        # 使用同一解析器校验正文、知识点和来源；去掉构建阶段的内部字段。
        paragraphs = parse_paragraphs(paragraphs_text(paragraphs), require_point=True)
        paragraphs = [assign_point(p, scoped) for p in paragraphs]
        if not paragraphs or any(s["source"] != pdf.name for p in paragraphs for s in p["sources"]):
            raise ValueError(f"{pdf.name} 没有有效知识段，或知识段来源不属于该 PDF")
        metadata = metadata_by_name.get(pdf.name, {})
        if metadata:
            for paragraph in paragraphs:
                for source in paragraph['sources']:
                    source.update(document_id=metadata['document_id'], filename=metadata['original_filename'])
        additions.extend(paragraphs)
        workspaces.append((workspace, paragraphs))
    replaced_sources = {entry[0].name for entry in pending}
    if document_metadata is not None:
        replaced_sources.update(
            s['source'] for p in existing for s in p['sources'] if s['source'] not in metadata_by_name)
    merged = merge_paragraphs(existing, additions, replaced_sources)
    if any(not is_canonical(p, candidates) for p in merged):
        raise ValueError('旧知识库含未重新标注的内容，请恢复对应原始 PDF 后重新更新')
    if not merged:
        raise ValueError("合并后的知识库为空")
    text = paragraphs_text(merged)
    staging = out / ".updates" / "merged" / knowledge_path.name
    atomic_write(staging, text)
    items = load_knowledge(staging)
    if embedder is None:
        from .embedding import QwenEmbedder
        embedder = QwenEmbedder(settings)
    print(f"合并后 {len(items)} 个知识段、{len({p['knowledge_point'] for p in items})} 个知识点，准备向量……",
          file=sys.stderr)
    vectors = prepare_knowledge(items, embedder, settings, rebuild=rebuild_embeddings)
    # 构建过程中原 PDF 被替换时，不能用旧版本产物标记新文件完成。
    for pdf, record in records:
        if pdf_hash(pdf) != record["pdf_sha256"]:
            raise ValueError(f"更新期间 PDF 已变化，请重新运行：{pdf.name}")
    changed = not knowledge_path.exists() or knowledge_path.read_text(encoding="utf-8-sig") != text
    if changed or pending:
        backup = out / "backups" / ("before-update-" + uuid4().hex[:12])
        backup.mkdir(parents=True)
        for name in (knowledge_path.name, "knowledge.meta.json", "parsed.json", "build_report.json"):
            source = out / name
            if source.exists():
                shutil.copy2(source, backup / name)
        documents = read_json(out / "parsed.json") if (out / "parsed.json").exists() else {"documents": []}
        documents = documents.get("documents", [documents])
        if document_metadata is not None:
            documents = [doc for doc in documents if doc["source"] in metadata_by_name]
        replaced = {s['source'] for workspace, paragraphs in workspaces if (workspace / 'parsed.json').exists()
                    for p in paragraphs for s in p['sources']}
        documents = [doc for doc in documents if doc["source"] not in replaced]
        for workspace, paragraphs in workspaces:
            publish_assets(workspace, out, paragraphs)
            if (workspace / "parsed.json").exists():
                documents.extend(read_json(workspace / "parsed.json")["documents"])
        write_json(out / "parsed.json", {"documents": documents})
        write_json(out / "knowledge.meta.json", {"text_sha256": digest(text), "paragraphs": merged})
        write_json(out / "update_report.json", {"version": STATE_VERSION,
                   "knowledge_paragraphs": len(items), "knowledge_points": len({p['knowledge_point'] for p in items}),
                   "pdfs": [pdf.name for pdf in pdfs], "built_pdfs": [entry[0].name for entry in pending],
                   "embedding": "knowledge_point_only", 'label_policy': LABEL_POLICY,
                   "updated_at": datetime.now(timezone.utc).isoformat()})
        atomic_write(knowledge_path, text)
    for pdf, record in records:
        mark_completed(pdf, record, items)
    return {"built": len(pending), "adopted": adopted, "skipped": len(pdfs) - len(pending) - adopted,
            "paragraphs": len(items), "knowledge_points": len({p['knowledge_point'] for p in items}),
            "vector_shape": tuple(vectors.shape), "knowledge_path": str(knowledge_path)}


def main(argv=None):
    for stream in (sys.stdout, sys.stderr):
        if hasattr(stream, "reconfigure"):
            stream.reconfigure(encoding="utf-8")
    parser = argparse.ArgumentParser(description="使用已登记并同步的 PDF 更新平台知识库")
    parser.add_argument("--batch-chars", type=int, default=6000)
    parser.add_argument("--ocr-mode", choices=("auto", "txt", "ocr"), default="auto")
    parser.add_argument("--max-output-tokens", type=int)
    parser.add_argument("--rebuild-embeddings", action="store_true", help="重新生成知识点向量")
    args = parser.parse_args(argv)
    if args.batch_chars < 1000 or (args.max_output_tokens is not None and args.max_output_tokens < 512):
        parser.error("--batch-chars 至少为 1000，--max-output-tokens 至少为 512")
    try:
        if __package__ == "mycode":
            sys.path.insert(0, str(ROOT.parents[1]))
        from dotenv import load_dotenv
        from backend.app.core.config import REPOSITORY_ROOT, Settings as DatabaseSettings
        from backend.app.core.database import Database
        from backend.app.modules.resources.knowledge_update import registered_documents
        from .config import Settings
        load_dotenv(REPOSITORY_ROOT / "backend/.env", override=False)
        database = Database(DatabaseSettings.from_environment())
        settings = Settings()
        if args.max_output_tokens is not None:
            settings = replace(settings, max_output_tokens=args.max_output_tokens)
        settings.validate()
        result = update_knowledge(ROOT, settings, batch_chars=args.batch_chars, ocr_mode=args.ocr_mode,
                                  rebuild_embeddings=args.rebuild_embeddings,
                                  document_metadata=registered_documents(database),
                                  candidates=load_candidates(database.settings.database_path))
        print(f"更新完成：新建/更新 {result['built']} 份，接管 {result['adopted']} 份，跳过 {result['skipped']} 份；"
              f"共 {result['paragraphs']} 段、{result['knowledge_points']} 个知识点，向量 {result['vector_shape']}。")
        print(f"知识库：{result['knowledge_path']}\n已运行的平台后端请重启以加载最新知识库。")
        return 0
    except Timeout:
        print("已有知识库更新任务正在运行，请等待其完成。", file=sys.stderr)
    except ImportError as exc:
        print(f"缺少依赖 {exc.name}；请使用 learning 环境，或安装 requirements.txt 和 requirements-construct.txt。",
              file=sys.stderr)
    except (ValueError, OSError, RuntimeError) as exc:
        print(f"更新失败：{exc}\n未完成的 PDF 保持未构建状态，可重新运行继续。", file=sys.stderr)
    except KeyboardInterrupt:
        print("更新已中断，可重新运行继续；未完成的 PDF 不会标记为已构建。", file=sys.stderr)
    return 1


if __name__ == "__main__":
    raise SystemExit(main())
