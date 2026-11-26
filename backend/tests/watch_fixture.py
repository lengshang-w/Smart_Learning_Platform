"""Set up past watch evidence for tests outside the playback workflow."""
import json

from backend.app.modules.student.service import epoch_ms, iso


STEP_MS = 2500
REQUEST_HASH = '0' * 64


def seed_watch(db, session, key='watch-seed', ms=50000):
    """Put watch time in an earlier session, leaving the current request sequence intact."""
    with db.transaction() as c:
        current = dict(c.execute('SELECT * FROM learning_sessions WHERE session_id=?',
                                 (session['sessionId'],)).fetchone())
        first_watch = c.execute("""SELECT min(i.start_ms) FROM learning_intervals i
            JOIN learning_events e USING(event_id) JOIN learning_sessions s USING(session_id)
            WHERE s.student_id=?""", (current['student_id'],)).fetchone()[0]
        finish = epoch_ms(current['opened_at']) - 1
        if first_watch is not None:
            finish = min(finish, first_watch)
        start = finish - ms
        previous = {**current, 'session_id': key, 'opened_at': iso(start),
                    'request_key': key, 'request_hash': REQUEST_HASH, 'last_sequence': 1}
        params = ','.join('?' for _ in previous)
        c.execute(f"INSERT INTO learning_sessions ({','.join(previous)}) VALUES ({params})",
                  tuple(previous.values()))
        c.execute("""INSERT INTO learning_events
            (event_id,session_id,sequence,kind,position_ms,observed_at,received_at,payload_json,request_hash)
            VALUES (?,?,1,'heartbeat',?,?,?,?,?)""",
            (key, key, ms, iso(finish), iso(finish), json.dumps({'offsetMs': ms, 'positionMs': ms}), REQUEST_HASH))
        for ordinal, left in enumerate(range(0, ms, STEP_MS)):
            right = min(left + STEP_MS, ms)
            c.execute('INSERT INTO learning_intervals VALUES (?,?,?,?,?,?)',
                      (key, ordinal, start + left, start + right, left, right))
    return current['last_sequence'] + 1
