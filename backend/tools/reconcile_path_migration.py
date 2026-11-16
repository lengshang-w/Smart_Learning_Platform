"""One-off relocation of the unpublished local path migration, without replaying DDL.

python -m backend.tools.reconcile_path_migration [--apply]
Run with old application processes stopped. Default only checks eligibility.
"""
import argparse
import hashlib
from backend.app.core.database import Database, MIGRATIONS_PATH
from backend.app.core.config import Settings

OLD = '0011_student_learning_paths'
NEW = '0015_student_learning_paths'


def reconcile(db, apply=False):
    expected=hashlib.sha256((MIGRATIONS_PATH/(NEW+'.sql')).read_text(encoding='utf8').encode()).hexdigest()
    with db.connection() as c:
        old=c.execute('SELECT sha256 FROM schema_migrations WHERE version=?',(OLD,)).fetchone()
    if not old:
        return False
    if old[0]!=expected:
        raise RuntimeError('Local path migration hash differs; refusing to rename history')
    if not apply:
        return True
    with db.transaction() as c:
        row=c.execute('SELECT sha256 FROM schema_migrations WHERE version=?',(OLD,)).fetchone()
        if not row:
            return False
        if row[0]!=expected or c.execute('SELECT 1 FROM schema_migrations WHERE version=?',(NEW,)).fetchone():
            raise RuntimeError('Migration history changed or duplicate destination')
        db.backup()
        c.execute('UPDATE schema_migrations SET version=? WHERE version=?',(NEW,OLD))
    return True


if __name__=='__main__':
    parser=argparse.ArgumentParser()
    parser.add_argument('--apply',action='store_true')
    args=parser.parse_args()
    db=Database(Settings.from_environment())
    print('Local path migration found:',reconcile(db,args.apply))
    if args.apply:
        db.initialize()
        print(db.health())
        print('Backup:',db.last_backup)
