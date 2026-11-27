"""Exercise populated v7 -> v8, including deliberately invalid legacy state."""
import json
from pathlib import Path
import shutil
import sqlite3
import tempfile
import unittest
from contextlib import closing
from types import SimpleNamespace as NS

from fastapi import HTTPException
from backend.app.core.auth import AuthService, password_hash
from backend.app.core.config import Settings
from backend.app.core.database import Database, MIGRATIONS_PATH
from backend.app.db import seed_demo
from backend.app.modules.resources.analysis import AnalysisService, seed_test_candidates
from backend.app.modules.resources.publication import PublicationService
from backend.app.modules.student.models import EvidenceInput, SessionInput
from backend.app.modules.student.service import LearningService, digest, encode
from backend.app.modules.teaching.service import TeachingService
from backend.app.modules.teaching.gateway import CourseTeachingGateway
from test_analysis import FakeModel
from test_uploads import FakeStore
from backend.tools.migrate_a import audit, verify


class AMigrationTests(unittest.TestCase):
    def setUp(self):
        temp = tempfile.TemporaryDirectory()
        self.addCleanup(temp.cleanup)
        self.root = Path(temp.name)
        legacy = self.root / 'migrations'
        legacy.mkdir()
        for p in MIGRATIONS_PATH.glob('*.sql'):
            if p.name < '0008':
                shutil.copyfile(p, legacy / p.name)
        self.db = Database(Settings(self.root, self.root / 'platform.sqlite3'))
        self.db.initialize(legacy)
        seed_demo(self.db)
        self.store = FakeStore()
        # Generate a real publication in a separate current-schema DB, then
        # insert its records through the old schema's state transitions.
        fixture = Database(Settings(self.root, self.root / 'resource-fixture.sqlite3'))
        fixture.initialize()
        seed_demo(fixture)
        seed_test_candidates(fixture)
        analysis = AnalysisService(fixture, self.store, FakeModel())
        task = analysis.create('demo-video-001', 'teacher', 'legacy', 'inverse-matrix-test-v1')
        analysis.process_one()
        result_id=analysis.task(task['taskId'])['resultId']
        with fixture.transaction() as c:
            c.execute("UPDATE video_understandings SET revision=2,content_json=json_set(content_json,'$.segments[0].summary','迁移测试修订后的摘要') WHERE result_id=?",(result_id,))
        PublicationService(fixture).publish(result_id, 'teacher', 2)
        with fixture.connection() as source, self.db.transaction() as target:
            task_row = dict(source.execute('SELECT * FROM video_analysis_tasks').fetchone())
            call_row = dict(source.execute('SELECT * FROM model_calls').fetchone())
            # Before migration 0027 each model call stored its task input snapshot.
            call_row['request_snapshot_json'] = task_row['input_snapshot_json']
            result_row = dict(source.execute('SELECT * FROM video_understandings').fetchone())
            result_row['task_id'] = result_row.pop('source_task_id')
            publication = {key: value for key, value in result_row.items() if key.startswith('published_')}
            for table, row in (
                ('analysis_tasks', {**task_row, 'status': 'running'}),
                ('model_calls', call_row),
                ('video_results', {**result_row, **dict.fromkeys(publication), 'review_status': 'draft'}),
            ):
                columns = ','.join(row)
                placeholders = ','.join('?' for _ in row)
                target.execute(f'INSERT INTO {table} ({columns}) VALUES ({placeholders})', tuple(row.values()))
            target.execute("UPDATE analysis_tasks SET status='succeeded'")
            target.execute("UPDATE video_results SET review_status='publishing'")
            fields = ','.join(f'{key}=?' for key in publication)
            target.execute(f"UPDATE video_results SET review_status='published',{fields}", tuple(publication.values()))
        self.publication = PublicationService(self.db)
        self.teaching = TeachingService(self.db)
        # Legacy B rows are inserted against the pre-0008 schema directly.
        self.cid = 'legacy-course'
        with self.db.transaction() as c:
            c.execute("INSERT INTO courses (course_id,name,teacher,status,published_version,created_at,updated_at) VALUES (?,?,?,?,?,?,?)",
                      (self.cid, '迁移课程', '教师', 'draft', 0, 'now', 'now'))
        # Construct genuine pre-upgrade B rows without using today's B schema/service.
        self.wid='legacy-week'
        self.sids=['legacy-section-1','legacy-section-2']
        with self.db.transaction() as c:
            c.execute("INSERT INTO weeks VALUES (?,?,?,1,'now','now')",(self.wid,self.cid,'第一周'))
            for i,sid in enumerate(self.sids,1):
                c.execute("INSERT INTO sections VALUES (?,?,?,?,?,?,?,?,?,?,?)",(sid,self.cid,self.wid,f'节{i}',i,'["demo-video-001"]','["demo-video-001"]','published',1,'now','now'))
            c.execute("UPDATE courses SET status='published',published_version=1 WHERE course_id=?",(self.cid,))
        with self.db.transaction() as c:c.execute('INSERT INTO course_rosters VALUES (?,?,?,?)',(self.cid,'["s1","s2"]','now','teacher'))
        self.opened = 1793491200123
        self.raw_events = []
        self.requests = []
        self.legacy_portrait = encode({'snapshotId':'portrait-old','ruleVersion':'video-evidence-v1.1', 'version':1,
                                      'stats':{'studyDurationMs':1000}, 'radar':[{'value':100}]})
        with self.db.transaction() as c:
            for uid, role in [('s1','student'), ('s2','student'), ('teacher','teacher')]:
                c.execute('INSERT INTO auth_users VALUES (?,?,?,?,?,?)', (uid,uid,role,uid,'salt',password_hash('OldPassword!', 'salt')))
            for n, source in enumerate(['direct','course']):
                sid = f'session-{n}'
                request = SessionInput(requestKey=f'key-{n}',videoId='demo-video-001',source=source,
                                       **({'courseId':self.cid,'weekId':self.wid,'sectionId':self.sids[0]} if source=='course' else {}))
                self.requests.append(request)
                context = {'course_id':self.cid,'week_id':self.wid,'section_id':self.sids[0]} if source=='course' else {}
                c.execute('INSERT INTO learning_sessions VALUES (?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?)',
                          (sid,'s1',request.request_key,digest({k:v for k,v in request.model_dump(by_alias=True).items() if k!='chapterId'}),'demo-video-001',None,source,
                           context.get('course_id'),context.get('week_id'),context.get('section_id'),encode(context),'[]','旧标题',60000,self.opened,2,2000))
                for seq, kind in [(1,'heartbeat'),(2,'complete')]:
                    event = EvidenceInput(eventId=f'{sid}-{seq}',sessionId=sid,sequence=seq,kind=kind,
                                          positionMs=1000,offsetMs=seq*1000,activeRanges=[] if seq==2 else [
                                              dict(startOffsetMs=0,endOffsetMs=1000,fromPositionMs=0,toPositionMs=1000)])
                    self.raw_events.append(event)
                    raw = event.model_dump(by_alias=True)
                    c.execute('INSERT INTO learning_evidence VALUES (?,?,?,?,?,?,?,?,?,?)',
                              (event.event_id,'s1',sid,seq,digest(raw),kind,1000,self.opened+seq*1000,self.opened+seq*1000,encode(raw)))
                c.execute('INSERT INTO learning_intervals VALUES (?,?,?,?,?,?)',(f'{sid}-1',0,self.opened,self.opened+1000,0,1000))
                c.execute('INSERT INTO learning_completions VALUES (?,?,?,?)',
                          ('s1','demo-video-001',encode([context.get('course_id'),context.get('section_id')]),f'{sid}-2'))
            c.execute('INSERT INTO learning_progress VALUES (?,?,?,?,?)', ('s1','demo-video-001',1000,self.opened+2000,'session-1-2'))
            c.execute('INSERT INTO student_portrait_snapshots VALUES (?,?,?,?,?,?)',
                      ('portrait-old','s1',1,'a'*64,'2026-11-01T00:00:00.123+00:00',self.legacy_portrait))
            c.execute('INSERT INTO course_join_requests VALUES (?,?,?,?,?,?,?)',('join',self.cid,'s2','approved','now','now','teacher'))
            c.execute('INSERT INTO student_learning_targets VALUES (?,?,?,?,?)',('target','s1','2026-11-02',30,'now'))

    def migrate(self):
        self.db.initialize()
        self.learning = LearningService(self.db,self.publication,CourseTeachingGateway(self.teaching),now=lambda:self.opened+3000)

    def test_history_passwords_backup_and_two_end_progress_survive(self):
        before=audit(self.db.settings.database_path)
        self.migrate()
        verify(before,audit(self.db.settings.database_path))
        self.assertTrue(self.db.last_backup.is_file())
        with closing(sqlite3.connect(self.db.last_backup)) as c:
            self.assertEqual(c.execute('SELECT count(*) FROM learning_evidence').fetchone()[0],4)
            self.assertEqual(c.execute('SELECT count(*) FROM schema_migrations').fetchone()[0],7)
        auth = AuthService(self.db)
        self.assertEqual(auth.login(dict(username='s1',password='OldPassword!',role='student'),'local')[0]['id'],'s1')
        with self.db.connection() as c:
            self.assertEqual(c.execute('PRAGMA integrity_check').fetchone()[0],'ok')
            self.assertEqual(c.execute('PRAGMA foreign_key_check').fetchall(),[])
            self.assertEqual(c.execute("SELECT count(*) FROM sqlite_master WHERE type='table' AND (name LIKE 'a_v7_%' OR name IN ('auth_users','learning_evidence','learning_progress'))").fetchone()[0],0)
            self.assertEqual(c.execute('SELECT content_json FROM student_portrait_snapshots').fetchone()[0],self.legacy_portrait)
            self.assertEqual(c.execute('SELECT computed_at FROM student_portrait_snapshots').fetchone()[0],'2026-11-01T00:00:00.123Z')
            self.assertEqual(c.execute('SELECT count(*) FROM learning_sessions WHERE understanding_revision IS NULL').fetchone()[0],2)
            self.assertEqual(c.execute("SELECT created_at_source FROM users WHERE user_id='s1'").fetchone()[0],'legacy_import')
            for t in ('course_join_requests','student_learning_targets'):
                self.assertIn('users',{r['table'] for r in c.execute(f'PRAGMA foreign_key_list({t})')})
                self.assertEqual(c.execute(f'SELECT count(*) FROM {t}').fetchone()[0],1)
            self.assertEqual({r[0] for r in c.execute('SELECT scope_key FROM learning_completions')}, {'direct',encode([self.cid,self.sids[0]])})
        self.assertEqual(self.learning.progress('s1','demo-video-001')['positionMs'],1000)
        self.assertEqual(self.learning.progress('s1','demo-video-001')['chapterId'],self.wid)
        portrait=self.learning.portrait('s1')
        self.assertEqual(portrait['version'],2)
        self.assertEqual(portrait['stats']['studyDurationMs'],1000)  # overlapping sessions aren't summed
        summary=self.learning.course_progress(self.cid)
        self.assertEqual(summary['averageProgress']['value'],.25)  # 50% and 0%
        self.assertEqual(self.learning.course_progress(self.cid,'s1')['items'][0]['completion']['value'],.5)
        self.db.initialize()  # idempotent migration, no additional backup on a second call
        self.assertEqual(len(list((self.root/'backups').glob('*.sqlite3'))),1)

    def test_retry_pending_queue_and_new_revision(self):
        self.migrate()
        for event in self.raw_events:
            self.assertTrue(self.learning.record('s1',event)['duplicate'])
            with self.db.connection() as c:
                saved=c.execute('SELECT payload_json,request_hash FROM learning_events WHERE event_id=?',(event.event_id,)).fetchone()
                self.assertEqual(tuple(saved),(encode(event.model_dump(by_alias=True)),digest(event.model_dump(by_alias=True))))
        resumed=self.learning.start('s1',self.requests[1])
        self.assertEqual((resumed['sessionId'],resumed['lastSequence'],resumed['lastOffsetMs']),('session-1',2,2000))
        self.assertTrue(resumed['completed'])
        pending=EvidenceInput(eventId='pending-after-upgrade',sessionId='session-1',sequence=3,kind='checkpoint',positionMs=2000,offsetMs=3000,activeRanges=[])
        self.assertFalse(self.learning.record('s1',pending)['duplicate'])
        self.assertTrue(self.learning.record('s1',pending)['duplicate'])
        self.assertEqual(self.learning.progress('s1','demo-video-001')['positionMs'],2000)
        new=self.learning.start('s1',SessionInput(requestKey='new',videoId='demo-video-001'))
        with self.db.connection() as c:
            self.assertEqual(c.execute('SELECT understanding_revision FROM learning_sessions WHERE session_id=?',(new['sessionId'],)).fetchone()[0],2)
            self.assertEqual(c.execute("SELECT understanding_revision FROM learning_sessions WHERE session_id='session-1'").fetchone()[0],None)

    def test_inconsistent_legacy_sequence_aborts_every_change(self):
        with self.db.transaction() as c:
            c.execute("UPDATE learning_sessions SET last_offset_ms=99999 WHERE session_id='session-1'")
        with self.assertRaises(sqlite3.IntegrityError):
            self.db.initialize()
        with self.db.connection() as c:
            self.assertEqual(c.execute('SELECT count(*) FROM learning_evidence').fetchone()[0],4)
            self.assertIsNone(c.execute("SELECT name FROM sqlite_master WHERE name='users'").fetchone())
            self.assertEqual(c.execute('SELECT count(*) FROM schema_migrations').fetchone()[0],7)
        self.assertTrue(self.db.last_backup.is_file())

    def test_missing_legacy_section_aborts_without_silently_dropping_history(self):
        with self.db.transaction() as c:
            c.execute("UPDATE learning_sessions SET section_id='missing' WHERE source='course'")
            # Keep the old scope consistent; the missing B reference must still block migration.
            c.execute('UPDATE learning_completions SET scope_key=? WHERE scope_key!=?',(encode([self.cid,'missing']),encode([None,None])))
        with self.assertRaises(sqlite3.IntegrityError):
            self.db.initialize()
        with self.db.connection() as c:
            self.assertEqual(c.execute('SELECT count(*) FROM learning_completions').fetchone()[0],2)
            self.assertEqual(c.execute('SELECT count(*) FROM schema_migrations').fetchone()[0],7)

    def test_new_constraints_reject_corrupt_writes(self):
        self.migrate()
        statements=[
            "UPDATE learning_events SET position_ms=10",
            "DELETE FROM learning_events",
            "DELETE FROM learning_intervals",
            "DELETE FROM learning_completions",
            "UPDATE student_portrait_snapshots SET content_json='{}'",
            "UPDATE learning_sessions SET understanding_revision=1 WHERE session_id='session-1'",
            "UPDATE learning_sessions SET last_sequence=0",
            "UPDATE video_progress SET position_ms=5000",
            "UPDATE video_progress SET observed_at=observed_at",
            "INSERT INTO learning_intervals VALUES ('session-1-2',1,1,2,0,1)",
            "INSERT INTO learning_completions VALUES ('s2','demo-video-001','direct','session-0-2','2026-11-01T00:00:02.123Z','manual-completion-v1')",
            "INSERT INTO learning_sessions SELECT 'unknown-new',student_id,video_id,source,course_id,section_id,segment_id,context_json,points_json,NULL,opened_at,'unknown-request',request_hash,0 FROM learning_sessions WHERE session_id='session-0'",
        ]
        with self.db.transaction() as c:
            for sql in statements:
                with self.subTest(sql=sql),self.assertRaises(sqlite3.IntegrityError):
                    c.execute(sql)
        with self.db.connection() as c:
            self.assertEqual(c.execute('SELECT count(*) FROM learning_events').fetchone()[0],4)
            self.assertEqual(c.execute('SELECT count(*) FROM learning_completions').fetchone()[0],2)

    def test_disabling_account_blocks_login_and_existing_session(self):
        self.migrate()
        auth=AuthService(self.db)
        _,token=auth.login(dict(username='s1',password='OldPassword!',role='student'),'local')
        with self.db.transaction() as c:
            c.execute("UPDATE users SET status='disabled' WHERE user_id='s1'")
        with self.assertRaises(HTTPException):
            auth.user(token)
        with self.assertRaises(HTTPException):
            auth.login(dict(username='s1',password='OldPassword!',role='student'),'local')
