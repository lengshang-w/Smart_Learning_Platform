"""Register already indexed local PDFs without extracting their knowledge again."""
import argparse
from copy import deepcopy
from datetime import datetime, timezone
from pathlib import Path
import shutil
import sqlite3
from uuid import NAMESPACE_URL, uuid4, uuid5

from dotenv import load_dotenv
from filelock import FileLock

from backend.app.core.config import REPOSITORY_ROOT, Settings
from backend.app.core.database import Database
from backend.app.modules.resources.document_store import DocumentStore
from backend.app.modules.resources.documents import DocumentService, inspect_pdf
from lxh_code.mycode.knowledge import atomic_write, digest, paragraphs_text, parse_paragraphs, read_json, write_json
from lxh_code.mycode.knowledge_rag import load_knowledge
from lxh_code.mycode.update import LABEL_POLICY, STATE_VERSION, mark_completed, pdf_hash, state_path


def completed_record(pdf, items):
    saved = read_json(state_path(pdf))
    ids = {p['knowledge_id'] for p in items
           if any(s['source'] == pdf.name for s in p['sources'])}
    if not (saved.get('version') == STATE_VERSION and saved.get('built') is True
            and saved.get('label_policy') == LABEL_POLICY
            and saved.get('pdf_sha256') == pdf_hash(pdf)
            and saved.get('knowledge_path') == 'knowledge_base/knowledge.txt'
            and ids and set(saved.get('knowledge_ids', [])) == ids):
        raise ValueError(f'{pdf.name} 的现有入库状态无法验证，请先完成知识库更新')
    return saved


def register_legacy_documents(database, filenames, category_id, teacher_id):
    """Use normal upload registration, then migrate source names and completed markers.

    Only completed, unchanged PDFs are accepted. Backups include the SQLite WAL
    snapshot and original PDFs/knowledge files. UUIDs are stable across reruns.
    Run while the platform is stopped; locks also exclude button/CLI updates.
    """
    root = database.settings.repository_root
    folder = root / 'lxh_code/mycode'
    out = folder / 'knowledge_base'
    names = list(filenames)
    if not names or len(set(names)) != len(names) or any(
            Path(name).name != name or '/' in name or '\\' in name
            or Path(name).suffix.lower() != '.pdf' for name in names):
        raise ValueError('请提供不重复的助手目录 PDF 文件名')
    store = DocumentStore(database)
    if store.mode != 'local':
        raise ValueError('旧文档补登记仅支持 DOCUMENT_STORAGE=local')
    documents = DocumentService(database, store)
    with FileLock(str(database.settings.resources_path / 'knowledge-update.lock'), timeout=0), \
            FileLock(str(out / '.update.lock'), timeout=0):
        items = load_knowledge(out / 'knowledge.txt')
        plans, results = [], []
        with database.connection() as connection:
            documents.teacher(connection, teacher_id)
            if not connection.execute('SELECT 1 FROM course_categories WHERE category_id=?',
                                      (category_id,)).fetchone():
                raise ValueError('课程类别不存在')
            for name in names:
                identifier = str(uuid5(NAMESPACE_URL, f'smart-learning-platform:legacy:{category_id}:{name}'))
                row = connection.execute('SELECT * FROM documents WHERE document_id=?', (identifier,)).fetchone()
                pdf = folder / name
                if row:
                    if (row['category_id'], row['uploaded_by'], row['original_filename']) != (
                            category_id, teacher_id, name):
                        raise ValueError(f'{name} 与已有登记不一致')
                    if not store.matches({**dict(row), 'upload_id': identifier}):
                        raise ValueError(f'{name} 的已登记原件校验失败')
                if not pdf.exists():
                    if not row:
                        raise FileNotFoundError(pdf)
                    cached = folder / f'{identifier}.pdf'
                    if not cached.is_file() or pdf_hash(cached) != row['file_sha256']:
                        raise ValueError(f'{name} 的处理副本校验失败')
                    completed_record(cached, items)
                else:
                    inspect_pdf(pdf)
                    record = completed_record(pdf, items)
                    if row and row['file_sha256'] != record['pdf_sha256']:
                        raise ValueError(f'{name} 的内容与已有登记不一致')
                    scoped = [p for p in items if any(s['source'] == name for s in p['sources'])]
                    if any(p.get('category_id') != category_id for p in scoped):
                        raise ValueError(f'{name} 的现有知识段不属于指定课程类别')
                    reference = folder / 'source_pdfs' / name
                    if reference.exists() and pdf_hash(reference) != record['pdf_sha256']:
                        raise ValueError(f'{name} 与保留的教材素材内容不一致')
                    plans.append((pdf, identifier))
                results.append({'documentId': identifier, 'originalFilename': name})
        if not plans:
            return {'documents': results, 'registered': 0, 'backup': None}

        records = {}
        for pdf in folder.glob('*.pdf'):
            if state_path(pdf).is_file():
                try:
                    records[pdf.name] = completed_record(pdf, items)
                except ValueError:
                    pass  # Leave unrelated unfinished documents unfinished.
        backup = database.settings.resources_path / 'document-registration-backups' / (
            datetime.now(timezone.utc).strftime('%Y%m%dT%H%M%SZ') + '-' + uuid4().hex[:8])
        backup.mkdir(parents=True)
        with database.connection() as source:
            target = sqlite3.connect(backup / 'platform.sqlite3')
            try:
                source.backup(target)
            finally:
                target.close()
        assets = [out / name for name in ('knowledge.txt', 'knowledge.meta.json', 'parsed.json', 'update_report.json')]
        assets += [folder / 'cache/knowledge_embedding_texts.json']
        assets += list(folder.glob('*.pdf.knowledge.json')) + [pdf for pdf, _ in plans]
        for source in assets:
            if source.is_file():
                target = backup / source.relative_to(root)
                target.parent.mkdir(parents=True, exist_ok=True)
                shutil.copy2(source, target)
        aliases = {pdf.name: identifier + '.pdf' for pdf, identifier in plans}
        write_json(backup / 'registration.json', {
            'categoryId': category_id, 'teacherId': teacher_id, 'documents': results, 'aliases': aliases})
        for pdf, identifier in plans:
            with database.connection() as connection:
                exists = connection.execute('SELECT 1 FROM documents WHERE document_id=?', (identifier,)).fetchone()
            if not exists:
                with pdf.open('rb') as source:
                    documents.upload(source, pdf.name, pdf.stem, teacher_id, category_id, upload_id=identifier)
            cached = documents.cache_pdf(identifier)
            archive = out / 'input' / f'{pdf_hash(cached)[:12]}_{cached.name}'
            archive.parent.mkdir(parents=True, exist_ok=True)
            shutil.copy2(cached, archive)

        migrated = deepcopy(items)
        for item in migrated:
            for source in item['sources']:
                old = source['source']
                if old in aliases:
                    source.update(source=aliases[old], document_id=Path(aliases[old]).stem, filename=old)
        text = paragraphs_text(migrated)
        paragraphs = parse_paragraphs(text, require_point=True)
        if len({digest(p) for p in paragraphs}) != len(items):
            raise ValueError(f'知识段数量异常，原始数据已备份至 {backup}')
        atomic_write(out / 'knowledge.txt', text)
        published = load_knowledge(out / 'knowledge.txt')
        write_json(out / 'knowledge.meta.json', {
            'text_sha256': digest(text),
            'paragraphs': [{k: v for k, v in p.items() if k != 'knowledge_id'} for p in published]})
        if (out / 'parsed.json').is_file():
            parsed = read_json(out / 'parsed.json')
            for document in parsed.get('documents', []):
                document['source'] = aliases.get(document['source'], document['source'])
            write_json(out / 'parsed.json', parsed)
        if (out / 'update_report.json').is_file():
            report = read_json(out / 'update_report.json')
            for key in ('pdfs', 'built_pdfs'):
                if key in report:
                    report[key] = [aliases.get(name, name) for name in report[key]]
            write_json(out / 'update_report.json', report)
        if (folder / 'cache/knowledge_embedding_texts.json').is_file():
            write_json(folder / 'cache/knowledge_embedding_texts.json', [
                {**p, 'embedding_text': p['knowledge_point']} for p in published])
        for name, record in records.items():
            name = aliases.get(name, name)
            mark_completed(folder / name, {**record, 'pdf': name}, published)
        # Keep bundled source PDFs outside the scan, in addition to runtime backups.
        for pdf, _ in plans:
            reference = folder / 'source_pdfs' / pdf.name
            reference.parent.mkdir(parents=True, exist_ok=True)
            shutil.copy2(pdf, reference)
            pdf.unlink()
            state_path(pdf).unlink()
        return {'documents': results, 'registered': len(plans), 'backup': str(backup)}


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument('filenames', nargs='+', help='已完成知识库构建的助手目录 PDF 文件名')
    parser.add_argument('--category-id', required=True)
    parser.add_argument('--teacher-id', required=True)
    args = parser.parse_args()
    load_dotenv(REPOSITORY_ROOT / 'backend/.env', override=False)
    result = register_legacy_documents(Database(Settings.from_environment()), args.filenames,
                                       args.category_id, args.teacher_id)
    for document in result['documents']:
        print(f"已登记：{document['originalFilename']} → {document['documentId']}")
    print(f"本次补登记 {result['registered']} 份；备份：{result['backup'] or '无需新增备份'}")


if __name__ == '__main__':
    main()
