"""Fetch formal PDFs for D; does not execute update.py or call any model."""
import argparse
from dotenv import load_dotenv

from backend.app.core.config import REPOSITORY_ROOT, Settings
from backend.app.core.database import Database
from backend.app.modules.resources.documents import DocumentService
from backend.app.modules.resources.oss import OssStore


def main():
    parser=argparse.ArgumentParser(description='将已登记 PDF 从 OSS 校验同步为 lxh_code/mycode/{document_id}.pdf')
    parser.add_argument('--category-id',help='仅同步指定类别；不填则同步全部正式文档')
    args=parser.parse_args()
    load_dotenv(REPOSITORY_ROOT/'backend/.env',override=False)
    db=Database(Settings.from_environment())
    db.initialize()
    with db.connection() as c:
        if args.category_id and not c.execute('SELECT 1 FROM course_categories WHERE category_id=?',(args.category_id,)).fetchone():
            parser.error('课程类别不存在')
        rows=c.execute('SELECT document_id FROM documents'+(' WHERE category_id=?' if args.category_id else '')+
                       ' ORDER BY document_id', (args.category_id,) if args.category_id else ()).fetchall()
    service=DocumentService(db,OssStore())
    failed=0
    for row in rows:
        try:
            service.cache_pdf(row['document_id'])
            print(f"已就绪：{row['document_id']}.pdf")
        except Exception:
            failed+=1
            # SDK errors may contain signed URLs. Keep CLI output free of credentials.
            print(f"同步失败：{row['document_id']}；请检查 OSS 权限、网络和文件完整性")
    print(f'同步结束：成功 {len(rows)-failed}，失败 {failed}。未执行知识库更新。')
    return int(bool(failed))


if __name__=='__main__':
    raise SystemExit(main())
