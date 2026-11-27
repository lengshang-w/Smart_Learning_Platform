"""From repository root: python -m backend.tools.migrate_a [--apply] [--database PATH].

Default: upgrade and audit a SQLite backup only. --apply: upgrade the selected DB.
Stop every old application process before --apply. Runtime reports contain hashes,
counts and paths, never account hashes, salts, or raw learning evidence.
"""
import argparse
from contextlib import closing
from datetime import datetime
import hashlib
import json
from pathlib import Path
import sqlite3
from uuid import uuid4

from dotenv import load_dotenv
from backend.app.core.config import Settings, REPOSITORY_ROOT
from backend.app.core.database import Database, utc_now

TABLES = {'users':'auth_users','learning_sessions':'learning_sessions','learning_events':'learning_evidence',
          'learning_intervals':'learning_intervals','video_progress':'learning_progress',
          'learning_completions':'learning_completions','student_portrait_snapshots':'student_portrait_snapshots'}


def encoded(value):
    return json.dumps(value,ensure_ascii=False,sort_keys=True,separators=(',',':'))


def milliseconds(value):
    return round(datetime.fromisoformat(value.replace('Z','+00:00')).timestamp()*1000)


def fingerprint(rows):
    values=sorted(encoded(row) for row in rows)
    return {'rows':len(values),'sha256':hashlib.sha256('\n'.join(values).encode('utf-8')).hexdigest()}


def audit(path):
    with closing(sqlite3.connect(Path(path).resolve().as_uri()+'?mode=ro',uri=True)) as c:
        c.row_factory=sqlite3.Row
        c.execute('BEGIN')
        names={r[0] for r in c.execute("SELECT name FROM sqlite_master WHERE type='table'")}
        new='users' in names
        result={}
        raw={name:[dict(r) for r in c.execute(f'SELECT * FROM "{name}"')] for name in names if name!='schema_migrations'}
        if 'course_roster_settings' in names:
            raw['course_rosters']=[dict(r) for r in c.execute('SELECT * FROM course_rosters')]
        for target,old in TABLES.items():
            rows=raw.get(target if new else old,[])
            values=[]
            for row in rows:
                if target=='users':
                    row={k:row[v] for k,v in zip(('id','username','name','role','hash','salt'),
                         ('user_id','username','name','role','password_hash','password_salt') if new else ('id','username','name','role','hash','salt'))}
                elif target=='learning_sessions':
                    row=dict(row)
                    context=json.loads(row['context_json'])
                    if new:
                        playback=context.pop('_playback')
                        row.update(title=playback['title'],duration_ms=playback['durationMs'],week_id=playback.get('chapterId',playback.get('weekId')),opened_ms=milliseconds(row.pop('opened_at')))
                        row.pop('understanding_revision')
                        last=max((r for r in raw['learning_events'] if r['session_id']==row['session_id']),key=lambda r:r['sequence'],default=None)
                        row['last_offset_ms']=json.loads(last['payload_json'])['offsetMs'] if last else 0
                    row['context_json']=context
                    row['points_json']=json.loads(row['points_json'])
                elif target=='learning_events' and new:
                    row=dict(row)
                    row['student_id']=next(s['student_id'] for s in raw['learning_sessions'] if s['session_id']==row['session_id'])
                    row['observed_ms']=milliseconds(row.pop('observed_at'))
                    row['received_ms']=milliseconds(row.pop('received_at'))
                elif target=='video_progress' and new:
                    row=dict(row)
                    row['event_id']=row.pop('source_event_id')
                    row['observed_ms']=milliseconds(row.pop('observed_at'))
                    row.pop('updated_at')
                elif target=='learning_completions':
                    row=dict(row)
                    if new:
                        row['event_id']=row.pop('source_event_id')
                        row.pop('completed_at');row.pop('rule_version')
                        if row['scope_key']=='direct':row['scope_key']='[null,null]'
                    row['scope_key']=json.loads(row['scope_key'])
                elif target=='student_portrait_snapshots':
                    row=dict(row)
                    row['computed_at']=milliseconds(row['computed_at'])
                    if new:row.pop('rule_version')
                values.append(row)
            result[target]=fingerprint(values)
        # Compare C's logical records across the table rename and one-result selection.
        if 'video_understandings' in raw:
            raw['analysis_tasks'] = raw.pop('video_analysis_tasks')
            raw['video_results'] = [
                {('task_id' if key == 'source_task_id' else key): value for key, value in row.items()}
                for row in raw.pop('video_understandings')
            ]
        elif 'video_results' in raw:
            raw['video_results'] = [dict(row) for row in c.execute("""
                SELECT result.* FROM video_results result JOIN (
                    SELECT result_id, row_number() OVER (
                        PARTITION BY video_id
                        ORDER BY CASE review_status WHEN 'published' THEN 0 WHEN 'publishing' THEN 1 ELSE 2 END,
                                 updated_at DESC, created_at DESC, result_id DESC
                    ) AS priority FROM video_results
                ) ranked USING (result_id) WHERE ranked.priority = 1
            """)]
        # Migration 0027 stores the immutable input once, on the owning task.
        tasks = {r['task_id']: r for r in raw.get('analysis_tasks', [])}
        for call in raw.get('model_calls', []):
            if 'request_snapshot_json' not in call:
                call['request_snapshot_json'] = tasks[call['task_id']]['input_snapshot_json']
            call['request_snapshot_json'] = json.loads(call['request_snapshot_json'])
        for row in raw.get('videos', []):
            if row.get('pending_section_id') is None:
                row.pop('pending_section_id', None)
            row.pop('category_id', None)
            if row.get('original_filename') is None:
                row.pop('original_filename', None)
        # Compare the other pre-existing tables, including B's requests and targets.
        excluded=set(TABLES)|set(TABLES.values())
        for name,rows in raw.items():
            if name in excluded or name in ('section_videos','knowledge_points'):
                continue
            if name=='courses':
                keep=('course_id','name','status','published_version','created_at','updated_at')
                rows=[{k:r[k] for k in keep if k in r} for r in rows]
            elif name=='course_categories':
                rows=[{k:v for k,v in r.items() if k!='knowledge_set_created_at'} for r in rows]
            elif name=='chapters':
                name='weeks'
                rows=[{('week_id' if k=='chapter_id' else k):v for k,v in r.items()} for r in rows]
            elif name=='course_rosters':
                rows=[{**r,'student_ids_json':sorted(set(json.loads(r['student_ids_json'])))} for r in rows]
            elif name=='course_join_requests':
                rename={'requested_at':'created_at','handled_by':'reviewed_by','handled_at':'reviewed_at'}
                rows=[{rename.get(k,k):v for k,v in r.items()} for r in rows]
            elif name=='sections':
                rows=[dict(r) for r in rows]
                for r in rows:
                    if 'chapter_id' in r:
                        r['week_id']=r.pop('chapter_id')
                        refs=sorted((v for v in raw.get('section_videos',[]) if v['section_id']==r['section_id']),key=lambda v:v['sort_order'])
                        r['video_ids_json']=[v['video_id'] for v in refs]
                        r['required_video_ids_json']=[v['video_id'] for v in refs if v['is_required']]
                    else:
                        r['video_ids_json']=json.loads(r['video_ids_json'])
                        r['required_video_ids_json']=json.loads(r['required_video_ids_json'])
                    if 'revision' in r:
                        r['published_version']=r.pop('revision')
                    r.pop('course_id',None)
                    r.pop('status',None)
                    r['required_video_ids_json']=sorted(r['required_video_ids_json'])
            result[name]=fingerprint(rows)
        integrity=[r[0] for r in c.execute('PRAGMA integrity_check')]
        foreign_keys=[tuple(r) for r in c.execute('PRAGMA foreign_key_check')]
        if integrity!=['ok'] or foreign_keys:
            raise RuntimeError('Integrity or foreign key check failed; no automatic data deletion is allowed')
        versions=[r[0] for r in c.execute('SELECT version FROM schema_migrations ORDER BY version')]
        point_records = {
            row['point_id']: fingerprint([{k: row[k] for k in ('name','sort_order','created_at','updated_at')}])['sha256']
            for row in raw.get('knowledge_points', [])
        }
        result['knowledge_points'] = fingerprint(list(point_records.items()))
        return {'tables':result,'versions':versions,'integrity':'ok','foreignKeyViolations':0,'pointRecords':point_records}


def verify(before,after):
    for name,value in before['tables'].items():
        if name == 'knowledge_points':
            if any(after['pointRecords'].get(identifier) != digest for identifier, digest in before['pointRecords'].items()):
                raise RuntimeError('Migration changed or removed existing knowledge points')
            continue
        if after['tables'].get(name)!=value:
            raise RuntimeError(f'Migration changed existing data: {name}; inspect the backup and report')


def main():
    parser=argparse.ArgumentParser(description=__doc__)
    parser.add_argument('--apply',action='store_true')
    parser.add_argument('--database',type=Path)
    args=parser.parse_args()
    load_dotenv(REPOSITORY_ROOT/'backend/.env',override=False)
    settings=Settings.from_environment()
    source=(args.database or settings.database_path).resolve()
    if not source.is_file():
        parser.error(f'Database not found: {source}')
    folder=REPOSITORY_ROOT/'.runtime/migrations-a'/uuid4().hex
    folder.mkdir(parents=True)
    target=source if args.apply else folder/'rehearsal.sqlite3'
    if not args.apply:
        with closing(sqlite3.connect(source.as_uri()+'?mode=ro',uri=True)) as src,closing(sqlite3.connect(target)) as dst:
            src.backup(dst)
    before=audit(target)
    database=Database(Settings(REPOSITORY_ROOT,target))
    database.initialize()
    after=audit(target)
    verify(before,after)
    report={'mode':'apply' if args.apply else 'dry-run','at':utc_now(),'source':str(source),'database':str(target),
            'backup':str(database.last_backup) if database.last_backup else None,'verified':True,'before':before,'after':after}
    output=folder/'report.json'
    output.write_text(json.dumps(report,ensure_ascii=False,indent=2),encoding='utf-8')
    print(json.dumps({'mode':report['mode'],'verified':True,'report':str(output),'backup':report['backup'],
                      'targetTableCounts':{name:after['tables'][name]['rows'] for name in TABLES}},ensure_ascii=False,indent=2))


if __name__=='__main__':
    main()
