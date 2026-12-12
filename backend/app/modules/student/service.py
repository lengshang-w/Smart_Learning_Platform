from .quiz_time import intervals as quiz_intervals, evidence as quiz_time_evidence
import hashlib
import json
import time
import uuid
from datetime import datetime, timedelta, timezone

from fastapi import HTTPException

from .contracts import TeachingGateway
from .portrait_rules import RULE_VERSION, ACTIVE_DAY_MS, PortraitGateway, behavior_scores
from .quiz_analytics import course_report, measure as quiz_measure, personal as quiz_personal
from .advanced_portrait import calculate as advanced_portrait

DAY_MS = 86400000
LOCAL_TZ = timezone(timedelta(hours=8))


def encode(value):
    return json.dumps(value, ensure_ascii=False, sort_keys=True, separators=(',', ':'))


def digest(value):
    return hashlib.sha256(encode(value).encode()).hexdigest()


def iso(milliseconds):
    return datetime.fromtimestamp(milliseconds / 1000, timezone.utc).isoformat(timespec='milliseconds').replace('+00:00', 'Z')


def epoch_ms(value):
    return round(datetime.fromisoformat(value.replace('Z', '+00:00')).timestamp() * 1000)


def playback_fields(row):
    """Read the frozen playback context without adding duplicate stored columns."""
    value = dict(row)
    context = json.loads(value['context_json'])
    playback = context.pop('_playback')
    value.update(title=playback['title'], duration_ms=playback['durationMs'],
                 week_id=playback.get('chapterId', playback.get('weekId')), context_json=encode(context))
    return value


def session_fields(row):
    value = playback_fields(row)
    value['opened_ms'] = epoch_ms(value['opened_at'])
    return value


def event_fields(row):
    value = playback_fields(row)
    value['observed_ms'] = epoch_ms(value.pop('observed_at'))
    value['received_ms'] = epoch_ms(value.pop('received_at'))
    return value


def last_offset(connection, session_id):
    row = connection.execute('''SELECT json_extract(payload_json,'$.offsetMs') FROM learning_events
        WHERE session_id=? ORDER BY sequence DESC LIMIT 1''', (session_id,)).fetchone()
    return row[0] if row else 0


def completion_scope(session):
    return 'direct' if session['source'] == 'direct' else encode([session['course_id'], session['section_id']])


COMPLETION_WATCH_RATIO = 0.8


def watched_ms(connection, student_id, session):
    """Effective watch time already saved for the same video and completion scope."""
    if session['source'] == 'direct':
        rows = connection.execute('''SELECT i.start_ms,i.end_ms FROM learning_intervals i
            JOIN learning_events e USING(event_id) JOIN learning_sessions s USING(session_id)
            WHERE s.student_id=? AND s.video_id=? AND s.source='direct' ''', (student_id, session['video_id']))
    else:
        rows = connection.execute('''SELECT i.start_ms,i.end_ms FROM learning_intervals i
            JOIN learning_events e USING(event_id) JOIN learning_sessions s USING(session_id)
            WHERE s.student_id=? AND s.video_id=? AND s.source='course' AND s.course_id=? AND s.section_id=?''',
            (student_id, session['video_id'], session['course_id'], session['section_id']))
    return union_duration([(row[0], row[1]) for row in rows])


def metric(value=None, reason='', **extra):
    return {'ready': value is not None, 'value': value, 'reason': reason, **extra}


def union_duration(ranges, start=None, end=None):
    intervals = sorted((max(a, start) if start is not None else a, min(b, end) if end is not None else b) for a, b in ranges)
    total, right = 0, None
    for a, b in intervals:
        if b <= a:
            continue
        total += max(0, b - max(a, right if right is not None else a))
        right = max(right if right is not None else b, b)
    return total


class LearningService:
    def __init__(self, database, publication, teaching=None, now=None, target_minutes=30, portrait_gateway=None):
        self.db, self.publication = database, publication
        self.teaching = teaching or TeachingGateway()
        self.now = now or (lambda: int(time.time() * 1000))
        self.target_minutes = target_minutes
        self.portrait_gateway = portrait_gateway or PortraitGateway()

    def formal_video(self, video_id, segment_id=None):
        with self.db.connection() as c:
            row = c.execute("SELECT result_id,published_revision FROM video_understandings WHERE video_id=? AND review_status='published'", (video_id,)).fetchone()
        if not row:
            raise HTTPException(404, '正式视频不存在或尚未发布')
        payload = self.publication.read_published(row['result_id'])
        if segment_id and not any(s['segment_id'] == segment_id for s in payload['segments']):
            raise HTTPException(404, '片段不属于此正式视频')
        return {**payload, 'understanding_revision': row['published_revision']}

    def start(self, student_id, data):
        if data.source == 'assistant':
            return {'tracking': False, 'reason': '助手来源学习不计入课程统计和学生画像', 'progress': None}
        raw = data.model_dump(by_alias=True)
        if raw.get('chapterId') is None:
            raw.pop('chapterId', None)  # Preserve pre-migration request hashes for retry.
        key = digest(raw)
        with self.db.connection() as c:
            old = c.execute('SELECT * FROM learning_sessions WHERE student_id=? AND request_key=?', (student_id, data.request_key)).fetchone()
        if old:
            if old['request_hash'] != key:
                raise HTTPException(409, '学习会话请求编号已用于另一资源')
            if old['source']=='course':
                with self.db.connection() as c:self.teaching.validate_membership(c,student_id,old['course_id'],json.loads(old['context_json']))
            return self.session_result(old)
        formal = self.formal_video(data.video_id, data.segment_id)
        source, context = 'direct', {}
        if data.source == 'course':
            if self.teaching.enabled:
                context = self.teaching.get_binding(data.course_id, data.chapter_id or data.week_id, data.section_id, data.video_id)
                if not context:
                    raise HTTPException(409, '该视频未绑定到指定的已发布课程小节')
                source = 'course'
            else:
                context = {'reason': '课程绑定尚未接入，本次按独立视频学习记录，不计入课程完成率'}
        from ..resources.formal_points import formal_points
        points = formal_points(formal)
        context = {**context, 'pointBasis': 'formal-video-understanding',
                   'pointBasisStatus': 'available' if 'video_knowledge_point_ids' in formal and formal.get('knowledge_point_source') != 'test_fixture' else 'unavailable'}
        if not isinstance(points, list) or any(not isinstance(p, dict) or not p.get('id') or not p.get('name') for p in points):
            raise HTTPException(503, '知识点映射不可用')
        with self.db.transaction() as c:
            if source=='course':
                revision=self.teaching.validate_membership(c,student_id,context['course_id'])
                if revision is not None:context['membershipRevision']=revision
            c.execute('''INSERT OR IGNORE INTO learning_sessions
                (session_id,student_id,request_key,request_hash,video_id,segment_id,source,course_id,section_id,
                 context_json,points_json,understanding_revision,opened_at) VALUES (?,?,?,?,?,?,?,?,?,?,?,?,?)''',
                (str(uuid.uuid4()), student_id, data.request_key, key, data.video_id, data.segment_id, source,
                 context.get('course_id'), context.get('section_id'),
                 encode({**context, '_playback': {'title': formal['video_title'], 'durationMs': formal['duration_ms'], 'chapterId': context.get('chapter_id', context.get('week_id'))}}),
                 encode(points), formal['understanding_revision'], iso(self.now())))
            row = c.execute('SELECT * FROM learning_sessions WHERE student_id=? AND request_key=?', (student_id, data.request_key)).fetchone()
            if row['request_hash'] != key:
                raise HTTPException(409, '学习会话请求编号冲突')
            if row['source']=='course':
                self.teaching.validate_membership(c,student_id,row['course_id'],json.loads(row['context_json']))
        return self.session_result(row)

    def session_result(self, row):
        with self.db.connection() as c:
            c.execute('BEGIN')
            row = session_fields(c.execute('SELECT * FROM learning_sessions WHERE session_id=?', (row['session_id'],)).fetchone())
            completed = c.execute('SELECT 1 FROM learning_completions WHERE student_id=? AND video_id=? AND scope_key=?',
                (row['student_id'], row['video_id'], completion_scope(row))).fetchone()
            offset = last_offset(c, row['session_id'])
        return {'tracking': True, 'sessionId': row['session_id'], 'openedAt': iso(row['opened_ms']),
                'completed': bool(completed),
                'source': row['source'], 'context': json.loads(row['context_json']),
                'progress': self.progress(row['student_id'], row['video_id']), 'heartbeatMs': 15000,
                'lastSequence': row['last_sequence'], 'lastOffsetMs': offset}

    def record(self, student_id, data):
        raw, now = data.model_dump(by_alias=True), self.now()
        key = digest(raw)
        with self.db.transaction() as c:
            old = c.execute('SELECT e.*,s.student_id FROM learning_events e JOIN learning_sessions s USING(session_id) WHERE event_id=?', (data.event_id,)).fetchone()
            if old:
                if old['student_id'] != student_id or old['request_hash'] != key:
                    raise HTTPException(409, '事件编号冲突，未覆盖原记录')
                response = {'accepted': True, 'duplicate': True, 'eventId': data.event_id}
                if data.kind == 'complete':
                    response['completed'] = old['kind'] == 'complete'
                    if not response['completed']:
                        response['completionMessage'] = json.loads(old['payload_json'])['completionMessage']
                return response
            session = c.execute('SELECT * FROM learning_sessions WHERE session_id=? AND student_id=?', (data.session_id, student_id)).fetchone()
            if not session:
                raise HTTPException(404, '学习会话不存在')
            if session['source']=='course':
                self.teaching.validate_membership(c,student_id,session['course_id'],json.loads(session['context_json']))
            session = session_fields(session)
            session['last_offset_ms'] = last_offset(c, data.session_id)
            observed = session['opened_ms'] + data.offset_ms
            if observed > now + 2000:
                raise HTTPException(409, '学习记录时间异常，请检查会话并重新打开视频')
            if data.sequence != session['last_sequence'] + 1 or data.offset_ms < session['last_offset_ms']:
                raise HTTPException(409, '记录顺序异常，请先重试尚未保存的事件')
            if data.position_ms > session['duration_ms']:
                raise HTTPException(422, '播放位置超出视频范围')
            previous_end = session['last_offset_ms']
            for item in data.active_ranges:
                elapsed = item.end_offset_ms - item.start_offset_ms
                moved = item.to_position_ms - item.from_position_ms
                if (item.start_offset_ms < previous_end or item.end_offset_ms > data.offset_ms or not 0 < elapsed <= 2500 or
                    not 0 < moved <= elapsed * 4 + 350 or item.to_position_ms > session['duration_ms']):
                    raise HTTPException(422, '有效观看区间不合法，拖动或后台时间不能计入')
                previous_end = item.end_offset_ms
            if data.kind == 'complete' and data.active_ranges:
                raise HTTPException(422, '完成标记不能携带观看时长')
            kind, completion_message = data.kind, ''
            if data.kind == 'complete' and session['duration_ms']:
                watched = watched_ms(c, student_id, session)
                required = session['duration_ms'] * COMPLETION_WATCH_RATIO
                if watched < required:
                    # Keep the checkpoint and consume the sequence without creating completion evidence.
                    kind = 'checkpoint'
                    completion_message = (f'有效观看 {watched / 60000:.1f} 分钟，未达到片长的 80%'
                                          f'（{required / 60000:.1f} 分钟），暂不能标记完成')
            payload = ({**raw, 'kind': kind, 'completionMessage': completion_message}
                       if completion_message else raw)
            c.execute('''INSERT INTO learning_events(event_id,session_id,sequence,kind,position_ms,observed_at,received_at,payload_json,request_hash)
                VALUES (?,?,?,?,?,?,?,?,?)''',
                (data.event_id, data.session_id, data.sequence, kind, data.position_ms, iso(observed), iso(now), encode(payload), key))
            for ordinal, item in enumerate(data.active_ranges):
                c.execute('INSERT INTO learning_intervals VALUES (?,?,?,?,?,?)', (data.event_id, ordinal,
                          session['opened_ms'] + item.start_offset_ms, session['opened_ms'] + item.end_offset_ms,
                          item.from_position_ms, item.to_position_ms))
            c.execute('UPDATE learning_sessions SET last_sequence=? WHERE session_id=?',
                      (data.sequence, data.session_id))
            c.execute('''INSERT INTO video_progress VALUES (?,?,?,?,?,?) ON CONFLICT(student_id,video_id) DO UPDATE SET
                position_ms=excluded.position_ms,observed_at=excluded.observed_at,source_event_id=excluded.source_event_id,updated_at=excluded.updated_at
                WHERE excluded.observed_at > video_progress.observed_at''',
                      (student_id, session['video_id'], data.position_ms, iso(observed), data.event_id, iso(now)))
            if kind == 'complete':
                scope = completion_scope(session)
                c.execute('INSERT OR IGNORE INTO learning_completions VALUES (?,?,?,?,?,?)',
                          (student_id, session['video_id'], scope, data.event_id, iso(observed), 'manual-completion-v2'))
        response = {'accepted': True, 'duplicate': False, 'eventId': data.event_id}
        if data.kind == 'complete':
            response['completed'] = kind == 'complete'
            if completion_message:
                response['completionMessage'] = completion_message
        return response

    def rows(self, student_id):
        with self.db.connection() as c:
            events = [event_fields(row) for row in c.execute('''SELECT e.*,s.student_id,s.video_id,s.segment_id,s.source,s.course_id,s.section_id,
                s.context_json,s.points_json FROM learning_events e JOIN learning_sessions s USING(session_id)
                WHERE s.student_id=? ORDER BY e.observed_at,e.event_id''', (student_id,))]
            intervals = [dict(row) for row in c.execute('''SELECT i.*,s.course_id,s.section_id,s.video_id FROM learning_intervals i
                JOIN learning_events e USING(event_id) JOIN learning_sessions s USING(session_id) WHERE s.student_id=?''', (student_id,))]
            completed = {r[0] for r in c.execute('SELECT source_event_id FROM learning_completions WHERE student_id=?', (student_id,))}
        return events, intervals, completed

    def progress(self, student_id, video_id):
        with self.db.connection() as c:
            row = c.execute('''SELECT p.*,s.source,s.course_id,s.section_id,s.context_json FROM video_progress p
                JOIN learning_events e ON e.event_id=p.source_event_id JOIN learning_sessions s USING(session_id)
                WHERE p.student_id=? AND p.video_id=?''', (student_id, video_id)).fetchone()
            done = c.execute('SELECT 1 FROM learning_completions WHERE student_id=? AND video_id=? LIMIT 1', (student_id, video_id)).fetchone()
        if not row:
            return None
        row = playback_fields(row)
        return {'videoId': video_id, 'positionMs': row['position_ms'], 'updatedAt': row['observed_at'],
                'title': row['title'], 'videoDurationMs': row['duration_ms'], 'source': row['source'],
                'courseId': row['course_id'], 'chapterId': row['week_id'], 'sectionId': row['section_id'],
                'completed': bool(done), 'evidenceRef': row['source_event_id']}

    def evidence(self, student_id, page=1, page_size=20, event_id=None):
        events, intervals, completed = self.rows(student_id)
        if event_id:
            events = [e for e in events if e['event_id'] == event_id]
            if not events and event_id.startswith('quiz:'):
                session, _, sequence = event_id[5:].rpartition(':')
                with self.db.connection() as c:
                    row = c.execute("""SELECT i.start_ms, i.end_ms,
                        json_extract(a.paper_snapshot_json, '$.title') AS title
                        FROM quiz_learning_intervals i JOIN quiz_activity_sessions s USING(session_id)
                        JOIN quiz_attempts a USING(attempt_id)
                        WHERE a.student_id=? AND i.session_id=? AND CAST(i.sequence AS TEXT)=?""",
                        (student_id, session, sequence)).fetchone()
                if row:
                    start, end = row['start_ms'], row['end_ms']
                    item = {'eventId': event_id, 'kind': 'quiz', 'title': row['title'] or '课程测验',
                            'observedDurationMs': end - start, 'occurredAt': iso(end),
                            'activeRanges': [{'startAt': iso(start), 'endAt': iso(end)}]}
                    return {'page': page, 'pageSize': page_size, 'total': 1, 'items': [item] if page == 1 else []}
            if not events:
                raise HTTPException(404, '证据不存在')
        events.reverse()
        items = []
        for event in events[(page - 1) * page_size:page * page_size]:
            own = [(i['start_ms'], i['end_ms']) for i in intervals if i['event_id'] == event['event_id']]
            items.append({'eventId': event['event_id'], 'kind': event['kind'], 'videoId': event['video_id'], 'title': event['title'],
                'positionMs': event['position_ms'], 'occurredAt': iso(event['observed_ms']), 'receivedAt': iso(event['received_ms']),
                'source': event['source'], 'courseId': event['course_id'], 'sectionId': event['section_id'],
                'observedDurationMs': union_duration(own), 'completionFact': event['event_id'] in completed,
                'points': json.loads(event['points_json']), 'activeRanges': [{'startAt': iso(a), 'endAt': iso(b)} for a, b in own],
                'note': '此条区间时长；总体时长按所有重叠区间去重，不能将各条直接相加'})
        return {'page': page, 'pageSize': page_size, 'total': len(events), 'items': items}

    def pending_points_at(self, events, completed, cutoff):
        latest = {}
        for event in events:
            if event['event_id'] not in completed or not cutoff - 90 * DAY_MS < event['observed_ms'] <= cutoff:
                continue
            for point in json.loads(event['points_json']):
                latest[point['id']] = (point, event)
        return [{'pointId': p['id'], 'name': p['name'], 'mastery': None, 'status': 'insufficient',
                 'assessmentBasis': 'behavior_only', 'evidenceCount': 1,
                 'evidenceRefs': [e['event_id']], 'reason': '当前仅有学生主动完成证据，未经过测验验证'} for p, e in latest.values()]

    def portrait(self, student_id):
        events, intervals, completed = self.rows(student_id)
        now = self.now()
        today = datetime.fromtimestamp(now / 1000, LOCAL_TZ).replace(hour=0, minute=0, second=0, microsecond=0)
        start = int((today - timedelta(days=29)).timestamp() * 1000)
        video_ranges = [(i['start_ms'], i['end_ms']) for i in intervals]
        with self.db.connection() as c:
            quiz_rows = quiz_intervals(c, student_id)
        intervals = list(intervals) + quiz_rows
        ranges = [(i['start_ms'], i['end_ms']) for i in intervals]
        duration = union_duration(ranges, start, now)
        refs = [e['event_id'] for e in events if e['observed_ms'] >= start]
        points = self.pending_points_at(events, completed, now)
        trend = []
        for offset in range(30):
            day = today - timedelta(days=29 - offset)
            a = int(day.timestamp() * 1000)
            trend.append({'date': day.date().isoformat(), 'mastery': None,
                          'evidenceRefs': list(dict.fromkeys(i['event_id'] for i in intervals if i['end_ms'] > a and i['start_ms'] < min(a + DAY_MS, now))),
                          'studyDurationMs': union_duration(ranges, a, min(a + DAY_MS, now)), 'anomaly': False})
        plan = self.portrait_gateway.get_plan(student_id, now)
        behavior = behavior_scores(ranges, plan, now)
        radar = [
            {'key': 'knowledge', 'label': '知识掌握', **metric(reason='尚未接入独立评估与应学知识点范围；视频完成不生成掌握分', status='unavailable', windowDays=90)},
            {'key': 'quiz', 'label': '测验表现', **metric(reason='尚未接入已评分的正式测验', status='unavailable', windowDays=30)},
            {'key': 'engagement', 'label': '学习投入', **behavior['engagement']},
            {'key': 'stability', 'label': '学习规律性', **behavior['stability']},
            {'key': 'inquiry', 'label': '探究深度', **metric(reason='尚未接入已确认评分的探究任务；提问次数不代表深度', status='unavailable', windowDays=90)},
        ]
        for item in radar:
            item['source'] = 'code'
            item['unit'] = 'score'
            item['evidenceRefs'] = []
            if item['ready']:
                a = int(datetime.fromisoformat(item['windowStart']).timestamp() * 1000)
                b = int(datetime.fromisoformat(item['windowEnd']).timestamp() * 1000)
                selected_intervals = [i for i in intervals if i['end_ms'] > a and i['start_ms'] < b]
                if item['key'] == 'stability':
                    planned_dates = {d['date'] for d in plan['days'] if d['targetMinutes'] > 0}
                    selected_intervals = [i for i in selected_intervals if any(
                        i['start_ms'] < int((datetime.fromisoformat(date).replace(tzinfo=LOCAL_TZ) + timedelta(days=1)).timestamp() * 1000)
                        and i['end_ms'] > int(datetime.fromisoformat(date).replace(tzinfo=LOCAL_TZ).timestamp() * 1000)
                        for date in planned_dates)]
                item['evidenceRefs'] = list(dict.fromkeys(i['event_id'] for i in selected_intervals))
            item['evidenceCount'] = len(item['evidenceRefs'])
        quiz_summary=quiz_personal(self.db,student_id,iso(start),iso(now))
        quiz_summary['windowEnd']=iso(int((today+timedelta(days=1)).timestamp()*1000))
        quiz_axis=next(item for item in radar if item['key']=='quiz')
        quiz_axis.update(ready=quiz_summary['ready'],value=round(quiz_summary['value']*100,2) if quiz_summary['ready'] else None,
            status='ready' if quiz_summary['ready'] else 'insufficient',reason=quiz_summary['reason'],
            windowStart=iso(start),windowEnd=quiz_summary['windowEnd'],evidenceKind='quiz_attempt',
            evidenceRefs=[r['attemptId'] for r in quiz_summary['tests']],evidenceCount=len(quiz_summary['tests']))
        total = union_duration(ranges, end=now)
        completed_days = trend[-8:-1]
        active_days = sum(day['studyDurationMs'] >= ACTIVE_DAY_MS for day in completed_days)
        value = {'studentId': student_id, 'ruleVersion': RULE_VERSION, 'asOf': iso(max((e['received_ms'] for e in events), default=now)),
            'scope': 'student', 'scopeLabel': '个人全部已记录视频学习（课程与独立视频）',
            'source': 'code', 'radar': radar, 'trend': trend, 'points': points, 'strengths': [], 'weaknesses': [],
            'pendingPoints': points, 'risk': {'level': 'unknown', 'reasons': ['有效测验提交不足 2 次'], 'suggestion': '继续学习；证据充分后再评估'},
            'stats': {'studyDurationMs': total, 'last30DaysDurationMs': duration, 'videoCount': len({e['video_id'] for e in events}),
                      'completedVideoCount': len({e['video_id'] for e in events if e['event_id'] in completed}), 'evidenceCount': len(events),
                      'activeDays7': active_days, 'activeDayThresholdMinutes': 10,
                      'activeDaysWindowStart': completed_days[0]['date'], 'activeDaysWindowEnd': completed_days[-1]['date'],
                      'todayDurationMs': trend[-1]['studyDurationMs'], 'last30CompleteDaysDurationMs': union_duration(ranges, int(today.timestamp() * 1000) - 30 * DAY_MS, int(today.timestamp() * 1000))},
            'diagnosis': {'source': 'rule', 'text': f'近30天记录了{round(duration / 60000, 2)}分钟有效学习（视频与测验活动区间去重）。测验与探究数据不足，暂不判断综合能力或风险。'},
            'evidenceRefs': refs[-20:], 'limitations': ['助手学习不计入画像', '完成标记不等于已掌握', '未接入测验与探究评分', '仅统计平台可观测的视频与测验活动，不代表专注度', '7天有效学习日是观察事实，不是规律性评分', '个人画像不是课程画像，不生成五维总分']}
        # Navigation includes today's activity, independently of completed-day scoring windows.
        latest_quiz = max(quiz_rows, key=lambda row: (row['end_ms'], row['event_id']), default=None)
        value['latestEvidence'] = {
            'video': events[-1]['event_id'] if events else None,  # same order as the video list
            'quiz': latest_quiz['event_id'] if latest_quiz else None,
        }
        value['quizTimeEvidence'] = quiz_time_evidence(quiz_rows, now)
        value['stats']['videoDurationMs'] = union_duration(video_ranges, end=now)
        value['stats']['quizDurationMs'] = union_duration([(i['start_ms'], i['end_ms']) for i in quiz_rows], end=now)
        value['asOf'] = iso(max([int(datetime.fromisoformat(value['asOf'].replace('Z','+00:00')).timestamp()*1000)] + [i['end_ms'] for i in quiz_rows]))
        value['quizSummary']=quiz_summary
        value['asOf']=max([value['asOf']]+[r['submittedAt'] for r in quiz_summary['tests']])
        value['scopeLabel']='个人视频学习与近30天正式测验'
        value['weaknesses']=[p for p in quiz_summary['points'] if p['status']=='failed']
        value['risk']['reasons']=['尚无经过验证的综合风险规则']
        value['diagnosis']['text']=f'近30天记录了{round(duration / 60000, 2)}分钟有效学习（视频与测验活动区间去重）。正式测验表现见测验维度，综合能力与风险暂不判定。'
        value['limitations']=[x for x in value['limitations'] if x!='未接入测验与探究评分']+['测验表现不等于完整知识掌握；探究评分尚未接入']
        knowledge, inquiry = advanced_portrait(self, student_id,
            iso(int((today - timedelta(days=89)).timestamp()*1000)), iso(now))
        for summary in (knowledge, inquiry):
            summary['axis']['windowEnd'] = iso(int((today + timedelta(days=1)).timestamp()*1000))
        value['knowledgeSummary'], value['inquirySummary'] = knowledge, inquiry
        for item in radar:
            if item['key'] == 'knowledge':
                item.update(knowledge['axis'])
            if item['key'] == 'inquiry':
                item.update(inquiry['axis'])
        value['scopeLabel'] = '个人学习行为、正式测验与学生提交的探究过程'
        value['limitations'][-1] = '知识掌握与探究量规阈值为课设拟定参数，尚未经实证验证'
        value['limitations'].append('探究深度当前按结构化过程证据完整度估计，内容正确性与创新质量尚需进一步验证')
        for item in radar:
            item.update(displayValue=item['value'] if item['ready'] else 50,
                        isDefault=not item['ready'], defaultValue=50,
                        displayLabel='实测计算值' if item['ready'] else '默认值·证据不足')
        for summary, key in ((knowledge, 'knowledge'), (inquiry, 'inquiry')):
            summary['axis'] = next(item for item in radar if item['key']==key).copy()
        # Include content, frozen mappings, plan versions and calculated time-bound outputs.
        # Repeated reads reuse snapshots; time passing across a meaningful boundary does not.
        snapshot_key = digest({'events': events, 'intervals': intervals, 'completed': sorted(completed),
                               'plan': plan, 'ruleVersion': RULE_VERSION, 'date': today.date().isoformat(),
                               'output': {k: v for k, v in value.items() if k != 'asOf'}})
        with self.db.transaction() as c:
            existing = c.execute('SELECT content_json FROM student_portrait_snapshots WHERE student_id=? AND input_hash=?', (student_id, snapshot_key)).fetchone()
            if existing:
                return json.loads(existing[0])
            version = c.execute('SELECT COALESCE(MAX(version),0)+1 FROM student_portrait_snapshots WHERE student_id=?', (student_id,)).fetchone()[0]
            value.update(snapshotId=str(uuid.uuid4()), version=version, computedAt=iso(now))
            c.execute('INSERT INTO student_portrait_snapshots VALUES (?,?,?,?,?,?,?)',
                      (value['snapshotId'], student_id, version, value['computedAt'], value['ruleVersion'], snapshot_key, encode(value)))
        return value

    def home(self, student_id):
        portrait = self.portrait(student_id)
        with self.db.connection() as c:
            ids = [r[0] for r in c.execute('SELECT video_id FROM video_progress WHERE student_id=? ORDER BY observed_at DESC', (student_id,))]
        recent = [self.progress(student_id, video_id) for video_id in ids[:20]]
        recent = [p for p in recent if p['source']!='course' or (
            student_id in (self.teaching.get_roster(p['courseId']) or []) and
            self.teaching.get_binding(p['courseId'],p['chapterId'],p['sectionId'],p['videoId']))]
        position = next((p for p in recent if not p['completed']), recent[0] if recent else None)
        with self.db.connection() as c:
            courses = [dict(r) for r in c.execute('SELECT c.course_id,c.name,r.student_ids_json FROM courses c JOIN course_rosters r USING(course_id)')
                       if student_id in json.loads(r['student_ids_json'])]
        course_summaries = []
        for course in courses:
            summary = self.course_progress(course['course_id'], student_id)
            if summary['items']:
                # 先把学生进度摊开，再用课程字段覆盖，避免学生姓名盖掉课程名
                course_summaries.append({**summary['items'][0], 'courseId': course['course_id'],
                                         'name': course['name'], 'courseStatus': summary['courseStatus']})
        return {'stats': portrait['stats'], 'completion': metric(reason='各课程进度分别提供，请读取 courses'), 'learningPosition': position,
                'recent': recent, 'profileSummary': portrait['diagnosis'], 'snapshotId': portrait['snapshotId'], 'tasks': [], 'courses': course_summaries}

    def students(self, teacher_id, page=1, page_size=20):
        from .teacher_scope import VISIBLE_STUDENT
        with self.db.connection() as c:
            c.execute('BEGIN')
            total = c.execute(f'SELECT count(*) FROM users u WHERE {VISIBLE_STUDENT}', (teacher_id,)).fetchone()[0]
            rows = c.execute(f'SELECT u.user_id AS id,u.name,u.username FROM users u WHERE {VISIBLE_STUDENT} ORDER BY id LIMIT ? OFFSET ?',
                             (teacher_id, page_size, (page - 1) * page_size)).fetchall()
        return {'page': page, 'pageSize': page_size, 'total': total,
                'items': [{'studentId': row['id'], 'name': row['name'], 'username': row['username'], **self.home(row['id'])['stats']} for row in rows],
                'scopeNote': '仅显示您所属课程的有效成员，同一学生去重显示；画像与学习统计为学生个人整体口径。'}

    def course_progress(self, course_id, only_student=None):
        # Read arrangement, roster and completion facts in one SQLite snapshot.
        with self.db.connection() as c:
            c.execute('BEGIN')
            context = self.teaching.get_progress_context(course_id, c)
            roster, raw = context['roster'], context['required']
            required = list({(r['section_id'],r['video_id']): r for r in raw or [] if r.get('kind') == 'video'}.values())
            supported = bool(required) and all(r.get('kind') == 'video' for r in raw or [])
            status = context.get('courseStatus')
            reason = ('课程尚未发布或已下架' if status not in (None,'published') else
                      '必学项数据不可用' if raw is None else
                      '暂无有效必学视频' if not required else '包含暂不支持的必学类型' if not supported else '')
            roster_ids = sorted(set(roster or []))
            selected_ids = [s for s in roster_ids if only_student is None or s == only_student]
            own_quiz = quiz_measure([])
            if only_student in selected_ids:
                report = course_report(self.db, course_id, student=only_student, connection=c)
                own_quiz = report['students'][0]['quiz']
            all_events = [dict(r) for r in c.execute('''SELECT e.event_id,s.student_id,s.video_id,s.section_id,s.session_id,s.opened_at,
                f.source_event_id AS completion_event FROM learning_events e JOIN learning_sessions s USING(session_id)
                LEFT JOIN learning_completions f ON f.source_event_id=e.event_id AND f.student_id=s.student_id
                WHERE s.course_id=? AND s.source='course' ''',(course_id,))]
            all_intervals = [dict(r) for r in c.execute('''SELECT s.student_id,s.section_id,s.opened_at,i.start_ms,i.end_ms FROM learning_intervals i
                JOIN learning_events e USING(event_id) JOIN learning_sessions s USING(session_id)
                WHERE s.course_id=? AND s.source='course' ''',(course_id,))]
            all_intervals += quiz_intervals(c, course=course_id)
            names = {r['id']: r['name'] for r in c.execute("SELECT user_id AS id,name FROM users WHERE role='student'")}
            chapter_rows = [dict(r) for r in c.execute('SELECT chapter_id,title FROM chapters WHERE course_id=? ORDER BY sort_order,chapter_id',(course_id,))]
            section_rows = [dict(r) for r in c.execute('SELECT section_id,chapter_id,title FROM sections WHERE course_id=? ORDER BY chapter_id,sort_order,section_id',(course_id,))]
        recent_end = self.now()
        recent_cutoff = recent_end - 7 * DAY_MS
        scope_revision = digest({'course': course_id, 'version': context.get('courseVersion'), 'status': status,
                                 'required': sorted((r['section_id'],r['video_id']) for r in required)})
        items = []
        for student_id in selected_ids:
            rows = [e for e in all_events if e['student_id'] == student_id]
            facts = {(e['section_id'],e['video_id']) for e in rows if e['completion_event']}
            details = [{'sectionId': r['section_id'], 'videoId': r['video_id'], 'chapterId': r.get('chapter_id',r.get('week_id')),
                        'title': r.get('title',r['video_id']), 'sectionTitle': r.get('section_title',r['section_id']),
                        'completed': (r['section_id'],r['video_id']) in facts} for r in required]
            done = sum(d['completed'] for d in details)
            items.append({'studentId': student_id, 'name': names.get(student_id,student_id), 'started': bool(rows) or any(r['student_id']==student_id for r in all_intervals),
                'videoCount': len({e['video_id'] for e in rows}),
                'studyDurationMs': union_duration([(r['start_ms'],r['end_ms']) for r in all_intervals if r['student_id']==student_id]),
                'completion': metric(done/len(required) if supported else None,reason),
                'completedRequiredItems': done if supported else None, 'requiredItemCount': len(required) if raw is not None else None,
                'requiredItems': details, 'pendingItems': [d for d in details if not d['completed']],
                'completedItems': [{'sectionId': s, 'videoId': v} for s,v in sorted(facts)],
                'quiz': own_quiz})
        mean = sum(i['completion']['value'] for i in items)/len(items) if supported and items else None
        fully = sum(i['completedRequiredItems']==len(required) for i in items) if supported else None
        average_duration = sum(i['studyDurationMs'] for i in items)/len(items) if items else None
        missing = reason or ('课程名单未配置' if roster is None else '课程名单为空')

        facts_by_student, started_sections = {}, {}
        for e in all_events:
            if e['completion_event']:
                facts_by_student.setdefault(e['student_id'], set()).add((e['section_id'], e['video_id']))
            started_sections.setdefault(e['student_id'], set()).add(e['section_id'])
        section_intervals = {}
        for r in all_intervals:
            started_sections.setdefault(r['student_id'], set()).add(r['section_id'])
            section_intervals.setdefault(r['student_id'], {}).setdefault(r['section_id'], []).append((r['start_ms'], r['end_ms']))

        def scope(section_ids):
            section_ids = set(section_ids)
            if roster is None:
                return {'participation': metric(None, '课程名单未配置'), 'averageDurationMs': metric(None, '课程名单未配置'),
                        'completion': metric(None, '课程名单未配置'), 'requiredItemCount': None}
            if not roster_ids:
                return {'participation': metric(None, '课程名单为空'), 'averageDurationMs': metric(None, '课程名单为空'),
                        'completion': metric(None, '课程名单为空'), 'requiredItemCount': None}
            req = [r for r in required if r['section_id'] in section_ids]
            starts = sum(1 for sid in roster_ids if started_sections.get(sid, set()) & section_ids)
            durations = [union_duration([iv for sec in section_ids for iv in section_intervals.get(sid, {}).get(sec, [])]) for sid in roster_ids]
            if req:
                comps = []
                for sid in roster_ids:
                    facts = facts_by_student.get(sid, set())
                    done = sum((r['section_id'], r['video_id']) in facts for r in req)
                    comps.append(done / len(req))
                completion = metric(sum(comps) / len(comps), '')
            else:
                completion = metric(None, '暂无有效必学视频')
            return {'participation': metric(starts / len(roster_ids), ''),
                    'averageDurationMs': metric(sum(durations) / len(durations), ''),
                    'completion': completion, 'requiredItemCount': len(req)}

        chapters = []
        for row in chapter_rows:
            sids = [s['section_id'] for s in section_rows if s['chapter_id'] == row['chapter_id']]
            chapters.append({'chapterId': row['chapter_id'], 'title': row['title'], **scope(sids)})
        def section_detail(sid):
            base = scope([sid])
            req = [r for r in required if r['section_id'] == sid]
            rows = [e for e in all_events if e['section_id'] == sid]
            students = []
            for student_id in roster_ids:
                evs = [e for e in rows if e['student_id'] == student_id]
                facts = {(e['section_id'], e['video_id']) for e in evs if e['completion_event']}
                done = sum((r['section_id'], r['video_id']) in facts for r in req)
                students.append({'studentId': student_id, 'name': names.get(student_id, student_id), 'started': bool(evs) or bool(section_intervals.get(student_id, {}).get(sid)),
                                 'studyDurationMs': union_duration([(r['start_ms'], r['end_ms']) for r in all_intervals
                                                                    if r['student_id'] == student_id and r['section_id'] == sid]),
                                 'recent7DurationMs': union_duration([(r['start_ms'], r['end_ms']) for r in all_intervals
                                                                     if r['student_id'] == student_id and r['section_id'] == sid],
                                                                    start=recent_cutoff, end=recent_end),
                                 'completedRequiredItems': done if req else None,
                                 'requiredItemCount': len(req) if req else None,
                                 'completion': metric(done / len(req) if req else None, '暂无必学视频')})
            dates = {e['opened_at'][:10] for e in rows if e.get('opened_at')}
            last = max((e['opened_at'] for e in rows if e.get('opened_at')), default=None)
            sessions = {e['session_id'] for e in rows if e.get('session_id')}
            return {**base, 'activity': {'activeDays': len(dates), 'lastActiveAt': last, 'sessionCount': len(sessions)}, 'students': students}

        sections = []
        for row in section_rows:
            sections.append({'sectionId': row['section_id'], 'chapterId': row['chapter_id'], 'title': row['title'],
                             **section_detail(row['section_id'])})

        return {'courseId': course_id, 'courseStatus': status, 'courseVersion': context.get('courseVersion'),
                'scopeRevision': scope_revision, 'computedAt': iso(self.now()), 'ruleVersion': 'required-video-progress-v1',
                'requiredItemCount': len(required) if raw is not None else None,
                'excludedRequiredCount': context.get('excludedRequiredCount',0), 'studentCount': len(items),
                'participation': metric(sum(i['started'] for i in items)/len(items) if items else None, '' if items else missing),
                'completion': metric(mean,'' if mean is not None else missing),
                'averageProgress': metric(mean,'' if mean is not None else missing),
                'averageDurationMs': metric(average_duration, '' if items else missing),
                'fullyCompletedCount': fully if supported and items else None,
                'fullyCompletedRate': metric(fully/len(items) if supported and items else None,'' if supported and items else missing),
                'chapters': chapters, 'sections': sections,
                'quiz': own_quiz, 'items': items}
