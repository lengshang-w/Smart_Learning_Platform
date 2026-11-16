import threading
import time
import uuid
from datetime import datetime, timedelta
from .portrait_rules import TZ, DAY_MS, duration_union
from ...core.database import utc_now


class LearningPlanService:
    def __init__(self, db):
        self.db = db
        self.stop_event = threading.Event()
        self.thread = None
        self.daily_refresh = None

    def targets(self, student):
        with self.db.connection() as c:
            return {'items': [dict(r) for r in c.execute('''SELECT target_id AS revision,effective_date AS effectiveDate,
                minutes,created_at AS createdAt FROM student_learning_targets WHERE student_id=? ORDER BY rowid DESC''',(student,))]}

    def set_target(self, student, minutes):
        tomorrow = (datetime.now(TZ).date() + timedelta(days=1)).isoformat()
        with self.db.transaction() as c:
            c.execute('INSERT INTO student_learning_targets VALUES (?,?,?,?,?)',
                      (str(uuid.uuid4()),student,tomorrow,minutes,utc_now()))
        return self.targets(student)

    def get_plan(self, student, as_of_ms):
        with self.db.connection() as c:
            rows = [dict(r) for r in c.execute('SELECT * FROM student_learning_targets WHERE student_id=? ORDER BY effective_date,rowid', (student,))]
            ranges = [(r[0],r[1]) for r in c.execute('SELECT start_ms,end_ms FROM learning_collection_intervals WHERE end_ms>?', (as_of_ms-32*DAY_MS,))]
        if not rows:
            return None
        today = datetime.fromtimestamp(as_of_ms/1000,TZ).replace(hour=0,minute=0,second=0,microsecond=0)
        start = max(datetime.fromisoformat(rows[0]['effective_date']).replace(tzinfo=TZ),today-timedelta(days=30))
        days = []
        for i in range(max(0,(today-start).days)):
            day = start + timedelta(days=i)
            target = next(r for r in reversed(rows) if r['effective_date'] <= day.date().isoformat())
            a = int(day.timestamp()*1000)
            days.append(dict(date=day.date().isoformat(),targetMinutes=target['minutes'],revision=target['target_id'],
                             coverageKnown=duration_union(ranges,a,a+DAY_MS) == DAY_MS))
        return dict(scope='student',revision=':'.join(r['target_id'] for r in rows),startsOn=rows[0]['effective_date'],days=days)

    def start(self):
        # Record actual collection-service availability, never invent historic coverage.
        def run():
            previous = int(time.time()*1000)
            while True:
                stopped = self.stop_event.wait(30)
                current = int(time.time()*1000)
                if 0 < current-previous <= 90000:
                    try:
                        with self.db.transaction() as c:
                            c.execute('INSERT INTO learning_collection_intervals VALUES (?,?)',(previous,current))
                    except Exception:
                        pass  # Missing monitoring data deliberately makes the score unavailable.
                previous = current
                if self.daily_refresh and not stopped:
                    try:
                        self.daily_refresh()
                    except Exception:
                        import logging
                        logging.getLogger(__name__).exception('Daily path refresh failed; retry next cycle')
                if stopped:
                    break
        self.thread = threading.Thread(target=run,daemon=True)
        self.thread.start()

    def stop(self):
        self.stop_event.set()
        if self.thread:
            self.thread.join(timeout=10)
